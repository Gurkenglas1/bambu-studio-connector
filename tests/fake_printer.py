"""Simulierter Bambu-Drucker: MQTT (8883), FTPS (990) und beide Kameraarten (322, 6000) mit eigenem Zertifikat."""
import base64
import datetime
import hashlib
import json
import re
import shutil
import socket
import ssl
import sys
import struct
import threading
from fractions import Fraction
from pathlib import Path

import av
import numpy as np
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID

X2D, P1S, H2C = "20P1234", "01P1234", "31B1234"
PEM = serialization.Encoding.PEM


def tray(slot, color, remain=80, kind="PLA", filament="GFA00"):
    return {"id": str(slot), "tray_type": kind, "tray_color": color, "tray_info_idx": filament,
            "remain": remain, "tray_weight": "1000"}


def ams(*units):
    """units: (AMS-Nummer, Düse 'rechts'/'links', Spulen)"""
    return {"ams": [{"id": str(i), "info": {"rechts": "2003", "links": "2103"}[side], "tray": list(trays)}
                    for i, side, trays in units]}


RIGHT = ("0", "rechts", [tray(0, "0000FFFF"), tray(1, "FF0000FF")])
LEFT = ("128", "links", [tray(0, "FF0000FF")])


def jpeg(letter: bytes) -> bytes:
    return b"\xff\xd8" + letter * 50 + b"\xff\xd9"


def certificate(name, key, issuer, issuer_key, is_ca):
    def full(n):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, n)])
    now = datetime.datetime.now(datetime.timezone.utc)
    return (x509.CertificateBuilder().subject_name(full(name)).issuer_name(full(issuer))
            .public_key(key.public_key()).serial_number(x509.random_serial_number())
            .not_valid_before(now - datetime.timedelta(1)).not_valid_after(now + datetime.timedelta(9))
            .add_extension(x509.BasicConstraints(is_ca, None), True).sign(issuer_key, hashes.SHA256()))


class FakePrinter:
    def __init__(self, folder: Path, resources: Path) -> None:
        self.exe = folder / "bambu-studio.exe"
        self.exe.touch()
        for name in ("printers", "hms"):
            shutil.copytree(resources / name, folder / "resources" / name)
        ca_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        (folder / "resources/cert").mkdir()
        (folder / "resources/cert/printer.cer").write_bytes(
            certificate("CA", ca_key, "CA", ca_key, True).public_bytes(PEM))
        self.tls = {}
        for serial in (X2D, P1S, H2C):
            key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
            pem = folder / f"{serial}.pem"
            pem.write_bytes(key.private_bytes(PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())
                            + certificate(serial, key, "CA", ca_key, False).public_bytes(PEM))
            self.tls[serial] = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
            self.tls[serial].load_cert_chain(pem)
        self.video = None
        self.reset()
        for port, handler in ((8883, self._mqtt), (990, self._ftp), (6000, self._jpeg_camera), (322, self._rtsp)):
            # macOS gibt Ports unter 1024 ohne Adminrechte nur für alle Adressen frei.
            server = socket.create_server(("" if sys.platform == "darwin" else "127.0.0.1", port))
            threading.Thread(target=self._accept, args=(server, handler), daemon=True).start()

    def reset(self) -> None:
        self.serial, self.mode, self.usb = X2D, "ok", True
        self.state, self.job, self.extra = "IDLE", "", {}
        self.files, self.deleted, self.requests = {}, [], []
        self.speed, self.light = 2, "off"
        self.asked, self.answer, self.while_asking = [], True, None

    @property
    def commands(self) -> list[str]:
        return [v["command"] for v in self.requests]

    def ask(self, text: str, seconds: int = 120) -> bool:
        self.asked.append(text)
        if self.while_asking:
            self.while_asking()
        return self.answer

    def status(self) -> dict:
        return {"print": {"command": "push_status", "gcode_state": self.state, "subtask_name": self.job,
                          "nozzle_diameter": "0.4", "ams": ams(RIGHT, LEFT), "spd_lvl": self.speed,
                          "lights_report": [{"node": "chamber_light", "mode": self.light}], **self.extra}}

    @staticmethod
    def _accept(server, handler) -> None:
        def run(connection):
            try:
                handler(connection)
            except (EOFError, OSError):
                pass
        while True:
            threading.Thread(target=run, args=(server.accept()[0],), daemon=True).start()

    # ---------- MQTT ----------

    def _mqtt(self, raw) -> None:
        serial = self.serial
        c = self.tls[serial].wrap_socket(raw, server_side=True)

        def read(n):
            data = b""
            while len(data) < n:
                part = c.recv(n - len(data))
                if not part:
                    raise EOFError
                data += part
            return data

        def publish(message):
            topic = f"device/{serial}/report".encode()
            body = bytes([0, len(topic)]) + topic + json.dumps(message).encode()
            size, length = b"", len(body)
            while True:
                size += bytes([length & 127 | (128 if length > 127 else 0)])
                length >>= 7
                if not length:
                    break
            c.sendall(b"\x30" + size + body)

        while True:
            head, size, shift = read(1)[0], 0, 0
            while True:
                part = read(1)[0]
                size |= (part & 127) << shift
                shift += 7
                if part < 128:
                    break
            body = read(size)
            if head >> 4 == 1:  # CONNECT, Zugangscode steht am Ende
                c.sendall(bytes([0x20, 2, 0, 0 if body.endswith(b"good") else 5]))
            elif head >> 4 == 8:  # SUBSCRIBE
                c.sendall(bytes([0x90, 3]) + body[:2] + b"\0")
            elif head >> 4 == 3:  # PUBLISH
                start = 2 + body[1]
                if head >> 1 & 3:
                    c.sendall(b"\x40\x02" + body[start:start + 2])
                    start += 2
                self._command(*next(iter(json.loads(body[start:]).items())), publish)

    def _command(self, group, v, publish) -> None:
        command = v["command"]
        if command == "pushall":
            publish(self.status())
            return
        self.requests.append(v)
        reply = {"command": command, "sequence_id": v["sequence_id"], "result": "success"}
        if self.mode == "no_developer_mode":
            publish({group: {**reply, "result": "failed", "reason": "mqtt message verify failed",
                             "err_code": 84033543}})
            return
        if self.mode == "silent":
            return
        publish({group: reply})
        if command == "project_file" and v["url"].rsplit("/", 1)[1] in self.files:
            self.state, self.job = "PREPARE", v["subtask_name"]
        elif command == "skip_objects":
            self.extra = {**self.extra, "s_obj": self.extra.get("s_obj", []) + v["obj_list"]}
        elif command == "print_speed":
            self.speed = int(v["param"])
        elif command == "ledctrl":
            self.light = v["led_mode"]
        else:
            self.state = {"pause": "PAUSE", "resume": "RUNNING", "stop": "FAILED"}.get(command, self.state)
        publish(self.status())

    # ---------- FTPS ----------

    def _ftp(self, raw) -> None:
        tls = self.tls[self.serial]
        c = tls.wrap_socket(raw, server_side=True)
        data_server = None

        def say(text):
            c.sendall((text + "\r\n").encode())

        def data_channel():
            connection, _ = data_server.accept()
            say("150 go")
            return tls.wrap_socket(connection, server_side=True)

        say("220 ok")
        for line in c.makefile("r", newline="\r\n"):
            command, _, arg = line.strip().partition(" ")
            if command == "USER":
                say("331 password")
            elif command == "PASS":
                say("230 ok" if arg == "good" else "530 no")
            elif command in ("PBSZ", "PROT", "TYPE"):
                say("200 ok")
            elif command == "PASV":
                data_server = socket.create_server(("127.0.0.1", 0))
                port = data_server.getsockname()[1]
                say(f"227 ok (0,0,0,0,{port >> 8},{port & 255})")
            elif command == "STOR":
                if not self.usb:
                    say("553 Could not create file.")
                    continue
                d, content = data_channel(), b""
                try:
                    while part := d.recv(65536):
                        content += part
                except ssl.SSLError:
                    pass
                d.close()
                self.files[arg] = content[:-9] if self.mode == "short_upload" else content
                say("226 done")
            elif command == "LIST":
                d = data_channel()
                d.sendall("".join(f"-rw-rw-rw-   1 root  root   {len(v)} Nov 16 12:00 {k}\r\n"
                                  for k, v in self.files.items()).encode())
                d.close()
                say("226 done")
            elif command == "DELE":
                self.files.pop(arg)
                self.deleted.append(arg)
                say("250 ok")
            else:
                say("502 no")

    # ---------- Kameras ----------

    def _jpeg_camera(self, raw) -> None:
        """P1- und A1-Serie: einzelne JPEG-Bilder."""
        c, login = self.tls[self.serial].wrap_socket(raw, server_side=True), b""
        while len(login) < 80:
            login += c.recv(80)
        if login[48:80].strip(b"\0") != b"good":
            c.close()
            return
        for image in (jpeg(b"A"), jpeg(b"N"), jpeg(b"N")):
            c.sendall(len(image).to_bytes(4, "little") + bytes(4) + (1).to_bytes(4, "little") + bytes(4) + image)

    def _encode_video(self) -> list[list[bytes]]:
        if self.video is None:
            encoder = av.CodecContext.create("libx264", "w")
            encoder.width, encoder.height, encoder.pix_fmt = 640, 360, "yuv420p"
            encoder.time_base = Fraction(1, 25)
            encoder.options = {"tune": "zerolatency", "g": "5"}
            self.video = []
            for n in range(12):
                image = np.zeros((360, 640, 3), np.uint8)
                image[:, :320], image[:, 320:] = (200, 40, 40), (40, 40, 200)
                frame = av.VideoFrame.from_ndarray(image, format="rgb24").reformat(format="yuv420p")
                frame.pts = n
                self.video += [[x for x in re.split(b"\0\0\0?\1", bytes(p)) if x] for p in encoder.encode(frame)]
        return self.video

    def _rtsp(self, raw) -> None:
        """X1-, X2- und H2-Serie: RTSP über TLS mit H.264, links rot, rechts blau."""
        frames = self._encode_video()
        params = ",".join(base64.b64encode(n).decode() for n in frames[0] if n[0] & 31 in (7, 8))
        c, buffer, nonce = self.tls[self.serial].wrap_socket(raw, server_side=True), b"", "abc123"

        def md5(text):
            return hashlib.md5(text.encode()).hexdigest()
        while True:
            while b"\r\n\r\n" not in buffer:
                part = c.recv(4096)
                if not part:
                    return
                buffer += part
            head, buffer = buffer.split(b"\r\n\r\n", 1)
            head = head.decode()
            method, url, _ = head.split("\r\n")[0].split(" ")
            number = re.search(r"CSeq: (\d+)", head)[1]
            login = re.search(r'response="(\w+)"', head)
            if not login or login[1] != md5(f"{md5('bblp:LIVE:good')}:{nonce}:{md5(method + ':' + url)}"):
                c.sendall(f'RTSP/1.0 401 Unauthorized\r\nCSeq: {number}\r\n'
                          f'WWW-Authenticate: Digest realm="LIVE", nonce="{nonce}"\r\n\r\n'.encode())
                continue
            body = ("v=0\r\nm=audio 0 RTP/AVP 97\r\na=control:track2\r\nm=video 0 RTP/AVP 96\r\n"
                    "a=rtpmap:96 H264/90000\r\na=fmtp:96 packetization-mode=1;"
                    f"sprop-parameter-sets={params}\r\na=control:track1\r\n") if method == "DESCRIBE" else ""
            extra = f"Content-Base: {url}/\r\nContent-Length: {len(body)}\r\n" if body else ""
            c.sendall(f"RTSP/1.0 200 OK\r\nCSeq: {number}\r\nSession: 77;timeout=60\r\n{extra}\r\n{body}".encode())
            if method == "PLAY":
                self._stream(c, frames[2:])  # mitten im Strom einsteigen
                return

    @staticmethod
    def _stream(c, frames) -> None:
        sequence = 0

        def rtp(payload, last):
            nonlocal sequence
            sequence += 1
            packet = struct.pack(">BBHII", 0x80, 96 | (128 if last else 0), sequence, 0, 1) + payload
            c.sendall(b"$\0" + struct.pack(">H", len(packet)) + packet)
        c.sendall(b"$\x01\0\x04abcd")  # fremder Kanal, muss übersprungen werden
        for frame in frames:
            units = [n for n in frame if n[0] & 31 not in (7, 8)]
            for k, unit in enumerate(units):
                last = k == len(units) - 1
                if len(unit) < 300:
                    rtp(unit, last)
                    continue
                parts = [unit[1:][i:i + 300] for i in range(0, len(unit) - 1, 300)]
                for i, part in enumerate(parts):  # auf mehrere Pakete verteilt (FU-A)
                    flags = (0x80 if i == 0 else 0) | (0x40 if i == len(parts) - 1 else 0)
                    rtp(bytes([unit[0] & 0xE0 | 28, flags | unit[0] & 31]) + part, last and i == len(parts) - 1)
