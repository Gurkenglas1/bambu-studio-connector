"""Holt ein einzelnes Kamerabild über RTSP. Die TLS-Verbindung prüft und öffnet der Aufrufer."""
from __future__ import annotations

import base64
import hashlib
import re
import time
from fractions import Fraction


class CameraError(RuntimeError):
    pass


class Rtsp:
    def __init__(self, sock, url: str, user: str, password: str, deadline: float) -> None:
        self.sock, self.url, self.user, self.password, self.deadline = sock, url, user, password, deadline
        self.buffer, self.seq, self.challenge, self.session = b"", 0, "", ""

    def _read(self, n: int) -> bytes:
        while len(self.buffer) < n:
            if time.monotonic() > self.deadline:
                raise CameraError("Die Kamera hat nicht rechtzeitig ein Bild geliefert.")
            part = self.sock.recv(65536)
            if not part:
                raise CameraError("Die Kamera hat die Verbindung beendet.")
            self.buffer += part
        out, self.buffer = self.buffer[:n], self.buffer[n:]
        return out

    def packet(self) -> tuple[int, bytes]:
        while self._read(1) != b"$":
            pass
        channel, size = self._read(1)[0], int.from_bytes(self._read(2), "big")
        return channel, self._read(size)

    def _authorization(self, method: str, url: str) -> str:
        if self.challenge.lower().startswith("basic"):
            return "Basic " + base64.b64encode(f"{self.user}:{self.password}".encode()).decode()
        fields = dict(re.findall(r'(\w+)="?([^",]+)"?', self.challenge))
        md5 = lambda s: hashlib.md5(s.encode()).hexdigest()  # noqa: E731 - von RTSP vorgeschrieben
        realm, nonce = fields.get("realm", ""), fields.get("nonce", "")
        answer = md5(f"{md5(f'{self.user}:{realm}:{self.password}')}:{nonce}:{md5(f'{method}:{url}')}")
        return (f'Digest username="{self.user}", realm="{realm}", nonce="{nonce}", uri="{url}", '
                f'response="{answer}"')

    def request(self, method: str, url: str, **headers: str) -> tuple[dict[str, str], str]:
        for attempt in range(2):
            self.seq += 1
            lines = [f"{method} {url} RTSP/1.0", f"CSeq: {self.seq}", *(f"{k}: {v}" for k, v in headers.items())]
            if self.challenge:
                lines.append("Authorization: " + self._authorization(method, url))
            if self.session:
                lines.append(f"Session: {self.session}")
            self.sock.sendall(("\r\n".join(lines) + "\r\n\r\n").encode())
            head = b""
            while not head.endswith(b"\r\n\r\n"):
                byte = self._read(1)
                if not head and byte == b"$":  # Bilddaten zwischen den Antworten überspringen
                    self._read(1)
                    self._read(int.from_bytes(self._read(2), "big"))
                    continue
                head += byte
                if len(head) > 65536:
                    raise CameraError("Unverständliche Antwort der Kamera.")
            first, *rest = head.decode("utf-8", "replace").strip().split("\r\n")
            found = {k.strip().lower(): v.strip() for k, v in (r.split(":", 1) for r in rest if ":" in r)}
            body = self._read(min(int(found.get("content-length", 0)), 1_000_000)).decode("utf-8", "replace")
            status = first.split(" ")[1] if " " in first else ""
            if status == "401" and attempt == 0 and found.get("www-authenticate"):
                self.challenge = found["www-authenticate"]
                continue
            if status != "200":
                raise CameraError("Die Kamera lehnt den Zugangscode ab." if status == "401" else
                                  f"Die Kamera antwortet mit Fehler {status}. LAN-Livebild am Drucker aktivieren.")
            self.session = found.get("session", self.session).split(";")[0]
            return found, body
        raise CameraError("Die Kamera lehnt den Zugangscode ab.")


def h264_keyframe(rtsp: Rtsp, sdp: str) -> bytes:
    """Setzt aus den RTP-Paketen das erste vollständige Schlüsselbild zusammen."""
    start = b"\0\0\0\1"
    params: dict[int, bytes] = {}
    if m := re.search(r"sprop-parameter-sets=([^;\s]+)", sdp):
        for item in m[1].split(","):
            nal = base64.b64decode(item + "=" * (-len(item) % 4))
            if nal:
                params[nal[0] & 31] = nal
    picture, fragment = [], b""
    while True:
        channel, data = rtsp.packet()
        if channel != 0 or len(data) < 13:
            continue
        offset = 12 + 4 * (data[0] & 15)
        if data[0] & 0x10:
            offset += 4 + 4 * int.from_bytes(data[offset + 2:offset + 4], "big")
        end = len(data) - (data[-1] if data[0] & 0x20 else 0)
        payload, last = data[offset:end], bool(data[1] & 0x80)
        if not payload:
            continue
        kind, nals = payload[0] & 31, []
        if kind == 24:
            pos = 1
            while pos + 2 < len(payload):
                size = int.from_bytes(payload[pos:pos + 2], "big")
                nals.append(payload[pos + 2:pos + 2 + size])
                pos += 2 + size
        elif kind == 28 and len(payload) > 2:
            if payload[1] & 0x80:
                fragment = bytes([payload[0] & 0xE0 | payload[1] & 31])
            if fragment:
                fragment += payload[2:]
                if payload[1] & 0x40:
                    nals, fragment = [fragment], b""
        elif 1 <= kind <= 23:
            nals = [payload]
        for nal in filter(None, nals):
            if nal[0] & 31 in (7, 8):
                params[nal[0] & 31] = nal
            elif nal[0] & 31 == 5:
                picture.append(nal)
        if last and picture:
            if {7, 8} <= set(params):
                return b"".join(start + n for n in (params[7], params[8], *picture))
            picture = []


def snapshot(sock, url: str, user: str, password: str, timeout: float, max_width: int = 1280) -> bytes:
    import av

    sock.settimeout(timeout)
    rtsp = Rtsp(sock, url, user, password, time.monotonic() + timeout)
    try:
        head, sdp = rtsp.request("DESCRIBE", url, Accept="application/sdp")
        video = next((p for p in re.split(r"(?m)^(?=m=)", sdp) if p.startswith("m=video")), "")
        if "H264" not in video.upper():
            raise CameraError("Dieses Kameraformat wird nicht unterstützt.")
        control = re.search(r"(?m)^a=control:(\S+)", video)
        base = head.get("content-base", url).rstrip("/")
        track = control[1] if control and control[1] != "*" else ""
        # Nur den Pfad übernehmen; verbunden bleibt immer der geprüfte Drucker.
        target = track if track.startswith("rtsp") else f"{base}/{track}".rstrip("/")
        rtsp.request("SETUP", target, Transport="RTP/AVP/TCP;unicast;interleaved=0-1")
        rtsp.request("PLAY", url, Range="npt=0.000-")
        data = h264_keyframe(rtsp, video)
    except TimeoutError:
        raise CameraError("Die Kamera hat nicht rechtzeitig ein Bild geliefert.") from None
    decoder = av.CodecContext.create("h264", "r")
    frames = decoder.decode(av.Packet(data)) + decoder.decode(None)
    if not frames:
        raise CameraError("Das Kamerabild ließ sich nicht lesen.")
    frame = frames[0]
    width = min(max_width, frame.width) // 2 * 2
    height = round(frame.height * width / frame.width) // 2 * 2
    frame = frame.reformat(width=width, height=height, format="yuvj420p")
    frame.pts = 0
    encoder = av.CodecContext.create("mjpeg", "w")
    encoder.width, encoder.height, encoder.pix_fmt = width, height, "yuvj420p"
    encoder.time_base = Fraction(1, 25)
    return b"".join(bytes(p) for p in encoder.encode(frame) + encoder.encode(None))


def jpeg_frame(sock, user: str, password: str, timeout: float) -> bytes:
    """A1 und P1: fertige JPEG-Bilder auf Port 6000. Das erste kann alt sein, deshalb zählt das zweite."""
    sock.settimeout(timeout)
    deadline = time.monotonic() + timeout

    def read(n: int) -> bytes:
        data = b""
        while len(data) < n:
            if time.monotonic() > deadline:
                raise CameraError("Die Kamera hat nicht rechtzeitig ein aktuelles Bild geliefert.")
            part = sock.recv(min(65536, n - len(data)))
            if not part:
                raise CameraError("Die Kamera hat die Verbindung beendet. Zugangscode und LAN-Livebild prüfen.")
            data += part
        return data

    head = b"".join(n.to_bytes(4, "little") for n in (0x40, 0x3000, 0, 0))
    sock.sendall(head + user.encode().ljust(32, b"\0") + password.encode().ljust(32, b"\0"))
    try:
        for _ in range(2):
            size = int.from_bytes(read(16)[:4], "little")
            if not 0 < size < 10_000_000:
                raise CameraError("Unverständliche Antwort der Kamera.")
            frame = read(size)
    except TimeoutError:
        raise CameraError("Die Kamera hat nicht rechtzeitig ein aktuelles Bild geliefert.") from None
    if not (frame.startswith(b"\xff\xd8") and frame.rstrip(b"\0").endswith(b"\xff\xd9")):
        raise CameraError("Das Kamerabild ist beschädigt.")
    return frame
