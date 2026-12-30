"""Host paths and external tools: Windows layout, overrides, and no Mac-only paths."""

from parola import host


def clear_env(monkeypatch):
    for name in (
        "PAROLA_HOME",
        "PAROLA_DATA_DIR",
        "PAROLA_LOG_DIR",
        "PAROLA_CACHE_DIR",
        "PAROLA_MODELS_DIR",
        "PAROLA_FFMPEG",
        "LOCALAPPDATA",
        "XDG_DATA_HOME",
        "XDG_CACHE_HOME",
    ):
        monkeypatch.delenv(name, raising=False)


def test_windows_keeps_everything_under_localappdata(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    monkeypatch.setattr(host, "is_windows", lambda: True)
    monkeypatch.setattr(host, "is_macos", lambda: False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    assert host.platform_name() == "windows"
    assert host.app_home() == tmp_path / "PAROLA"
    assert host.calls_dir() == tmp_path / "PAROLA" / "calls"
    assert host.logs_dir() == tmp_path / "PAROLA" / "logs"
    assert host.cache_dir() == tmp_path / "PAROLA" / "cache"
    assert host.models_dir() == tmp_path / "PAROLA" / "models"
    assert host.diarization_dir() == tmp_path / "PAROLA" / "cache" / "diarization"
    assert host.engine_log() == tmp_path / "PAROLA" / "logs" / "engine.log"


def test_environment_overrides_each_folder(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    monkeypatch.setattr(host, "is_windows", lambda: True)
    monkeypatch.setattr(host, "is_macos", lambda: False)
    for name, folder in (
        ("PAROLA_HOME", "home"),
        ("PAROLA_DATA_DIR", "calls"),
        ("PAROLA_LOG_DIR", "logs"),
        ("PAROLA_CACHE_DIR", "cache"),
        ("PAROLA_MODELS_DIR", "models"),
    ):
        monkeypatch.setenv(name, str(tmp_path / folder))
    assert host.app_home() == tmp_path / "home"
    assert host.calls_dir() == tmp_path / "calls"
    assert host.logs_dir() == tmp_path / "logs"
    assert host.cache_dir() == tmp_path / "cache"
    assert host.models_dir() == tmp_path / "models"


def test_ffmpeg_override_wins(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    fake = tmp_path / "ffmpeg.exe"
    fake.write_text("")
    monkeypatch.setenv("PAROLA_FFMPEG", str(fake))
    assert host.ffmpeg_exe() == str(fake)
    assert host.ffmpeg_available()


def test_plain_ffmpeg_name_is_kept_when_nothing_is_bundled(monkeypatch, tmp_path):
    clear_env(monkeypatch)
    monkeypatch.setattr(host, "repo_root", lambda: tmp_path)
    monkeypatch.setattr(host, "is_windows", lambda: True)
    monkeypatch.setattr(host.sys, "executable", str(tmp_path / "python.exe"))
    assert host.ffmpeg_exe() == "ffmpeg"
