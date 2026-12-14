import logging
import threading
from types import SimpleNamespace

import pytest

from src.app import tts_warning
from src.perception import listener


@pytest.fixture
def runtime(monkeypatch, mocker):
    state = listener.ListenerState()
    monkeypatch.setattr(listener, "STATE", state)
    mocker.patch.object(listener.backend, "create_pipe")
    options = SimpleNamespace(disable_tts_warning=False)
    mocker.patch.object(tts_warning, "get_settings", return_value=SimpleNamespace(advanced_options=options))
    game = mocker.patch.object(tts_warning, "game_window_ready", return_value=True)
    prefs = mocker.patch.object(tts_warning, "get_d4_local_prefs_file", return_value=None)
    timer = mocker.patch.object(tts_warning, "Timer")
    warning = tts_warning.TtsWarning()
    yield SimpleNamespace(warning=warning, timer=timer, game=game, prefs=prefs, options=options)
    warning.close()


def test_wait_for_pipe_then_warn_once(runtime, caplog):
    runtime.warning.missing_prefs()
    runtime.timer.assert_not_called()
    listener.create_pipe()
    listener.create_pipe()
    runtime.warning.missing_prefs()
    runtime.timer.assert_called_once()
    interval, expire = runtime.timer.call_args.args
    assert interval == 30
    assert runtime.timer.return_value.daemon
    runtime.timer.return_value.start.assert_called_once_with()
    expire()
    expire()
    listener.set_connected(True)
    listener.set_connected(False)
    runtime.warning.missing_prefs()
    runtime.timer.assert_called_once()
    expected = (
        "Unable to locate Diablo IV's LocalPrefs.txt file. D4LF could not automatically verify your in-game TTS "
        "settings, and no TTS connection has been established yet. Hover over an item or button in Diablo IV to "
        "initiate the connection. If the issue persists, check your in-game TTS settings or manually select "
        "LocalPrefs.txt under Settings > General > System & Paths. You can disable this warning in Advanced settings."
    )
    assert caplog.messages == [expected]
    assert not listener.STATE.observers


def test_success_before_diagnostics_survives_disconnect(runtime):
    listener.create_pipe()
    listener.set_connected(True)
    listener.set_connected(False)
    runtime.warning.missing_prefs()
    runtime.timer.assert_not_called()


@pytest.mark.parametrize("event", ["success", "close", "disabled", "game_closed", "file_found"])
def test_stale_expiry_is_harmless(runtime, event, caplog, tmp_path):
    listener.create_pipe()
    runtime.warning.missing_prefs()
    expire = runtime.timer.call_args.args[1]
    match event:
        case "success":
            listener.set_connected(True)
            listener.set_connected(True)
            listener.set_connected(False)
            runtime.timer.return_value.cancel.assert_called_once()
        case "close":
            runtime.warning.close()
            runtime.warning.close()
            runtime.timer.return_value.cancel.assert_called_once()
        case "disabled":
            runtime.options.disable_tts_warning = True
        case "game_closed":
            runtime.game.return_value = False
        case "file_found":
            runtime.prefs.return_value = tmp_path / "LocalPrefs.txt"
    expire()
    runtime.game.return_value = True
    runtime.options.disable_tts_warning = False
    runtime.prefs.return_value = None
    runtime.warning.missing_prefs()
    expire()
    runtime.timer.assert_called_once()
    assert not caplog.messages


def test_disabled_before_pipe(runtime):
    runtime.warning.missing_prefs()
    runtime.options.disable_tts_warning = True
    listener.create_pipe()
    runtime.timer.assert_not_called()


def test_failed_lookup_retires_once(runtime, caplog):
    listener.create_pipe()
    runtime.warning.missing_prefs()
    runtime.prefs.side_effect = OSError("stat failed")
    expire = runtime.timer.call_args.args[1]
    expire()
    expire()
    runtime.prefs.assert_called_once()
    assert caplog.messages == ["Unable to complete deferred Diablo IV LocalPrefs.txt discovery: stat failed"]
    assert caplog.records[0].levelno == logging.ERROR
    assert runtime.warning._phase == tts_warning._Phase.RETIRED
    assert runtime.warning._timer is None
    assert not listener.STATE.observers


@pytest.mark.parametrize("event", ["connect", "shutdown"])
@pytest.mark.parametrize("failure", [False, True])
def test_cancellation_during_file_lookup(runtime, caplog, event, failure):
    listener.create_pipe()
    runtime.warning.missing_prefs()
    entered = threading.Event()
    resume = threading.Event()

    def discover():
        entered.set()
        assert resume.wait(5)
        if failure:
            message = "stat failed"
            raise OSError(message)

    runtime.prefs.side_effect = discover
    thread = threading.Thread(target=runtime.timer.call_args.args[1])
    thread.start()
    try:
        assert entered.wait(5)
        if event == "connect":
            listener.set_connected(True)
            listener.set_connected(False)
        else:
            runtime.warning.close()
    finally:
        resume.set()
        thread.join(5)
    assert not thread.is_alive()
    assert runtime.warning._timer is None
    assert runtime.warning._phase == tts_warning._Phase.RETIRED
    assert not listener.STATE.observers
    assert not caplog.messages


@pytest.mark.parametrize("failure", [False, True])
def test_success_recorded_while_notification_is_blocked(runtime, monkeypatch, caplog, failure):
    listener.create_pipe()
    if failure:
        runtime.prefs.side_effect = OSError("stat failed")
    entered = threading.Event()
    resume = threading.Event()
    notify = runtime.warning._on_change

    def delayed(ready, success):
        entered.set()
        assert resume.wait(5)
        notify(ready, success)

    monkeypatch.setattr(runtime.warning, "_on_change", delayed)
    runtime.warning.missing_prefs()
    thread = threading.Thread(target=listener.set_connected, args=(True,))
    thread.start()
    try:
        assert entered.wait(5)
        runtime.timer.call_args.args[1]()
    finally:
        resume.set()
        thread.join(5)
    assert not listener.STATE.observers
    assert not caplog.messages


def test_timeout_claim_before_connection(runtime, monkeypatch):
    entered = threading.Event()
    resume = threading.Event()
    messages = []

    def log(message):
        entered.set()
        assert resume.wait(5)
        messages.append(message)

    monkeypatch.setattr(tts_warning.LOGGER, "warning", log)
    listener.create_pipe()
    runtime.warning.missing_prefs()
    expire = runtime.timer.call_args.args[1]
    thread = threading.Thread(target=expire)
    thread.start()
    try:
        assert entered.wait(5)
        listener.set_connected(True)
    finally:
        resume.set()
        thread.join(5)
    expire()
    assert len(messages) == 1
