"""Slicen, Sperren und Profile mit dem installierten Bambu Studio."""
import asyncio
import json
import shutil
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

import server as S
from conftest import PLA, STANDARD, X2D

STEP = Path(__file__).with_name("assembly.step")


def config(path):
    with zipfile.ZipFile(path) as z:
        return json.loads(z.read("Metadata/project_settings.config"))


def member(path, name):
    with zipfile.ZipFile(path) as z:
        return z.read("Metadata/" + name).decode()


@pytest.fixture
def cut(profiles, cube, tmp_path):
    """Slict den Würfel (oder src) und gibt Ergebnis und Datei zurück."""
    def run(src=cube, plates=None, events=None, **options):
        out = tmp_path / f"{len(list(tmp_path.iterdir()))}.gcode.3mf"
        opt = S.Options(events=[S.LayerEvent(**e) for e in events or []] or None, **options)
        if plates:
            return S.run_slice(out, opt, plates=[S.Plate(**p) for p in plates]), out
        return S.run_slice(out, opt, src=src), out
    return run


# ---------- Slicen ----------

def test_values_reach_the_sliced_file(cut):
    info, out = cut(settings={"wall_loops": 4, "sparse_infill_density": "25%", "brim_type": "outer_only"},
                    filament_settings={"nozzle_temperature": 225, "textured_plate_temp": 60},
                    machine_settings={"retraction_length": 0.6})
    found = config(out)
    assert found["wall_loops"] == "4" and found["sparse_infill_density"] == "25%"
    assert found["brim_type"] == "outer_only"
    assert set(found["nozzle_temperature"]) == {"225"} and found["textured_plate_temp"][0] == "60"
    assert set(found["retraction_length"]) == {"0.6"}
    plate = info["plates"][0]
    assert plate["print_time_minutes"] > 1 and plate["weight_g"] > 1 and not plate["outside_plate"]


def test_inherited_machine_values_are_not_lost(cut):
    """Die Kommandozeile von Bambu Studio übergeht Vererbung ohne Warnung; der Konnektor löst sie selbst auf."""
    _, out = cut()
    assert config(out)["machine_start_gcode"].strip() and "M104" in member(out, "plate_1.gcode")


def test_all_printers_and_nozzles(profiles, cube, tmp_path):
    """Alle Bambu-Drucker mit allen Düsen einfarbig, mit der 0,4-mm-Düse auch mit Filamentwechsel."""
    machines = [n for n, _ in S.Presets.load().visible("machine")]
    jobs = [(m, False) for m in machines] + [(m, True) for m in machines if m.endswith(" 0.4 nozzle")]
    assert len(machines) >= 40

    def one(i):
        machine, two = jobs[i]
        opt = S.Options(machine=machine)
        if two:
            opt.filaments = [S.Presets.load().default_filament(machine)] * 2
            opt.events = [S.LayerEvent(height_mm=10, action="change_filament", filament=2)]
        try:
            plate = S.run_slice(tmp_path / f"{i}.gcode.3mf", opt, src=cube)["plates"][0]
        except Exception as e:
            return f"{machine}, {two=}: {e}"
        good = plate["weight_g"] > 1 and not plate["outside_plate"] and len(plate["filaments"]) == 1 + two
        return None if good else f"{machine}, {two=}: {plate}"
    with ThreadPoolExecutor(6) as pool:
        assert not [x for x in pool.map(one, range(len(jobs))) if x]


def test_pause_and_filament_change(cut, sliced):
    _, out = cut(events=[{"height_mm": 10, "action": "pause"}])
    assert member(out, "plate_1.gcode").count("\nM400 U1\n") == 1
    assert len(S.read_sliced(sliced["two_colors"])["plates"][0]["filaments"]) == 2


def test_plates_objects_and_height_ranges(cut, cube):
    info, out = cut(plates=[
        {"objects": [{"path": str(cube), "copies": 2, "settings": {"wall_loops": 5}},
                     {"path": str(cube), "height_ranges": [
                         {"from_mm": 3, "to_mm": 9, "settings": {"sparse_infill_density": "70%"}}]}]},
        {"name": "Zwei", "objects": [{"path": str(cube), "scale": 2}]}])
    assert len(info["plates"]) == 2
    model = member(out, "model_settings.config")
    assert model.count('key="wall_loops" value="5"') == 2
    assert "70%" in member(out, "layer_config_ranges.xml")


def test_modifier_and_cutout(cut, cube):
    part = {"path": str(cube), "group": 1}
    _, out = cut(plates=[{"objects": [
        part, {**part, "role": "negative", "scale": 0.5, "lift": 10},
        {**part, "role": "modifier", "scale": 0.5, "settings": {"sparse_infill_density": "90%"}}]}])
    model = member(out, "model_settings.config")
    assert "negative_part" in model and "modifier_part" in model and "90%" in model


def test_3mf_keeps_its_own_changes(cut):
    _, first = cut(settings={"brim_type": "outer_only"})
    _, second = cut(src=first, settings={"top_shell_layers": 7})
    assert config(second)["brim_type"] == "outer_only" and config(second)["top_shell_layers"] == "7"


def test_step_assembly(cut):
    info, _ = cut(src=STEP)
    assert info["plates"][0]["weight_g"] > 0


def test_no_local_path_in_result(cut, cube):
    _, out = cut()
    with zipfile.ZipFile(out) as z:
        assert not any(str(cube.parent).encode() in z.read(n) or cube.parent.as_posix().encode() in z.read(n)
                       for n in z.namelist())


# ---------- Sperren ----------

@pytest.mark.parametrize("options", [
    {"settings": {"post_process": "calc.exe"}},
    {"settings": {"layer_change_gcode": "x"}},
    {"settings": {"compatible_printers": "x"}},
    {"filament_settings": {"nozzle_temperature": 300}},
    {"filament_settings": {"nozzle_temperature": "nan"}},
    {"filament_settings": {"nozzle_temperature_range_high": 400, "nozzle_temperature": 380}},
    {"filament_settings": {"textured_plate_temp": 100}},
    {"filament_settings": {"filament_start_gcode": "M104 S400"}},
    {"filament_settings": {"filament_max_volumetric_speed": 90}},
    {"filament_settings": {"filament_dev_ams_drying_temperature": 90}},
    {"machine_settings": {"machine_start_gcode": "x"}},
    {"machine_settings": {"machine_max_speed_x": 9999}},
    {"machine_settings": {"printable_height": 400}},
    {"machine_settings": {"nozzle_diameter": 0.8}},
    {"machine_settings": {"extruder_clearance_height_to_rod": 1}},
    {"machine_settings": {"retraction_length": 50}},
], ids=lambda o: "-".join(next(iter(o.values()))))
def test_dangerous_values_are_locked(cut, options, tmp_path):
    with pytest.raises(ValueError):
        cut(**options)
    assert not list(tmp_path.glob("*.3mf"))


@pytest.mark.parametrize("objects", [
    [{"position": [10, 10]}, {}], [{"position": [400, 400]}], [{"position": [100, 100]}, {"position": [105, 105]}],
    [{"filament": 2}], [{"role": "negative"}], [{"settings": {"gibtsnicht": 1}}],
], ids=["mixed", "outside", "overlap", "filament", "only-cutout", "unknown-setting"])
def test_impossible_plates(cut, cube, objects):
    with pytest.raises((ValueError, RuntimeError)):
        cut(plates=[{"objects": [{"path": str(cube), **o} for o in objects]}])


# ---------- Profile ----------

@pytest.fixture
def clean_user(profiles):
    """Leere Nutzerordner, wie Bambu Studio sie beim ersten Start anlegt."""
    for kind in S.KINDS:
        (profiles / "user/default" / kind).mkdir(parents=True)
    yield
    shutil.rmtree(profiles / "user")


def test_saved_preset_is_usable_and_never_overwritten(clean_user, cut):
    S.write_preset("process", "Test Ä", STANDARD, {"wall_loops": 4})
    assert config(cut(process="Test Ä")[1])["wall_loops"] == "4"
    with pytest.raises(ValueError, match="already exists"):
        S.write_preset("process", "test ä", STANDARD, {"wall_loops": 5})
    with pytest.raises(ValueError):
        S.write_preset("process", "..\\..\\x", STANDARD, {"wall_loops": 5})


@pytest.mark.parametrize("key, first, second", [("textured_plate_temp", 75, 90),
                                                ("filament_max_volumetric_speed", 40, 70)])
def test_limits_cannot_be_raised_step_by_step(clean_user, key, first, second):
    S.write_preset("filament", "Stufe 1", PLA, {key: first})
    with pytest.raises(ValueError):
        S.write_preset("filament", "Stufe 2", "Stufe 1", {key: second})


# ---------- Werkzeuge ----------

def test_tools_are_marked_correctly():
    tools = {t.name: t.annotations for t in asyncio.run(S.mcp.list_tools())}
    manifest = json.loads((Path(S.__file__).parents[1] / "manifest.json").read_text(encoding="utf-8"))
    assert set(tools) == {t["name"] for t in manifest["tools"]}
    for name in ("start_print", "control_printer", "skip_printing_parts"):
        assert tools[name].destructiveHint and not tools[name].readOnlyHint


def test_inspect_and_compare(profiles, cube):
    asyncio.run(S.inspect_model(str(STEP)))
    result = asyncio.run(S.compare_variants(str(cube), [
        S.Variant(name="leicht", settings={"sparse_infill_density": "5%"}),
        S.Variant(name="schwer", settings={"sparse_infill_density": "60%"})]))
    text = json.dumps(result, ensure_ascii=False)
    assert "leicht" in text and "schwer" in text


def test_default_printer_is_the_selected_one(profiles):
    assert S.studio_state()["machine"] == X2D and PLA in S.Presets.load().items["filament"]
