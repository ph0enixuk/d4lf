import logging

import pytest

from src.perception import is_connected, listener
from src.perception.listener import Publisher, filter_data, find_item_start, fix_data


def test_listener_identifies_item_start_and_cleans_tts_markers() -> None:
    assert find_item_start(["Noise", "RARE SWORD", "Right mouse button"]) == 1
    assert filter_data("Champions who earn the favor of the season")
    assert fix_data("[MARKED AS JUNK]. [FAVORITED ITEM]. Name") == "Name"


def test_loot_filter_controls_are_not_tts_item_start() -> None:
    assert find_item_start(["SELECT ALL", "Checkbox Disabled", "Item Power Range", "Left mouse button"]) is None


def test_listener_item_publication_logs_raw_tts_payload(caplog) -> None:
    payload = ["RARE SWORD", "Right mouse button"]

    with caplog.at_level(logging.DEBUG, logger="src.perception.listener"):
        Publisher().publish_item(payload)

    assert f"Raw TTS payload: {payload}" in caplog.messages


def test_startup_observers(monkeypatch, mocker, caplog):
    monkeypatch.setattr(listener, "STATE", listener.ListenerState())
    broken = mocker.Mock(side_effect=RuntimeError("observer failed"))
    observer = mocker.Mock()
    assert listener.subscribe_tts(broken) == (False, False)
    listener.subscribe_tts(observer)
    listener.subscribe_tts(observer)
    pipe = mocker.patch.object(listener.backend, "create_pipe")
    assert listener.create_pipe() is pipe.return_value
    observer.assert_called_once_with(True, False)
    assert "observer failed" in caplog.text
    assert not listener.unsubscribe_tts(observer)
    listener.set_connected(True)
    assert is_connected()
    listener.set_connected(False)
    assert not is_connected()
    observer.assert_called_once()
    assert listener.subscribe_tts(observer) == (False, True)
    assert listener.unsubscribe_tts(observer)
    mocker.patch.object(listener.backend, "start_connection")
    listener.start_connection()
    assert listener.subscribe_tts(observer) == (False, False)


def test_pipe_creation_failure_never_signals_ready(monkeypatch, mocker):
    monkeypatch.setattr(listener, "STATE", listener.ListenerState())
    observer = mocker.Mock()
    listener.subscribe_tts(observer)
    mocker.patch.object(listener.backend, "create_pipe", side_effect=OSError("pipe unavailable"))
    with pytest.raises(OSError, match="pipe unavailable"):
        listener.create_pipe()
    observer.assert_not_called()
