"""Bausteine für Druckstart und Steuerung: Freigaben, Rückfrage am PC, Upload, Druckauftrag."""
from __future__ import annotations

import ctypes
import ftplib
import re
import socket
import ssl
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from datetime import datetime
from functools import lru_cache
from pathlib import Path
from typing import Any

MAC = sys.platform == "darwin"

# ---------- Sprache ----------
# Alles für Claude ist Englisch. Fenster am PC und Druckermeldungen folgen der Sprache von Windows oder macOS.

class Both(str):
    """Englischer Text, der seine deutsche Fassung für das Rückfrage-Fenster mitführt."""
    de: str


def both(en: str, de: str) -> Both:
    text = Both(en)
    text.de = de
    return text


@lru_cache(1)
def mac_language() -> str:
    try:
        run = subprocess.run(["/usr/bin/defaults", "read", "-g", "AppleLanguages"], stdin=subprocess.DEVNULL,
                             capture_output=True, timeout=5)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    found = re.search(r"[A-Za-z]{2,3}", run.stdout.decode("utf-8", "replace"))  # erste Sprache der Liste
    return found[0].lower() if found else ""


def german() -> bool:
    if MAC:
        return mac_language() == "de"
    return ctypes.windll.kernel32.GetUserDefaultUILanguage() & 0x3FF == 0x07


def own_language(text: str) -> str:
    return text.de if isinstance(text, Both) and german() else str(text)


def say(en: str, de: str) -> str:
    return de if german() else en


# ---------- Freigaben (nur in den Einstellungen des Konnektors änderbar) ----------

SWITCHES = {
    "allow_print": "Allow starting prints",
    "print_without_asking": "Start prints without asking",
    "print_despite_warnings": "Start without asking despite warnings",
    "print_after_finish": "Start without asking after a finished print",
    "allow_control": "Allow controlling the printer",
    "allow_stop": "Allow stopping prints or single parts",
    "control_without_asking": "Resume, stop and skip without asking",
}


def read_switches(env: Callable[[str], str]) -> dict[str, Any]:
    out: dict[str, Any] = {k: env("BAMBU_" + k.upper()).lower() == "true" for k in SWITCHES}
    hours = env("BAMBU_MAX_AUTO_HOURS").replace(",", ".")
    try:
        out["max_auto_hours"] = float(hours) if hours else 0.0
    except ValueError:
        raise ValueError("The setting 'Longest print without asking' is not a number.") from None
    out["quiet_hours"] = env("BAMBU_QUIET_HOURS")
    in_quiet_hours(out["quiet_hours"], datetime.now())  # Tippfehler sofort melden
    return out


def in_quiet_hours(text: str, now: datetime) -> bool:
    if not text:
        return False
    m = re.fullmatch(r"\s*(\d{1,2})(?::(\d\d))?\s*[-–]\s*(\d{1,2})(?::(\d\d))?\s*", text)
    if not m or int(m[1]) > 24 or int(m[3]) > 24 or int(m[2] or 0) > 59 or int(m[4] or 0) > 59:
        raise ValueError("Please write the setting 'Quiet hours' like 22:00-07:00.")
    start, end = int(m[1]) * 60 + int(m[2] or 0), int(m[3]) * 60 + int(m[4] or 0)
    minute = now.hour * 60 + now.minute
    return start <= minute < end if start <= end else minute >= start or minute < end


def reasons_to_ask(switches: dict[str, Any], check: dict[str, Any], state: str, own_file: bool,
                   now: datetime) -> list[str]:
    """Warum trotz Automatik ein Mensch gefragt wird. Leer heißt: Start ohne Rückfrage erlaubt."""
    if not switches["print_without_asking"]:
        return [both("asking is switched on", "Rückfrage ist eingeschaltet")]
    out = []
    if not own_file:
        out.append(both("the connector did not slice this file in this session",
                        "Datei wurde nicht in dieser Sitzung vom Konnektor geslict"))
    if check["warnings"] and not switches["print_despite_warnings"]:
        out.append(both("there are warnings", "es gibt Warnungen"))
    if state != "IDLE" and not switches["print_after_finish"]:
        out.append(both("the last print may still be on the plate",
                        "der letzte Druck liegt vielleicht noch auf der Platte"))
    limit = switches["max_auto_hours"]
    if limit > 0 and check["print_time_minutes"] > limit * 60:
        out.append(both(f"the print takes longer than {limit:g} hours", f"Druck dauert länger als {limit:g} Stunden"))
    if in_quiet_hours(switches["quiet_hours"], now):
        out.append(both("it is quiet hours", "es ist Ruhezeit"))
    return out


# Texte kommen als Argumente, nie als Teil des Skripts: Dateinamen dürfen kein AppleScript werden.
MAC_WINDOW = """on run argv
    activate
    set answer to display dialog (item 2 of argv) with title (item 1 of argv) ¬
        buttons {item 3 of argv, item 4 of argv} default button 1 cancel button 1 ¬
        with icon caution giving up after ((item 5 of argv) as integer)
    if gave up of answer then return "no"
    if button returned of answer is (item 4 of argv) then return "yes"
    return "no"
end run"""


def ask_user_mac(title: str, text: str, seconds: int) -> bool:
    try:
        run = subprocess.run(["/usr/bin/osascript", "-e", MAC_WINDOW, title, text, say("No", "Nein"), say("Yes", "Ja"),
                              str(seconds)], stdin=subprocess.DEVNULL, capture_output=True, timeout=seconds + 15)
    except (OSError, subprocess.TimeoutExpired):
        return False
    return run.returncode == 0 and run.stdout.strip() == b"yes"


def ask_user(text: str, seconds: int = 120) -> bool:
    """Fragt mit einem Fenster nach. Nur ein Mensch am PC kann zustimmen; Zeitablauf und Fehler heißen Nein."""
    title = say("Bambu connector for Claude", "Bambu-Konnektor für Claude")
    if MAC:
        return ask_user_mac(title, text, seconds)
    yes_no, warning, default_no, topmost, foreground = 0x4, 0x30, 0x100, 0x40000, 0x10000
    box = ctypes.windll.user32.MessageBoxTimeoutW
    box.argtypes = [ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_wchar_p, ctypes.c_uint, ctypes.c_ushort, ctypes.c_uint]
    return box(None, text, title,
               yes_no | warning | default_no | topmost | foreground,
               0, seconds * 1000) == 6


# ---------- Upload ----------

class PrinterFtp(ftplib.FTP_TLS):
    """FTP mit sofortigem TLS (Port 990). Prüft auf jeder Verbindung, ob es der richtige Drucker ist."""

    def __init__(self, context: ssl.SSLContext, trusted: Callable[[Any], bool], timeout: float) -> None:
        super().__init__(context=context, timeout=timeout)
        self._trusted, self._control = trusted, None

    def _secure(self, sock: Any, session: Any = None) -> ssl.SSLSocket:
        sock = self.context.wrap_socket(sock, session=session)
        if not self._trusted(sock):
            sock.close()
            raise RuntimeError("The device's certificate does not match the serial number you entered.")
        return sock

    @property
    def sock(self) -> Any:
        return self._control

    @sock.setter
    def sock(self, value: Any) -> None:
        plain = value is not None and not isinstance(value, ssl.SSLSocket)
        self._control = self._secure(value) if plain else value

    def ntransfercmd(self, cmd: str, rest: Any = None) -> tuple[Any, Any]:
        conn, size = ftplib.FTP.ntransfercmd(self, cmd, rest)
        return self._secure(conn, self._control.session), size

    def upload(self, path: Path, name: str) -> None:
        self.voidcmd("TYPE I")
        conn = self.transfercmd(f"STOR {name}")
        try:
            with path.open("rb") as f:
                while block := f.read(262144):
                    conn.sendall(block)
            # Ohne TLS-Abschluss (Bambu-Drucker beantworten ihn nicht), aber erst nach dem Ende der Gegenseite
            # schließen: Ein sofortiges close() kann die letzten Daten verwerfen.
            conn.shutdown(socket.SHUT_WR)
            conn.settimeout(5)
            try:
                while conn.recv(65536):
                    pass
            except OSError:
                pass
        finally:
            conn.close()
        self.voidresp()

    def remote_size(self, name: str) -> int | None:
        conn = self.transfercmd("LIST")
        text = b""
        try:
            while part := conn.recv(65536):
                text += part
        except ssl.SSLError:
            pass
        finally:
            conn.close()
        self.voidresp()
        for line in text.decode("utf-8", "replace").splitlines():
            parts = line.split(None, 8)
            if len(parts) == 9 and parts[8] == name and parts[4].isdigit():
                return int(parts[4])
        return None


@contextmanager
def storage(host: str, code: str, context: ssl.SSLContext, trusted: Callable[[Any], bool]) -> Iterator[PrinterFtp]:
    ftp = PrinterFtp(context, trusted, 60)
    try:
        ftp.connect(host, 990, timeout=15)
        ftp.login("bblp", code, secure=False)
        ftp.prot_p()
        yield ftp
    except ftplib.error_perm as e:
        if str(e).startswith("530"):
            raise RuntimeError("The printer refuses the access code for the file transfer.") from None
        raise RuntimeError(f"The printer does not accept the file ({e}). Usually the USB stick or SD card is "
                           "missing in the printer, or it is full.") from None
    except (OSError, EOFError, ftplib.Error) as e:
        raise RuntimeError(f"File transfer failed: {e}. Check Developer Mode at the printer and the "
                           "USB stick or SD card.") from None
    finally:
        ftp.close()


def upload(host: str, code: str, context: ssl.SSLContext, trusted: Callable[[Any], bool], path: Path,
           name: str) -> None:
    with storage(host, code, context, trusted) as ftp:
        ftp.upload(path, name)
        size = ftp.remote_size(name)
    if size != path.stat().st_size:
        raise RuntimeError(f"The file did not arrive completely ({size} instead of {path.stat().st_size} bytes). "
                           "Nothing was started.")


def check_storage(host: str, code: str, context: ssl.SSLContext, trusted: Callable[[Any], bool], write: bool) -> None:
    """Meldet sich an; mit write wird eine eigene kleine Testdatei geschrieben, geprüft und wieder gelöscht."""
    name = f"claude_test_{time.time_ns()}.txt"
    with storage(host, code, context, trusted) as ftp:
        if not write:
            ftp.remote_size(name)
            return
        with tempfile.TemporaryDirectory(prefix="bambu-mcp-") as tmp:
            f = Path(tmp) / name
            f.write_text("Test by the Bambu connector, can be deleted.", encoding="utf-8")
            ftp.upload(f, name)
            size, expected = ftp.remote_size(name), f.stat().st_size
        ftp.delete(name)
    if size != expected:
        raise RuntimeError("The test file did not arrive completely. Check the USB stick or SD card.")


def remote_name(path: Path) -> str:
    """Eindeutiger, einfacher Name; ein vorhandener Druck auf dem Drucker wird nie überschrieben."""
    stem = re.sub(r"(\.gcode)?\.3mf$", "", path.name, flags=re.I)
    stem = re.sub(r"[^A-Za-z0-9_-]+", "_", stem).strip("_")[:40] or "print"
    return f"{stem}_{time.strftime('%m%d-%H%M%S')}.gcode.3mf"


# ---------- Druckauftrag ----------

def print_command(name: str, plate: int, sd_path: bool, filament_count: int, matches: list[dict[str, Any]],
                  dual: bool, bed_leveling: str, flow_calibration: str, timelapse: bool) -> dict[str, Any]:
    mapping = [-1] * filament_count
    mapping2 = [{"ams_id": 255, "slot_id": 255} for _ in range(filament_count)]
    use_ams = False
    for m in matches:
        ams, slot, i = m["ams_id"], m["slot_id"], int(m["filament"]) - 1
        if ams in (254, 255):
            mapping[i], mapping2[i] = ams, {"ams_id": ams, "slot_id": 0}
        else:
            use_ams = True
            mapping[i] = ams if ams >= 128 else ams * 4 + slot
            mapping2[i] = {"ams_id": ams, "slot_id": slot}
    level = {"off": 0, "on": 1, "auto": 2}
    command = {
        "command": "project_file", "param": f"Metadata/plate_{plate}.gcode",
        "project_id": "0", "profile_id": "0", "task_id": "0", "subtask_id": "0",
        "subtask_name": name.removesuffix(".gcode.3mf"), "file": name,
        "url": f"file:///sdcard/{name}" if sd_path else f"ftp:///{name}",
        "md5": "", "bed_type": "auto", "timelapse": timelapse,
        "bed_leveling": bed_leveling != "off", "bed_levelling": bed_leveling != "off",
        "auto_bed_leveling": level[bed_leveling],
        "flow_cali": flow_calibration == "on", "extrude_cali_flag": level[flow_calibration],
        "vibration_cali": False, "layer_inspect": True, "cfg": "0",
        "use_ams": use_ams, "ams_mapping": mapping, "ams_mapping2": mapping2,
    }
    if dual:
        command["nozzle_offset_cali"] = 2
    return command
