"""Mac-Unterstützung. Die meisten Tests spielen macOS nur nach und laufen überall, auch ohne Bambu Studio."""
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

import printing
import server as S

on_mac = pytest.mark.skipif(sys.platform != "darwin", reason="braucht macOS")


@pytest.fixture
def mac(monkeypatch, tmp_path):
    """Heimordner mit einem leeren BambuStudio.app; merkt sich alle gestarteten Programme."""
    app = tmp_path / "Applications/BambuStudio.app"
    (app / "Contents/MacOS").mkdir(parents=True)
    (app / "Contents/MacOS/BambuStudio").touch()
    (app / "Contents/Resources").mkdir()
    for name in ("BAMBU_STUDIO_EXE", "BAMBU_STUDIO_DATA", "BAMBU_CONNECTOR_DATA", "APPDATA", "LOCALAPPDATA"):
        monkeypatch.delenv(name, raising=False)
    fake = SimpleNamespace(app=app, home=tmp_path, calls=[], code=0, out=b"")

    def run(cmd, **_):
        fake.calls.append(cmd)
        if fake.code is None:
            raise subprocess.TimeoutExpired(cmd, 1)
        return SimpleNamespace(returncode=fake.code, stdout=fake.out, stderr=b"")
    monkeypatch.setattr(printing, "MAC", True)
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(subprocess, "run", run)
    printing.mac_language.cache_clear()
    yield fake
    printing.mac_language.cache_clear()


def test_paths(mac, monkeypatch):
    monkeypatch.setenv("BAMBU_STUDIO_EXE", str(mac.app))  # das Programm, wie man es im Finder sieht
    assert S.studio_exe() == mac.app / "Contents/MacOS/BambuStudio"
    assert S.resources() == mac.app / "Contents/Resources"
    assert S.data_dir() == mac.home / "Library/Application Support/BambuStudio"
    assert S.jobs_file() == mac.home / "Library/Application Support/bambu-connector/jobs.json"


@pytest.mark.skipif(Path("/Applications/BambuStudio.app").exists(), reason="echtes Bambu Studio hat Vorrang")
def test_program_is_found_in_the_home_folder(mac):
    assert S.studio_exe() == mac.app / "Contents/MacOS/BambuStudio"
    (mac.app / "Contents/MacOS/BambuStudio").unlink()
    with pytest.raises(RuntimeError, match="BambuStudio.app"):
        S.studio_exe()


def test_studio_is_opened_as_an_app(mac, monkeypatch):
    monkeypatch.setenv("BAMBU_STUDIO_EXE", str(mac.app))
    S.open_studio(Path("part.3mf"))
    assert mac.calls == [["/usr/bin/open", "-a", str(mac.app), "part.3mf"]]
    mac.code = 1
    with pytest.raises(RuntimeError, match="could not be started"):
        S.open_studio(Path("part.3mf"))


@pytest.mark.parametrize("out, german", [(b'(\n    "de-DE",\n    "en-US"\n)\n', True),
                                         (b'(\n    "en-US",\n    "de-DE"\n)\n', False), (b"", False)])
def test_language(mac, out, german):
    mac.out = out
    assert printing.german() is german


@pytest.mark.parametrize("code, out, yes", [(0, b"yes\n", True), (0, b"no\n", False), (0, b"", False),
                                            (1, b"yes\n", False), (None, b"", False)],
                         ids=["yes", "timed-out", "empty", "cancelled", "hangs"])
def test_only_a_clear_yes_counts(mac, monkeypatch, code, out, yes):
    monkeypatch.setattr(printing, "german", lambda: False)
    mac.code, mac.out = code, out
    text = 'Print "x" & (do shell script "true")?'
    assert printing.ask_user(text, 1) is yes
    cmd = mac.calls[-1]
    assert cmd[2] == printing.MAC_WINDOW and text in cmd[3:]  # der Text steht nie im Skript


@on_mac
def test_window_script_is_valid(tmp_path):
    run = subprocess.run(["/usr/bin/osacompile", "-o", str(tmp_path / "w.scpt"), "-e", printing.MAC_WINDOW],
                         capture_output=True)
    assert run.returncode == 0, run.stderr


@on_mac
def test_nobody_answers_means_no():
    assert printing.ask_user("Test", 1) is False
