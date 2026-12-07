import logging
from pathlib import Path
from types import SimpleNamespace

from src.app.startup import check_for_proper_tts_configuration, get_d4_local_prefs_file, prepare_runtime_directories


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

    check_for_proper_tts_configuration()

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

    check_for_proper_tts_configuration()

    assert str(manual) in caplog.text
    assert "Unable to read Diablo 4 LocalPrefs.txt" in caplog.text
