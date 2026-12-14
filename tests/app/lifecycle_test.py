import logging
from collections import UserList
from types import SimpleNamespace
from typing import override

import pytest
from PyQt6.QtCore import QEvent
from PyQt6.QtGui import QCloseEvent
from PyQt6.QtWidgets import QApplication, QMainWindow

from src.app.lifecycle import UnifiedWindowLifecycle
from src.app.shell import UnifiedMainWindow
from src.desktop.activity import QtLogHandler
from src.type_aliases import JsonValue


@pytest.fixture(scope="module")
def qapp() -> QApplication:
    app = QApplication.instance()
    return app if isinstance(app, QApplication) else QApplication([])


def test_lifecycle_is_a_qt_main_window_subclass() -> None:
    assert issubclass(UnifiedWindowLifecycle, QMainWindow)


def test_close_event_preserves_existing_handler_registration(qapp: QApplication, monkeypatch, mocker) -> None:
    class TrackingHandlerList(UserList[JsonValue]):
        was_cleared = False

        @override
        def clear(self) -> None:
            self.was_cleared = True
            super().clear()

    handler_list = TrackingHandlerList()
    monkeypatch.setattr(logging, "_handlerList", handler_list)
    monkeypatch.setattr(UnifiedMainWindow, "__init__", QMainWindow.__init__)
    window = UnifiedMainWindow()
    warning = mocker.Mock()
    monkeypatch.setattr(window, "worker", SimpleNamespace(tts_warning=warning), raising=False)
    monkeypatch.setattr(window, "isMinimized", lambda: True)
    monkeypatch.setattr(window, "activity_tab", mocker.Mock(), raising=False)
    hide = mocker.patch.object(window, "hide")
    window.changeEvent(QEvent(QEvent.Type.WindowStateChange))
    hide.assert_called_once()
    warning.close.assert_not_called()
    window._child_windows = {}
    window.console_handler = QtLogHandler()
    monkeypatch.setattr(UnifiedMainWindow, "save_geometry", lambda _self: None)
    root_logger = logging.getLogger()
    handler = logging.NullHandler()
    root_logger.addHandler(handler)

    try:
        window.closeEvent(QCloseEvent())
        warning.close.assert_called_once()

        assert handler in root_logger.handlers
        assert not handler_list.was_cleared
    finally:
        root_logger.removeHandler(handler)
