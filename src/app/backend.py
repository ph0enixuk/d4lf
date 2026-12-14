import logging
import sys
import time

from PyQt6.QtCore import QObject, pyqtSignal

from src.app.startup import check_for_proper_tts_configuration
from src.app.tts_warning import TtsWarning
from src.autoupdater import notify_if_update
from src.settings import get_settings

if sys.platform == "win32":
    from src.app.handler import ScriptHandler
    from src.automation import WindowSpec, start_detecting_window
    from src.item.filter import Filter
    from src.overlay import Overlay
    from src.perception import game_window_ready, start_connection

LOGGER = logging.getLogger(__name__)


class BackendWorker(QObject):
    finished = pyqtSignal()  # ty: ignore[missing-argument]  # PyQt6 stub bug, see #912
    script_handler = None

    def __init__(self) -> None:
        super().__init__()
        self.tts_warning = TtsWarning()

    def run(self) -> None:
        try:
            self._run()
        finally:
            self.tts_warning.close()
            self.finished.emit()

    def _run(self) -> None:
        if sys.platform != "win32":
            LOGGER.info("GUI-only mode is active on non-Windows. Backend runtime is disabled.")
            return

        start_connection()
        Filter().load_files()
        if getattr(sys, "frozen", False):
            notify_if_update()
        else:
            LOGGER.debug("Skipping autoupdate check as code is being run from source.")

        start_detecting_window(WindowSpec(get_settings().advanced_options.process_name))
        while not game_window_ready():
            time.sleep(0.2)
        time.sleep(0.5)

        self.script_handler = ScriptHandler()
        missing_prefs = check_for_proper_tts_configuration()
        if missing_prefs:
            self.tts_warning.missing_prefs()
        Overlay().run()


def run_backend() -> None:
    BackendWorker().run()
