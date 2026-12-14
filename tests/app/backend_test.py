import logging
import sys
from types import SimpleNamespace

import pytest

import src.app.backend as backend_module
from src.app.backend import BackendWorker
from src.perception import listener


def test_backend_worker_finishes_in_gui_only_mode(monkeypatch, caplog) -> None:
    monkeypatch.setattr("src.app.backend.sys.platform", "linux")
    worker = BackendWorker()
    finished = []
    worker.finished.connect(lambda: finished.append(True))

    with caplog.at_level(logging.INFO):
        worker.run()

    assert finished == [True]
    assert "GUI-only mode" in caplog.text


@pytest.mark.skipif(sys.platform != "win32", reason="The game backend runtime is Windows-only.")
def test_backend_starts_tts_listener_before_waiting_for_game_window(monkeypatch) -> None:
    calls = []

    class Filter:
        def load_files(self) -> None:
            calls.append("load_files")

    class Overlay:
        def run(self) -> None:
            calls.append("overlay")

    monkeypatch.setattr(backend_module.sys, "platform", "win32")
    monkeypatch.setattr(backend_module, "Filter", Filter)
    monkeypatch.setattr(backend_module, "start_connection", lambda: calls.append("tts"))
    monkeypatch.setattr(backend_module, "Overlay", Overlay)
    monkeypatch.setattr(backend_module, "start_detecting_window", lambda _spec: calls.append("detect_window"))
    readiness = iter([False, True])
    monkeypatch.setattr(backend_module, "game_window_ready", lambda: next(readiness))
    monkeypatch.setattr(backend_module, "ScriptHandler", lambda: calls.append("script_handler"))
    monkeypatch.setattr(backend_module, "check_for_proper_tts_configuration", lambda: calls.append("diagnostics"))
    monkeypatch.setattr(
        backend_module,
        "get_settings",
        lambda: SimpleNamespace(advanced_options=SimpleNamespace(process_name="Diablo IV.exe")),
    )
    monkeypatch.setattr(backend_module.time, "sleep", lambda _seconds: calls.append("sleep"))

    BackendWorker().run()

    assert calls == ["tts", "load_files", "detect_window", "sleep", "sleep", "script_handler", "diagnostics", "overlay"]


@pytest.mark.skipif(sys.platform != "win32", reason="The game backend runtime is Windows-only.")
@pytest.mark.parametrize("failure", [False, True])
def test_console_backend_retires_pending_timer_on_exit_or_failure(monkeypatch, mocker, failure):
    monkeypatch.setattr(listener, "STATE", listener.ListenerState())
    mocker.patch.object(listener.backend, "create_pipe")
    mocker.patch.object(backend_module, "start_connection", side_effect=listener.create_pipe)
    for name in ("Filter", "start_detecting_window", "ScriptHandler", "notify_if_update"):
        mocker.patch.object(backend_module, name)
    mocker.patch.object(backend_module.time, "sleep")
    mocker.patch.object(backend_module, "game_window_ready", return_value=True)
    mocker.patch.object(backend_module, "check_for_proper_tts_configuration", return_value=True)
    mocker.patch("src.app.tts_warning.game_window_ready", return_value=True)
    options = SimpleNamespace(process_name="Diablo IV.exe", disable_tts_warning=False)
    settings = SimpleNamespace(advanced_options=options)
    mocker.patch.object(backend_module, "get_settings", return_value=settings)
    mocker.patch("src.app.tts_warning.get_settings", return_value=settings)
    timer = mocker.patch("src.app.tts_warning.Timer")
    overlay = mocker.patch.object(backend_module, "Overlay")
    if failure:
        overlay.side_effect = RuntimeError("overlay unavailable")
        with pytest.raises(RuntimeError, match="overlay unavailable"):
            backend_module.run_backend()
    else:
        backend_module.run_backend()
        overlay.return_value.run.assert_called_once()
    timer.return_value.start.assert_called_once()
    timer.return_value.cancel.assert_called_once()
    assert not listener.STATE.observers


@pytest.mark.skipif(sys.platform != "win32", reason="The game backend runtime is Windows-only.")
@pytest.mark.parametrize("scenario", ["restore", "late_pipe", "connect", "absent", "never_ready"])
def test_backend_window_milestone_survives_geometry_update(monkeypatch, mocker, caplog, scenario):
    monkeypatch.setattr(listener, "STATE", listener.ListenerState())
    mocker.patch.object(listener.backend, "create_pipe")
    start = mocker.patch.object(backend_module, "start_connection")
    if scenario != "late_pipe":
        start.side_effect = listener.create_pipe
    for name in ("Filter", "start_detecting_window", "ScriptHandler", "notify_if_update"):
        mocker.patch.object(backend_module, name)
    settings = SimpleNamespace(
        advanced_options=SimpleNamespace(process_name="Diablo IV.exe", disable_tts_warning=False)
    )
    mocker.patch.object(backend_module, "get_settings", return_value=settings)
    mocker.patch("src.app.tts_warning.get_settings", return_value=settings)
    mocker.patch("src.app.tts_warning.get_d4_local_prefs_file", return_value=None)
    ready = mocker.patch.object(backend_module, "game_window_ready", return_value=scenario != "never_ready")
    mocker.patch("src.app.tts_warning.game_window_ready", ready)
    sleep = mocker.patch.object(backend_module.time, "sleep")
    timer = mocker.patch("src.app.tts_warning.Timer")
    worker = BackendWorker()
    missing = mocker.spy(worker.tts_warning, "missing_prefs")

    def diagnose():
        ready.return_value = False
        return True

    def overlay():
        if scenario == "late_pipe":
            timer.assert_not_called()
            listener.create_pipe()
        timer.assert_called_once()
        if scenario == "connect":
            listener.set_connected(True)
            listener.set_connected(False)
        ready.return_value = scenario != "absent"
        expire = timer.call_args.args[1]
        expire()
        expire()

    mocker.patch.object(backend_module, "check_for_proper_tts_configuration", side_effect=diagnose)
    mocker.patch.object(backend_module, "Overlay").return_value.run.side_effect = overlay
    if scenario == "never_ready":
        sleep.side_effect = InterruptedError("stop waiting")
        with pytest.raises(InterruptedError, match="stop waiting"):
            worker.run()
        missing.assert_not_called()
        timer.assert_not_called()
    else:
        worker.run()
        missing.assert_called_once_with()
    expected = 1 if scenario in {"restore", "late_pipe"} else 0
    assert caplog.text.count("Unable to locate Diablo IV's LocalPrefs.txt") == expected
