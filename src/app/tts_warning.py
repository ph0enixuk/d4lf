from enum import Enum, auto
from threading import Lock, Timer

from src.app.startup import LOGGER, get_d4_local_prefs_file
from src.perception import game_window_ready, subscribe_tts, unsubscribe_tts
from src.settings import get_settings

GRACE_SECONDS = 30


class _Phase(Enum):
    WAITING = auto()
    OBSERVING = auto()
    PENDING = auto()
    CHECKING = auto()
    RETIRED = auto()
    WARNED = auto()


class TtsWarning:
    def __init__(self) -> None:
        self._lock = Lock()
        self._phase = _Phase.WAITING
        self._timer: Timer | None = None

    def missing_prefs(self) -> None:
        # BackendWorker has already observed a ready window. Geometry updates can temporarily
        # clear readiness, so only check the current window again at expiry.
        with self._lock:
            if self._phase != _Phase.WAITING:
                return
            self._phase = _Phase.OBSERVING
            self._update(*subscribe_tts(self._on_change))

    def _on_change(self, ready: bool, connected_once: bool) -> None:
        with self._lock:
            self._update(ready, connected_once)

    def _update(self, ready: bool, connected_once: bool) -> None:
        if self._phase not in {_Phase.OBSERVING, _Phase.PENDING, _Phase.CHECKING}:
            return
        if connected_once or get_settings().advanced_options.disable_tts_warning:
            self._retire()
        elif ready and self._phase == _Phase.OBSERVING:
            self._phase = _Phase.PENDING
            self._timer = Timer(GRACE_SECONDS, self._expire)
            self._timer.daemon = True
            self._timer.start()

    def _retire(self) -> None:
        self._phase = _Phase.RETIRED
        unsubscribe_tts(self._on_change)
        if self._timer:
            self._timer.cancel()
            self._timer = None

    def close(self) -> None:
        with self._lock:
            if self._phase not in {_Phase.RETIRED, _Phase.WARNED}:
                self._retire()

    def _expire(self) -> None:
        with self._lock:
            if self._phase != _Phase.PENDING:
                return
            self._phase = _Phase.CHECKING
            self._timer = None
        try:
            missing = get_d4_local_prefs_file() is None
        except OSError as error:
            self._finish_check(missing=False, error=error)
        else:
            self._finish_check(missing=missing)

    def _finish_check(self, *, missing: bool, error: OSError | None = None) -> None:
        with self._lock:
            if self._phase != _Phase.CHECKING:
                return
            self._phase = _Phase.RETIRED
            eligible = game_window_ready() and not get_settings().advanced_options.disable_tts_warning
            # Unsubscribing samples success under the same lock as set_connected, even if its callback is delayed.
            # The listener releases that lock before callbacks, so only the coordinator nests the two locks.
            connected_once = unsubscribe_tts(self._on_change)
            if connected_once or not eligible:
                return
            if missing:
                self._phase = _Phase.WARNED
        if error is not None:
            LOGGER.error("Unable to complete deferred Diablo IV LocalPrefs.txt discovery: %s", error)
            return
        if not missing:
            return
        LOGGER.warning(
            "Unable to locate Diablo IV's LocalPrefs.txt file. D4LF could not automatically verify your in-game TTS "
            "settings, and no TTS connection has been established yet. Hover over an item or button in Diablo IV to "
            "initiate the connection. If the issue persists, check your in-game TTS settings or manually select "
            "LocalPrefs.txt under Settings > General > System & Paths. You can disable this warning in Advanced settings."
        )
