"""Freigaben, Druckstart, Steuerung, Verbindungstest und Kamera am simulierten Drucker."""
import asyncio
import io
import json
import re
import threading
import time

import av
import pytest

import printing
import server as S
from fake_printer import H2C, P1S, X2D, ams, jpeg, tray

NO_DEVELOPER_MODE = {"fun": "20000000"}
WARNING = {"hms": [{"attr": 0x03000900, "code": 0x00030007}]}


def start(path, printer="", plate=1, trays=None):
    return S.start_job(path, plate, printer, "auto", "auto", False, trays, 5)


@pytest.fixture
def job(sliced):
    return sliced["two_colors"]


def refused(printer, text, action, sent=()):
    with pytest.raises(Exception, match=text):
        action()
    assert printer.commands == list(sent)


# ---------- Freigaben beim Start ----------

def test_start_is_off_by_default(printer, job):
    refused(printer, "switched off", lambda: start(job))
    printer.allow("PRINT_WITHOUT_ASKING")
    refused(printer, "switched off", lambda: start(job))
    assert not printer.files and not printer.asked


def test_start_asks_and_sends_the_same_file(printer, job):
    printer.allow("ALLOW_PRINT")
    assert start(job)["started"] is True
    assert len(printer.asked) == 1 and printer.commands == ["project_file"]
    assert list(printer.files.values()) == [job.read_bytes()]


@pytest.mark.parametrize("german, words", [(True, ("Claude möchte einen Druck starten", "Rückfrage ist eingeschaltet",
                                                   "Jetzt drucken?")),
                                          (False, ("Claude wants to start a print", "asking is switched on", "Print now?"))])
def test_window_uses_the_language_of_windows(printer, job, monkeypatch, german, words):
    monkeypatch.setattr(printing, "german", lambda: german)
    printer.allow("ALLOW_PRINT")
    result = start(job)
    assert all(w in printer.asked[0] for w in words)
    assert not re.search("[äöüß]", json.dumps(result, ensure_ascii=False))  # Claude bekommt immer Englisch


def test_no_means_no(printer, job):
    printer.allow("ALLOW_PRINT")
    printer.answer = False
    assert start(job)["started"] is False
    assert not printer.files and not printer.requests


@pytest.mark.parametrize("own, state, extra, env, switches, questions", [
    (True, "IDLE", {}, {}, (), 0),
    (False, "IDLE", {}, {}, (), 1),
    (True, "FINISH", {}, {}, (), 1),
    (True, "FINISH", {}, {}, ("PRINT_AFTER_FINISH",), 0),
    (True, "IDLE", WARNING, {}, (), 1),
    (True, "IDLE", WARNING, {}, ("PRINT_DESPITE_WARNINGS",), 0),
    (True, "IDLE", {}, {"BAMBU_MAX_AUTO_HOURS": "0,1"}, (), 1),
    (True, "IDLE", {}, {"BAMBU_QUIET_HOURS": "0:00-24:00"}, (), 1),
], ids=["own", "foreign", "finished", "finished-ok", "warning", "warning-ok", "too-long", "quiet"])
def test_when_automatic_start_still_asks(printer, job, own, state, extra, env, switches, questions):
    printer.allow("ALLOW_PRINT", "PRINT_WITHOUT_ASKING", *switches)
    printer.state, printer.extra = state, extra
    for k, v in env.items():
        printer.setenv(k, v)
    if own:
        S.OWN_FILES.add(S.file_hash(job))
    assert start(job)["started"] is True
    assert len(printer.asked) == questions


@pytest.mark.parametrize("key, value, text", [("BAMBU_QUIET_HOURS", "nachts", "Quiet hours"),
                                              ("BAMBU_MAX_AUTO_HOURS", "x", "not a number")])
def test_broken_settings_stop_the_start(printer, job, key, value, text):
    printer.allow("ALLOW_PRINT", "PRINT_WITHOUT_ASKING")
    printer.setenv(key, value)
    refused(printer, text, lambda: start(job))


# ---------- Prüfungen vor dem Start ----------

@pytest.mark.parametrize("change, text", [
    ({"state": "RUNNING"}, "not ready"),
    ({"extra": {"nozzle_diameter": "0.6"}}, "Nozzle does not match"),
    ({"extra": {"ams": ams(("0", "rechts", []))}}, "not loaded"),
    ({"extra": NO_DEVELOPER_MODE}, "Developer Mode"),
    ({"usb": False}, "USB stick"),
    ({"mode": "short_upload"}, "not arrive completely"),
], ids=["busy", "nozzle", "filament", "developer-mode", "usb", "upload"])
def test_start_refuses(printer, job, change, text):
    printer.allow("ALLOW_PRINT")
    for k, v in change.items():
        setattr(printer, k, v)
    refused(printer, text, lambda: start(job))


def test_start_refuses_wrong_model_plate_and_device(printer, job):
    printer.allow("ALLOW_PRINT")
    refused(printer, "plate", lambda: start(job, plate=7))
    printer.setenv("BAMBU_SERIAL", "20P9999")
    refused(printer, "serial number", lambda: start(job))
    printer.become(P1S)
    refused(printer, "this is a Bambu Lab P1S", lambda: start(job))


def test_state_change_while_asking_stops_the_start(printer, job):
    printer.allow("ALLOW_PRINT")
    printer.while_asking = lambda: setattr(printer, "state", "RUNNING")
    refused(printer, "not ready", lambda: start(job))


def test_printer_rejects_command(printer, job):
    printer.allow("ALLOW_PRINT")
    printer.mode = "no_developer_mode"
    refused(printer, "Developer Mode", lambda: start(job), sent=["project_file"])


def test_silent_printer_is_reported_as_unclear(printer, job, monkeypatch):
    printer.allow("ALLOW_PRINT")
    printer.mode, wait = "silent", S.PrinterLink.wait
    monkeypatch.setattr(S.PrinterLink, "wait", lambda self, f, t: wait(self, f, min(t, 2)))
    assert start(job)["started"] == "unclear"


def test_chosen_spool(printer, job):
    printer.allow("ALLOW_PRINT")
    refused(printer, "There is no spool", lambda: start(job, trays={2: "AMS 9 slot 1"}))
    start(job, trays={2: "AMS 0 slot 1"})
    assert printer.requests[0]["ams_mapping"][1] == 1


def test_two_printers(printer, job):
    printer.allow("ALLOW_PRINT")
    printer.setenv("BAMBU_HOST", "127.0.0.1, 127.0.0.1")
    printer.setenv("BAMBU_SERIAL", f"{X2D},{P1S}")
    refused(printer, "same number", lambda: start(job))
    printer.setenv("BAMBU_ACCESS_CODE", "good,good")
    refused(printer, "Set up", lambda: start(job))
    assert start(job, "x2d")["started"] is True


def test_p1s(printer, sliced):
    printer.allow("ALLOW_PRINT")
    printer.become(P1S)
    printer.extra = {"ams": {"ams": [{"id": "1", "tray": [{"id": "0"}, {"id": "1"}, tray(2, "FFFFFFFF")]}]}}
    start(sliced["P1S"])
    sent = printer.requests[0]
    assert sent["url"].startswith("file:///sdcard/") and sent["ams_mapping"][0] == 6
    assert "nozzle_offset_cali" not in sent


def test_p1s_external_spool(printer, sliced):
    printer.allow("ALLOW_PRINT")
    printer.become(P1S)
    printer.extra = {"ams": {}, "vt_tray": tray(254, "FFFFFFFF")}
    start(sliced["P1S"])
    assert printer.requests[0]["use_ams"] is False


def test_nozzle_changer_is_left_to_bambu_studio(printer, sliced):
    printer.allow("ALLOW_PRINT")
    printer.become(H2C)
    refused(printer, "changes nozzles", lambda: start(sliced["H2C"]))


# ---------- Abbrechen ----------

def test_stop_while_asking_needs_no_permission(printer, job):
    printer.allow("ALLOW_PRINT")
    result = []
    printer.while_asking = lambda: result.append(S.control("stop", "", 5))
    refused(printer, "cancelled", lambda: start(job))
    assert result[0]["done"] is True and not printer.files


def test_stop_after_upload(printer, job, monkeypatch):
    printer.allow("ALLOW_PRINT")
    upload = S.printing.upload
    monkeypatch.setattr(S.printing, "upload", lambda *a: (upload(*a), S.control("stop", "", 5)))
    refused(printer, "cancelled", lambda: start(job))


def test_stop_right_after_sending(printer, job, monkeypatch):
    printer.allow("ALLOW_PRINT", "ALLOW_STOP", "CONTROL_WITHOUT_ASKING")
    result, send = [], S.PrinterLink.send
    stopper = threading.Thread(target=lambda: result.append(S.control("stop", "", 5)))

    def send_then_stop(self, group, command):
        out = send(self, group, command)
        if command["command"] == "project_file":
            stopper.start()
        return out
    monkeypatch.setattr(S.PrinterLink, "send", send_then_stop)
    start(job)
    stopper.join()
    assert result[0]["done"] is True and printer.commands == ["project_file", "stop"]


def test_cancelled_tool_call(printer, job):
    printer.allow("ALLOW_PRINT")

    async def run():
        loop, task = asyncio.get_running_loop(), asyncio.create_task(S.start_print(str(job), timeout_seconds=5))
        printer.while_asking = lambda: (loop.call_soon_threadsafe(task.cancel), time.sleep(0.5))
        with pytest.raises(asyncio.CancelledError):
            await task
    asyncio.run(run())
    time.sleep(0.5)
    assert not printer.requests and not printer.files


# ---------- Steuern ----------

@pytest.mark.parametrize("action", ["pause", "resume", "light_on", "speed_sport"])
def test_control_is_off_by_default(printer, action):
    printer.allow("ALLOW_PRINT", "ALLOW_STOP")
    printer.state = "RUNNING"
    refused(printer, "switched off", lambda: S.control(action, "", 5))


@pytest.mark.parametrize("action, state, switches, questions", [
    ("pause", "RUNNING", ("ALLOW_CONTROL",), 0), ("resume", "PAUSE", ("ALLOW_CONTROL",), 1),
    ("light_on", "IDLE", ("ALLOW_CONTROL",), 0), ("speed_sport", "RUNNING", ("ALLOW_CONTROL",), 0),
    ("stop", "RUNNING", ("ALLOW_STOP",), 1), ("stop", "PAUSE", ("ALLOW_STOP", "CONTROL_WITHOUT_ASKING"), 0)])
def test_control(printer, action, state, switches, questions):
    printer.allow(*switches)
    printer.state = state
    assert S.control(action, "", 5)["done"] is True
    assert len(printer.asked) == questions


def test_control_refusals(printer):
    printer.allow("ALLOW_CONTROL")
    refused(printer, "IDLE", lambda: S.control("pause", "", 5))
    printer.state = "RUNNING"
    refused(printer, "switched off", lambda: S.control("stop", "", 5))
    printer.allow("ALLOW_STOP")
    printer.job, printer.while_asking = "a", lambda: setattr(printer, "job", "b")
    refused(printer, "Another print", lambda: S.control("stop", "", 5))
    printer.mode = "no_developer_mode"
    refused(printer, "Developer Mode", lambda: S.control("pause", "", 5), sent=["pause"])


# ---------- Einzelne Teile überspringen ----------

@pytest.fixture
def parts(printer, sliced):
    """Laufender Druck mit vier Teilen, den der Konnektor gestartet hat."""
    printer.allow("ALLOW_PRINT")
    printer.extra = {"ams": ams(("0", "rechts", [tray(0, "00AE42FF")]), ("1", "links", [tray(0, "00AE42FF")]))}
    printer.job = start(sliced["four_parts"])["job"]
    printer.setenv("BAMBU_ALLOW_PRINT", "false")
    printer.state, printer.extra = "RUNNING", {}
    printer.requests.clear()
    printer.asked.clear()
    return [o["id"] for o in S.plate_objects(sliced["four_parts"], 1)]


def test_list_parts(printer, parts):
    printer.extra = {"s_obj": [parts[1]]}
    found = S.running_job(S.read_printer(5), X2D)["objects"]
    assert len(parts) == 4 and [o["id"] for o in found] == parts
    assert found[1]["skipped"] and all("center_mm" in o for o in found)


def test_skip_part(printer, parts):
    printer.allow("ALLOW_CONTROL")
    refused(printer, "switched off", lambda: S.skip_parts([parts[0]], "", 5))
    printer.allow("ALLOW_STOP")
    printer.answer = False
    assert S.skip_parts([parts[0]], "", 5)["done"] is False and not printer.requests
    printer.answer = True
    assert S.skip_parts([parts[0]], "", 5)["done"] is True
    assert printer.requests[0]["obj_list"] == [parts[0]]


def test_skip_refusals(printer, parts):
    printer.allow("ALLOW_STOP", "CONTROL_WITHOUT_ASKING")
    refused(printer, "No part would be left", lambda: S.skip_parts(parts, "", 5))
    for wrong in ([], [9999]):
        refused(printer, "Still being printed", lambda: S.skip_parts(wrong, "", 5))
    printer.extra = {"fun": "1"}
    refused(printer, "firmware", lambda: S.skip_parts([parts[0]], "", 5))
    printer.extra, printer.job = {}, "fremd"
    refused(printer, "not started by this connector", lambda: S.skip_parts([parts[0]], "", 5))


# ---------- Verbindungstest, Status, Kamera ----------

def steps(result):
    return {x["check"]: x["result"] for x in result["steps"]}


def test_connection_ok(printer):
    printer.allow("ALLOW_PRINT")
    printer.become(P1S)
    printer.extra = {"fun": "0"}
    result = S.connection_test("", 5)
    assert set(steps(result).values()) == {"ok"} and result["printing_possible"]
    assert len(printer.deleted) == 1 and not printer.files and not printer.requests


def test_connection_test_writes_nothing_without_permission(printer):
    printer.become(P1S)
    result = S.connection_test("", 5)
    assert steps(result)["File transfer and storage"] == "unclear"
    assert not printer.deleted and not result["printing_possible"]


def test_connection_problems(printer):
    printer.allow("ALLOW_PRINT")
    printer.extra, printer.usb = NO_DEVELOPER_MODE, False
    found = steps(S.connection_test("", 5))
    assert found["Developer Mode"] == found["File transfer and storage"] == "ERROR"
    printer.setenv("BAMBU_ACCESS_CODE", "bad")
    assert steps(S.connection_test("", 5)) == {"Model": "ok", "Connection and access code": "ERROR"}


def test_status_shows_error_text_and_external_spool(printer, profiles):
    printer.extra = {"print_error": 0x0500806E, "vir_slot": [tray(254, "", kind=""), tray(255, "F98C36FF")]}
    status = asyncio.run(S.printer_status())
    assert "(print error 0500-806E)" in status["messages"][0] and "no text" not in status["messages"][0]
    assert [s["name"] for s in status["external_spools"]] == ["external spool right"]
    assert len(status["ams_trays"]) == 3


def test_unknown_error_code_is_still_shown(studio):
    assert S.hms_messages({"print_error": 0x0FFF1234}, "ZZZ") == ["no text (print error 0FFF-1234)"]


def test_jpeg_camera(printer):
    printer.become(P1S)
    assert S.read_camera(5) == jpeg(b"N")
    printer.setenv("BAMBU_ACCESS_CODE", "bad")
    refused(printer, "closed the connection", lambda: S.read_camera(5))


def test_video_camera(printer):
    with av.open(io.BytesIO(S.read_camera(8))) as image:
        pixels = next(image.decode(video=0)).to_ndarray(format="rgb24")
    height, width = pixels.shape[:2]
    left, right = pixels[height // 2, width // 4], pixels[height // 2, width * 3 // 4]
    assert left[0] > 150 > left[2] and right[2] > 150 > right[0]
    printer.setenv("BAMBU_ACCESS_CODE", "bad")
    refused(printer, "access code", lambda: S.read_camera(5))
