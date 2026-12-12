import enum
import subprocess
import sys
from collections.abc import Callable
from pathlib import Path
from typing import TYPE_CHECKING, cast

from PyQt6.QtCore import QCoreApplication, QSignalBlocker
from PyQt6.QtWidgets import QCheckBox, QFileDialog, QHBoxLayout, QLineEdit, QMessageBox, QPushButton, QSpinBox, QWidget

from src.desktop.widgets import CheckmarkCheckBox, IgnoreScrollWheelComboBox
from src.settings import GeneralModel, MoveItemsType
from src.settings.widgets import QChestTabWidget, QHotkeyWidget, SaveSetting, SegmentedControl

if TYPE_CHECKING:
    from pydantic import BaseModel

    from src.settings.types import SettingValue

MAX_SEGMENTED_CONTROL_OPTIONS = 3


class FilePathControl(QWidget):
    def __init__(self, value: str, save_value: SaveSettingCallback, *, chromium: bool) -> None:
        super().__init__()
        self._save_value = save_value
        self._chromium = chromium
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        self.path_input = QLineEdit(value)
        self.path_input.setPlaceholderText(
            "Automatically detect Chromium" if chromium else "Automatically detect LocalPrefs.txt"
        )
        self.path_input.editingFinished.connect(lambda: self._save_value(self.path_input.text()))
        layout.addWidget(self.path_input, stretch=1)
        browse_button = QPushButton("Browse")
        browse_button.clicked.connect(self._browse)
        layout.addWidget(browse_button)

    def _browse(self) -> None:
        configured_path = Path(self.path_input.text()) if self.path_input.text() else None
        if configured_path is not None and configured_path.parent.is_dir():
            start_directory = configured_path.parent
        elif self._chromium:
            start_directory = Path.home()
        else:
            documents = (Path.home() / name for name in ("Documents", "OneDrive/Documents", "OneDrive/MyDocuments"))
            start_directory = next((path for path in documents if path.is_dir()), Path.home())
        selected_path, _ = QFileDialog.getOpenFileName(
            self,
            "Select Chromium executable" if self._chromium else "Select Diablo IV LocalPrefs.txt",
            str(start_directory),
            "Chromium (chrome.exe chromium.exe)" if self._chromium else "LocalPrefs.txt (LocalPrefs.txt)",
        )
        if selected_path and self._save_value(selected_path):
            self.path_input.setText(selected_path)

    def reset_values(self, value: str) -> None:
        self.path_input.setText(value)


type SaveSettingCallback = Callable[[str], bool]


def create_control(
    model: BaseModel, section: str, key: str, value: SettingValue, is_hotkey: bool, save: SaveSetting
) -> QWidget:
    def save_value(new_value: SettingValue) -> None:
        save(model, section, key, new_value)

    if key in {"local_prefs_path", "chromium_path"} and isinstance(model, GeneralModel):
        return FilePathControl(
            str(value), lambda new_value: save(model, section, key, new_value), chromium=key == "chromium_path"
        )
    if key == "check_chest_tabs" and isinstance(model, GeneralModel):
        return QChestTabWidget(model, section, key, model.check_chest_tabs, save)
    if key == "max_stash_tabs":
        return SegmentedControl({"6": "6", "7": "7"}, value, save_value)
    if key in {"move_to_inv_item_type", "move_to_stash_item_type"}:
        return SegmentedControl({item.title(): item for item in MoveItemsType}, value, save_value, multi=True)
    if is_hotkey:
        return QHotkeyWidget(model, section, key, str(value), save)
    if isinstance(value, enum.StrEnum):
        options = [str(option) for option in type(value)]
        if len(options) <= MAX_SEGMENTED_CONTROL_OPTIONS:
            return SegmentedControl({option: option for option in options}, value, save_value)
        combo = IgnoreScrollWheelComboBox()
        with QSignalBlocker(combo):
            combo.addItems(options)
            combo.setCurrentText(value)
        combo.currentTextChanged.connect(save_value)
        return combo
    if isinstance(value, bool):
        checkbox = CheckmarkCheckBox()
        checkbox.setObjectName("switch")
        checkbox.setChecked(value)
        checkbox.stateChanged.connect(lambda: save_value(str(checkbox.isChecked())))
        return checkbox
    if isinstance(value, int):
        spin_box = QSpinBox()
        spin_box.setRange(0, 10000)
        spin_box.setValue(value)
        spin_box.valueChanged.connect(save_value)
        return spin_box
    line_edit = QLineEdit(str(value))
    line_edit.editingFinished.connect(lambda: save_value(line_edit.text()))
    return line_edit


def reset_control(control: QWidget, value: SettingValue) -> None:
    if isinstance(control, FilePathControl):
        control.reset_values(str(value))
    elif isinstance(control, QChestTabWidget):
        control.reset_values(cast("list[int]", value))
    elif isinstance(control, QHotkeyWidget | SegmentedControl):
        control.reset_values(value)
    elif isinstance(control, IgnoreScrollWheelComboBox):
        with QSignalBlocker(control):
            control.setCurrentText(str(value))
    elif isinstance(control, QCheckBox):
        control.setChecked(cast("bool", value))
    elif isinstance(control, QSpinBox):
        control.setValue(cast("int", value))
    elif isinstance(control, QLineEdit):
        control.setText(str(value))


def prompt_restart(parent: QWidget) -> None:
    msg = QMessageBox(parent)
    msg.setIcon(QMessageBox.Icon.Question)
    msg.setWindowTitle("Restart required")
    msg.setText("Vision mode changes require restarting d4lf. Restart now?")
    restart_button = msg.addButton("Restart now", QMessageBox.ButtonRole.AcceptRole)
    msg.addButton("Later", QMessageBox.ButtonRole.RejectRole)
    msg.exec()
    if msg.clickedButton() is not restart_button:
        return
    command = [sys.executable, *sys.argv[1:]] if getattr(sys, "frozen", False) else [sys.executable, *sys.argv]
    creationflags = subprocess.CREATE_NEW_PROCESS_GROUP if sys.platform == "win32" else 0
    subprocess.Popen(command, creationflags=creationflags)
    if app := QCoreApplication.instance():
        app.quit()
