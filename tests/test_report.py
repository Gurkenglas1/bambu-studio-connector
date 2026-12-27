"""Der Fehlerbericht darf nichts Privates enthalten. Läuft auch ohne Bambu Studio."""
import asyncio
import json
import tomllib
from pathlib import Path

import pytest

import report
import server as S

ROOT = Path(__file__).parents[1]


@pytest.fixture
def clean(monkeypatch, tmp_path):
    report.errors.clear()
    S.LAST_TEST.clear()
    for key, value in {"BAMBU_HOST": "192.0.2.17, printer.example", "BAMBU_SERIAL": "00M00A000000001,00M00A000000002",
                       "BAMBU_ACCESS_CODE": "k7Pq92xz,abcd1234", "BAMBU_STUDIO_DATA": str(tmp_path),
                       "USERNAME": "Erika", "COMPUTERNAME": "ERIKA-PC"}.items():
        monkeypatch.setenv(key, value)
    yield
    report.errors.clear()
    S.LAST_TEST.clear()


@pytest.mark.parametrize("text", [
    r"File not found: C:\Users\Erika\Secret Plans\part one.stl",
    r"'C:\Users\Erika\Secret Plans\x' already exists",
    r"\\nas\Secret Plans\part.3mf already exists. Choose another",
    "C:/Users/Erika/Secret Plans/part.stl failed",
    "File not found: /Users/erika/Secret Plans/part one.stl",
    "'/Volumes/nas/Secret Plans/x' already exists",
    "~/Secret Plans/part.3mf already exists. Choose another",
    "login k7Pq92xz at 192.0.2.17 or printer.example refused",
    "user erika on erika-pc, mail erika.m@example.org",
    "10.1.2.3 fe80::1:2:3:4 aa:bb:cc:dd:ee:ff 01P00A123456789",
])
def test_private_values_are_removed(clean, text):
    out = report.scrub(text, ["k7Pq92xz", "192.0.2.17", "printer.example"], report.computer_names()).lower()
    for word in ("erika", "secret", "plans", "part", "k7pq", "192.0", "printer.example", "example.org", "10.1.2",
                 "fe80", "aa:bb", "01p00a", "nas"):
        assert word not in out, out


def test_useful_text_survives():
    text = "Slicing failed (code -50): Bambu Studio 02.09.02.65, 0.20mm Standard @BBL X1C, error 0500806E at 12:30"
    assert report.scrub(text, [""], ["", "x"]) == text


def test_errors_are_remembered_without_names(clean):
    async def fail(tool, arguments):
        with pytest.raises(Exception):
            await S.mcp.call_tool(tool, arguments)
    asyncio.run(fail("inspect_3mf", {"path": r"C:\Kunden\Meier Halter.3mf"}))
    asyncio.run(fail("printer_status", {"printer": "Garage"}))
    S.LAST_TEST.append({"check": "Camera", "result": "ERROR", "detail": "192.0.2.17 does not answer"})
    text = asyncio.run(S.create_problem_report())
    assert "`inspect_3mf`" in text and "`printer_status`" in text and S.VERSION in text and "Camera: ERROR" in text
    for word in ("Kunden", "Meier", "Halter", "Garage", "192.0.2", "00M00A", "k7Pq", "abcd1234", "Erika"):
        assert word.lower() not in text.lower(), text


def test_own_presets_are_named_by_their_template(clean, tmp_path):
    for folder, name, more in (("system/BBL", "0.20mm Standard", {}), ("user/1", "Omas Lampe", {"inherits": "0.20mm Standard"})):
        path = tmp_path / folder / "process"
        path.mkdir(parents=True)
        (path / "p.json").write_text(json.dumps({"name": name, **more}), encoding="utf-8")
    (tmp_path / "BambuStudio.conf").write_text(json.dumps(
        {"app": {"version": "02.09.02.65"}, "presets": {"process": "Omas Lampe"}}), encoding="utf-8")
    report.errors.append({"time": "1:00", "tool": "x", "text": "The process preset 'Omas Lampe' does not fit", "names": set()})
    text = asyncio.run(S.create_problem_report())
    assert "own preset based on 0.20mm Standard" in text and "02.09.02.65" in text and "Omas" not in text


def test_version_is_the_same_everywhere():
    manifest = json.loads((ROOT / "manifest.json").read_text(encoding="utf-8"))
    project = tomllib.loads((ROOT / "pyproject.toml").read_text(encoding="utf-8"))["project"]["version"]
    assert manifest["version"] == S.VERSION and project == S.VERSION.replace("-beta.", "b")
    assert {t["name"] for t in manifest["tools"]} == {t.name for t in asyncio.run(S.mcp.list_tools())}
