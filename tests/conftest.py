"""Gemeinsame Testumgebung.

Die Tests brauchen Windows und ein installiertes Bambu Studio. Sie benutzen nur einen eigenen Datenordner und
einen simulierten Drucker auf 127.0.0.1. Eigene Profile, echte Drucker und die Bambu-Cloud bleiben unberührt.
"""
import json
import os
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

sys.path[:0] = [str(Path(__file__).parents[1] / "src"), str(Path(__file__).parent)]
for name in [k for k in os.environ if k.startswith("BAMBU_") and k != "BAMBU_STUDIO_EXE"]:
    del os.environ[name]

import server as S  # noqa: E402
from fake_printer import FakePrinter  # noqa: E402

PLA = "Bambu PLA Basic @BBL X2D 0.4 nozzle"
X2D = "Bambu Lab X2D 0.4 nozzle"
STANDARD = "0.20mm Standard @BBL X2D"
SWITCHES = ("ALLOW_PRINT", "PRINT_WITHOUT_ASKING", "PRINT_DESPITE_WARNINGS", "PRINT_AFTER_FINISH",
            "ALLOW_CONTROL", "ALLOW_STOP", "CONTROL_WITHOUT_ASKING")


def cube_stl(size: float = 20) -> str:
    p = [(x * size, y * size, z * size) for z in (0, 1) for y in (0, 1) for x in (0, 1)]
    quads = [(0, 2, 3, 1), (4, 5, 7, 6), (0, 1, 5, 4), (2, 6, 7, 3), (0, 4, 6, 2), (1, 3, 7, 5)]
    out = ["solid cube"]
    for a, b, c, d in quads:
        for tri in ((a, b, c), (a, c, d)):
            out += ["facet normal 0 0 0", "outer loop", *("vertex %g %g %g" % p[i] for i in tri),
                    "endloop", "endfacet"]
    return "\n".join([*out, "endsolid cube"])


@pytest.fixture(scope="session")
def studio() -> Path:
    try:
        return S.studio_exe()
    except RuntimeError:
        pytest.skip("Bambu Studio ist nicht installiert")


@pytest.fixture(scope="session")
def profiles(studio, tmp_path_factory) -> Path:
    """Datenordner mit den mitgelieferten Profilen, getrennt von dem des Nutzers."""
    data = tmp_path_factory.mktemp("studio-data")
    shutil.copytree(studio.parent / "resources/profiles/BBL", data / "system/BBL")
    shutil.copy2(studio.parent / "resources/profiles/BBL.json", data / "system")
    (data / "BambuStudio.conf").write_text(json.dumps({
        "app": {"curr_bed_type": "4"},
        "presets": {"machine": X2D, "process": STANDARD, "filaments": [PLA]}}), encoding="utf-8")
    os.environ["BAMBU_STUDIO_DATA"] = str(data)
    return data


@pytest.fixture(scope="session")
def cube(tmp_path_factory) -> Path:
    path = tmp_path_factory.mktemp("modelle ä") / "Würfel.stl"
    path.write_text(cube_stl(), encoding="utf-8")
    return path


@pytest.fixture(scope="session")
def sliced(profiles, cube, tmp_path_factory) -> dict[str, Path]:
    """Einmal geslicte Dateien, die mehrere Tests benutzen."""
    out = tmp_path_factory.mktemp("sliced")
    obj = {"path": str(cube)}
    jobs = {
        "two_colors": (S.Options(filaments=[PLA, PLA], filament_colors=["#FF0000", "#0000FF"], events=[
            S.LayerEvent(height_mm=8, action="change_filament", filament=2)]), {"src": cube}),
        "four_parts": (S.Options(filament_colors=["#00AE42"]), {"plates": [S.Plate(objects=[
            S.PlateObject(**obj, copies=4)])]}),
        "P1S": (S.Options(machine="P1S", filament_colors=["#FFFFFF"]), {"src": cube}),
        "H2C": (S.Options(machine="H2C"), {"src": cube}),
    }

    def one(name: str) -> tuple[str, Path]:
        path = out / f"{name}.gcode.3mf"
        options, source = jobs[name]
        S.run_slice(path, options, **source)
        return name, path
    with ThreadPoolExecutor(3) as pool:
        return dict(pool.map(one, jobs))


@pytest.fixture(scope="session")
def fake(studio, tmp_path_factory) -> FakePrinter:
    try:
        return FakePrinter(tmp_path_factory.mktemp("fake-studio"), studio)
    except OSError as e:
        pytest.skip(f"Ein Port des simulierten Druckers ist belegt: {e}")


@pytest.fixture
def printer(fake, monkeypatch, tmp_path):
    """Simulierter X2D mit Zugang; alle Freigaben aus, Rückfragen beantwortet der Test."""
    fake.reset()
    for key in SWITCHES:
        monkeypatch.setenv("BAMBU_" + key, "false")
    monkeypatch.setenv("BAMBU_STUDIO_EXE", str(fake.exe))
    monkeypatch.setenv("BAMBU_CONNECTOR_DATA", str(tmp_path / "jobs"))
    monkeypatch.setenv("BAMBU_HOST", "127.0.0.1")
    monkeypatch.setenv("BAMBU_SERIAL", fake.serial)
    monkeypatch.setenv("BAMBU_ACCESS_CODE", "good")
    monkeypatch.setenv("BAMBU_MAX_AUTO_HOURS", "")
    monkeypatch.setenv("BAMBU_QUIET_HOURS", "")
    monkeypatch.setattr(S.printing, "ask_user", fake.ask)
    S.OWN_FILES.clear()

    def allow(*names: str) -> None:
        for n in names:
            assert n in SWITCHES
            monkeypatch.setenv("BAMBU_" + n, "true")

    def become(serial: str) -> None:
        fake.serial = serial
        monkeypatch.setenv("BAMBU_SERIAL", serial)
    fake.allow, fake.become, fake.setenv = allow, become, monkeypatch.setenv
    return fake


def wait_until(test, seconds: float = 5) -> bool:
    end = time.time() + seconds
    while time.time() < end:
        if test():
            return True
        time.sleep(0.05)
    return False
