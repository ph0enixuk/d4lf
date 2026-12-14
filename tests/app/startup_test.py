import logging
from pathlib import Path
from types import SimpleNamespace

from src.app.startup import check_for_proper_tts_configuration, get_d4_local_prefs_file, prepare_runtime_directories
from src.settings import VisionModeType


def test_runtime_directories_are_composed_from_settings(monkeypatch, tmp_path) -> None:
    class Settings:
        user_dir = tmp_path / "user"

    monkeypatch.setattr("src.app.startup.get_settings", Settings)
    monkeypatch.setattr("src.app.startup.LOG_DIR", tmp_path / "logs")

    prepare_runtime_directories()

    assert (tmp_path / "logs" / "screenshots").is_dir()
    assert (tmp_path / "user" / "profiles").is_dir()


def test_local_prefs_returns_most_recent_candidate(monkeypatch, tmp_path) -> None:
    documents = tmp_path / "Documents" / "Diablo IV"
    documents.mkdir(parents=True)
    prefs = documents / "LocalPrefs.txt"
    prefs.write_text("prefs", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        "src.app.startup.get_settings", lambda: SimpleNamespace(general=SimpleNamespace(local_prefs_path=""))
    )

    assert get_d4_local_prefs_file() == prefs


def test_manual_local_prefs_path_takes_precedence(monkeypatch, tmp_path) -> None:
    manual = tmp_path / "manual" / "LocalPrefs.txt"
    manual.parent.mkdir()
    manual.write_text("manual", encoding="utf-8")
    automatic = tmp_path / "Documents" / "Diablo IV"
    automatic.mkdir(parents=True)
    (automatic / "LocalPrefs.txt").write_text("automatic", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        "src.app.startup.get_settings", lambda: SimpleNamespace(general=SimpleNamespace(local_prefs_path=str(manual)))
    )

    assert get_d4_local_prefs_file() == manual


def test_empty_manual_local_prefs_path_uses_automatic_detection(monkeypatch, tmp_path) -> None:
    prefs = tmp_path / "Documents" / "Diablo IV" / "LocalPrefs.txt"
    prefs.parent.mkdir(parents=True)
    prefs.write_text("automatic", encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        "src.app.startup.get_settings", lambda: SimpleNamespace(general=SimpleNamespace(local_prefs_path=""))
    )

    assert get_d4_local_prefs_file() == prefs


def test_manual_local_prefs_read_failure_logs_and_does_not_fall_back(monkeypatch, tmp_path, caplog) -> None:
    manual = tmp_path / "missing" / "LocalPrefs.txt"
    automatic = tmp_path / "Documents" / "Diablo IV" / "LocalPrefs.txt"
    automatic.parent.mkdir(parents=True)
    automatic.write_text('UseScreenReader "1"\nUseThirdPartyReader "1"', encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        "src.app.startup.get_settings",
        lambda: SimpleNamespace(
            general=SimpleNamespace(local_prefs_path=str(manual), vision_mode_type=None),
            advanced_options=SimpleNamespace(disable_tts_warning=False),
        ),
    )
    monkeypatch.setattr("src.app.startup.psutil.process_iter", lambda *_args, **_kwargs: [])
    caplog.set_level(logging.ERROR)

    assert not check_for_proper_tts_configuration()

    assert str(manual) in caplog.text
    assert "Unable to read Diablo 4 LocalPrefs.txt" in caplog.text


def test_manual_local_prefs_invalid_utf8_logs_without_raising(monkeypatch, tmp_path, caplog) -> None:
    manual = tmp_path / "LocalPrefs.txt"
    manual.write_bytes(b"\xff")
    automatic = tmp_path / "Documents" / "Diablo IV" / "LocalPrefs.txt"
    automatic.parent.mkdir(parents=True)
    automatic.write_text('UseScreenReader "1"\nUseThirdPartyReader "1"', encoding="utf-8")
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    monkeypatch.setattr(
        "src.app.startup.get_settings",
        lambda: SimpleNamespace(
            general=SimpleNamespace(local_prefs_path=str(manual), vision_mode_type=None),
            advanced_options=SimpleNamespace(disable_tts_warning=False),
        ),
    )
    monkeypatch.setattr("src.app.startup.psutil.process_iter", lambda *_args, **_kwargs: [])
    caplog.set_level(logging.ERROR)

    assert not check_for_proper_tts_configuration()

    assert str(manual) in caplog.text
    assert "Unable to read Diablo 4 LocalPrefs.txt" in caplog.text


def test_missing_automatic_prefs_only_defers_when_enabled(monkeypatch, tmp_path, caplog):
    monkeypatch.setattr(Path, "home", lambda: tmp_path)
    options = SimpleNamespace(disable_tts_warning=False)
    settings = SimpleNamespace(general=SimpleNamespace(local_prefs_path=""), advanced_options=options)
    monkeypatch.setattr("src.app.startup.get_settings", lambda: settings)
    monkeypatch.setattr("src.app.startup.psutil.process_iter", lambda *_: [])
    assert check_for_proper_tts_configuration()
    assert len(caplog.messages) == 1
    assert "No process named Diablo IV.exe" in caplog.text
    options.disable_tts_warning = True
    assert not check_for_proper_tts_configuration()


def test_dll_and_reader_checks_remain_immediate(monkeypatch, tmp_path, caplog, mocker):
    process = SimpleNamespace(name=lambda: "Diablo IV.exe", exe=lambda: tmp_path / "Diablo IV.exe")
    monkeypatch.setattr("src.app.startup.psutil.process_iter", lambda *_: [process])
    prefs = tmp_path / "LocalPrefs.txt"
    general = SimpleNamespace(local_prefs_path=str(prefs), vision_mode_type=VisionModeType.highlight_matches)
    options = SimpleNamespace(disable_tts_warning=False)
    mocker.patch(
        "src.app.startup.get_settings", return_value=SimpleNamespace(general=general, advanced_options=options)
    )
    prefs.write_text('FontScale "2"', encoding="utf-8")
    assert not check_for_proper_tts_configuration()
    assert "TTS DLL was not found" in caplog.text
    assert "Use Screen Reader is not enabled" in caplog.text
    assert "3rd Party Screen Reader is not enabled" in caplog.text
    assert "font scale set to Large" in caplog.text
    caplog.clear()
    (tmp_path / "saapi64.dll").touch()
    monkeypatch.setenv("WINDIR", str(tmp_path))
    signature = mocker.patch("src.app.startup.subprocess.run")
    signature.return_value.stdout = "NotSigned"
    prefs.write_text('UseScreenReader "1"\nUseThirdPartyReader "1"', encoding="utf-8")
    assert not check_for_proper_tts_configuration()
    assert len(caplog.messages) == 1
    assert "NotSigned" in caplog.text
    caplog.clear()
    signature.return_value.stdout = "Valid"
    assert not check_for_proper_tts_configuration()
    assert not caplog.messages
