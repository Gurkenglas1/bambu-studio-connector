"""Fehlerbericht zum Kopieren in ein GitHub-Issue, ohne Zugangsdaten, Pfade und eigene Namen.

Fehler werden nur im Arbeitsspeicher gemerkt. Dieses Modul sendet und speichert nichts.
"""
from __future__ import annotations

import os
import platform
import re
import socket
from collections import deque
from collections.abc import Iterable
from datetime import datetime
from pathlib import Path
from typing import Any

from mcp.server.fastmcp import FastMCP

ISSUES = "https://github.com/Gurkenglas1/bambu-studio-connector/issues/new/choose"
FILES = r"\.(?:gcode\.3mf|3mf|stl|obj|step|stp|gcode|json)"
errors: deque[dict[str, Any]] = deque(maxlen=5)


def names_in(value: Any) -> set[str]:
    """Dateinamen und freie Namen aus den Argumenten eines Aufrufs; sie können Privates verraten."""
    if isinstance(value, dict):
        own = {v for k, v in value.items() if k in ("name", "printer") and isinstance(v, str)}
        return own.union(*(names_in(v) for v in value.values()))
    if isinstance(value, (list, tuple)):
        return set().union(*(names_in(v) for v in value))
    if isinstance(value, str) and re.search(FILES + r"$", value, re.I):
        name = re.split(r"[\\/]", value)[-1]
        return {name, re.sub(FILES + r"$", "", name, flags=re.I)}
    return set()


def scrub(text: str, secrets: Iterable[str] = (), names: Iterable[str] = ()) -> str:
    """Entfernt bekannte Werte und alles, was nach Pfad, Adresse, Seriennummer oder E-Mail aussieht."""
    for words, mark in ((secrets, "[removed]"), (names, "[name]")):
        for word in sorted({w for w in words if w and len(w) > 1}, key=len, reverse=True):
            text = re.sub(rf"(?<!\w){re.escape(word)}(?!\w)", mark, text, flags=re.I)
    # In Anführungszeichen dürfen Pfade Leerzeichen enthalten, sonst enden sie an der Dateiendung oder am Zeilenende.
    mac = r"(?<![\w/.])(?:~|/(?:Users|Volumes|Applications|Library|private|var|tmp|home|opt))/"
    path = rf"(?:[A-Za-z]:[\\/]|\\\\|{mac})"
    text = re.sub(rf"(['\"]){path}.*?\1", "[path]", text)
    text = re.sub(rf"{path}[^\n\"'<>|]*?{FILES}\b", "[path]", text, flags=re.I)
    text = re.sub(rf"{path}[^\n\"'<>|]*", "[path]", text)
    text = re.sub(r"[\w.+-]+@[\w-]+\.[\w.-]+", "[e-mail]", text)
    text = re.sub(r"\b(?:0|[1-9]\d{0,2})(?:\.(?:0|[1-9]\d{0,2})){3}\b", "[address]", text)
    text = re.sub(r"\b(?:[0-9a-f]{2}[:-]){5}[0-9a-f]{2}\b", "[address]", text, flags=re.I)
    text = re.sub(r"(?<![\w:])(?:[0-9a-f]{0,4}:){3,7}[0-9a-f]{1,4}\b", "[address]", text, flags=re.I)
    return re.sub(r"\b(?=[A-Z]*\d)(?=\d*[A-Z])[0-9A-Z]{15}\b", "[serial]", text)


def computer_names() -> list[str]:
    found = [os.environ.get("USERNAME", ""), os.environ.get("USER", ""), os.environ.get("COMPUTERNAME", ""), Path.home().name]
    try:
        found.append(socket.gethostname())
    except OSError:
        pass
    return found


class Server(FastMCP):
    """Merkt sich die letzten Fehlermeldungen für den Bericht."""

    async def call_tool(self, name: str, arguments: dict[str, Any]) -> Any:
        try:
            return await super().call_tool(name, arguments)
        except Exception as e:
            errors.append({"time": datetime.now().strftime("%H:%M"), "tool": name, "text": str(e),
                           "names": names_in(arguments)})
            raise


def write(facts: dict[str, Any], test: list[dict[str, str]], secrets: list[str], names: list[str]) -> str:
    names = [*names, *computer_names()]
    mac = platform.mac_ver()[0]
    system = f"macOS: {mac}" if mac else f"Windows: {platform.version()}"
    lines = ["### Bambu Studio connector report", ""]
    lines += [f"- {k}: {scrub(str(v), secrets, names)}" for k, v in facts.items()]
    lines += [f"- {system} ({platform.machine()})", f"- Python: {platform.python_version()}"]
    if test:
        lines += ["", "**Last connection test**", ""]
        lines += [f"- {s['check']}: {s['result']} - {scrub(s['detail'], secrets, names)}" for s in test]
    lines += ["", "**Last errors**", ""]
    for e in errors:
        text = scrub(e["text"], secrets, [*names, *e["names"]]).replace("```", "'''")
        lines += [f"{e['time']} `{e['tool']}`", "```text", text[:1500], "```"]
    if not errors:
        lines.append("None since the connector was started.")
    return "\n".join(lines)
