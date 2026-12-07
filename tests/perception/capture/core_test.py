from threading import Event, Thread

import numpy as np
import pytest

from src.automation.character import CharInventory
from src.automation.stash import Stash
from src.automation.vendor import Vendor
from src.perception import game_window_ready
from src.perception.capture.core import Cam
from src.perception.capture.worker import CaptureWorker
from src.settings import get_ui_coordinates


@pytest.fixture
def camera(monkeypatch):
    cam = Cam()
    worker = CaptureWorker()
    monkeypatch.setattr(Cam, "_capture_worker", worker)
    cam.window_offset_set = False
    cam.window_roi = {"top": 0, "left": 0, "width": 0, "height": 0}
    cam.monitor_x_range = None
    cam.monitor_y_range = None
    cam.res_key = ""
    cam.res_p = ""
    cam.last_grab = None
    cam.cached_img = None
    yield cam
    worker.close()
    cam.reset_window_position()


def test_grab_discards_frame_captured_before_window_restart(camera, mocker) -> None:
    old_frame = np.zeros((1, 1, 4), dtype=np.uint8)
    new_frame = np.full((1, 1, 4), 255, dtype=np.uint8)
    camera.update_window_pos(10, 20, 1000, 800)

    def grab(roi):
        if roi["left"] == 10:
            camera.reset_window_position()
            camera.update_window_pos(100, 200, 1000, 800)
            return old_frame
        return new_frame

    screen_capture = mocker.Mock()
    screen_capture.grab.side_effect = grab
    mss_factory = mocker.patch("src.perception.capture.worker.MSS")
    mss_factory.return_value.__enter__.return_value = screen_capture

    image = camera.grab()

    np.testing.assert_array_equal(image, new_frame[:, :, :3])


@pytest.mark.parametrize(
    ("resolution", "expected_rois"),
    [
        (
            "2560x1440",
            ((1690, 962, 809, 324), (61, 358, 816, 648), (777, 110, 83, 974)),
        ),
        (
            "1920x1080",
            ((1268, 722, 607, 243), (46, 269, 612, 486), (583, 82, 62, 731)),
        ),
    ],
)
def test_window_readiness_waits_for_coordinate_scaling_before_inventory_construction(
    camera, monkeypatch, resolution, expected_rois
) -> None:
    coordinates = get_ui_coordinates()
    previous_resolution = "x".join(str(value) for value in coordinates.resolution)
    coordinates.set_resolution("3840x2160")
    original_set_resolution = coordinates.set_resolution
    scaling_started = Event()
    continue_scaling = Event()

    def delayed_set_resolution(res: str) -> None:
        scaling_started.set()
        if not continue_scaling.wait(timeout=5):
            msg = "Coordinate scaling was not released by the test"
            raise RuntimeError(msg)
        original_set_resolution(res)

    monkeypatch.setattr(coordinates, "set_resolution", delayed_set_resolution)

    def update_window() -> None:
        width, height = (int(value) for value in resolution.split("x"))
        camera.update_window_pos(0, 0, width, height)

    update_thread = Thread(target=update_window)
    update_thread.start()
    try:
        assert scaling_started.wait(timeout=2)
        assert not game_window_ready()
        continue_scaling.set()
        update_thread.join(timeout=5)
        assert not update_thread.is_alive()
        assert game_window_ready()

        inventories = (CharInventory(), Stash(), Vendor())
        assert tuple(tuple(int(value) for value in inventory.slots_roi) for inventory in inventories) == expected_rois
    finally:
        continue_scaling.set()
        update_thread.join(timeout=5)
        camera.reset_window_position()
        original_set_resolution(previous_resolution)


def test_failed_coordinate_update_keeps_window_unready(camera, monkeypatch) -> None:
    coordinates = get_ui_coordinates()
    previous_resolution = "x".join(str(value) for value in coordinates.resolution)
    coordinates.set_resolution("3840x2160")
    camera.update_window_pos(0, 0, 3840, 2160)
    original_set_resolution = coordinates.set_resolution

    def fail_set_resolution(_res: str) -> None:
        msg = "coordinate update failed"
        raise RuntimeError(msg)

    monkeypatch.setattr(coordinates, "set_resolution", fail_set_resolution)

    try:
        with pytest.raises(RuntimeError, match="coordinate update failed"):
            camera.update_window_pos(0, 0, 2560, 1440)

        assert not game_window_ready()
    finally:
        camera.reset_window_position()
        original_set_resolution(previous_resolution)


def test_reset_during_coordinate_update_cannot_mark_stale_window_ready(camera, monkeypatch) -> None:
    coordinates = get_ui_coordinates()
    previous_resolution = "x".join(str(value) for value in coordinates.resolution)
    coordinates.set_resolution("3840x2160")
    original_set_resolution = coordinates.set_resolution
    scaling_started = Event()
    continue_scaling = Event()

    def delayed_set_resolution(res: str) -> None:
        scaling_started.set()
        if not continue_scaling.wait(timeout=5):
            msg = "Coordinate scaling was not released by the test"
            raise RuntimeError(msg)
        original_set_resolution(res)

    monkeypatch.setattr(coordinates, "set_resolution", delayed_set_resolution)

    def update_window() -> None:
        camera.update_window_pos(0, 0, 2560, 1440)

    update_thread = Thread(target=update_window)
    update_thread.start()
    try:
        assert scaling_started.wait(timeout=2)
        assert not game_window_ready()

        camera.reset_window_position()
        continue_scaling.set()
        update_thread.join(timeout=5)

        assert not update_thread.is_alive()
        assert not game_window_ready()

        monkeypatch.setattr(coordinates, "set_resolution", original_set_resolution)
        camera.update_window_pos(0, 0, 2560, 1440)

        assert game_window_ready()
        assert coordinates.resolution == (2560, 1440)
    finally:
        continue_scaling.set()
        update_thread.join(timeout=5)
        camera.reset_window_position()
        original_set_resolution(previous_resolution)
