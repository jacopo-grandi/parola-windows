"""The Windows download plan and archive installer, with no network or real model."""

import hashlib
import io
import tarfile

import pytest

from parola import host, models


@pytest.fixture
def windows(monkeypatch, tmp_path):
    monkeypatch.setattr(host, "is_windows", lambda: True)
    monkeypatch.setattr(host, "is_macos", lambda: False)
    monkeypatch.setenv("PAROLA_MODELS_DIR", str(tmp_path / "models"))
    return tmp_path / "models"


def test_windows_plan_uses_faster_whisper_and_the_sherpa_archive(windows):
    hub, archives = models.speech_models()
    assert [m.repo for m in hub] == ["dropbox-dash/faster-whisper-large-v3-turbo"]
    assert hub[0].files is None  # the complete snapshot, so the offline cache check works
    from parola.asr.faster_whisper_backend import MODEL_FILES

    assert "model.bin" in MODEL_FILES
    assert [a.name for a in archives] == ["sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"]
    assert models.approx_bytes() == models.WINDOWS_APPROX_BYTES
    assert models.approx_bytes() > 2_000_000_000


def make_archive(top="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:bz2") as tar:
        for name in ("encoder.int8.onnx", "tokens.txt"):
            data = f"content of {name}".encode()
            info = tarfile.TarInfo(f"{top}/{name}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


def test_archive_is_checked_extracted_and_reported(windows, monkeypatch):
    payload = make_archive()
    model = models.ArchiveModel(
        name="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
        url="https://example.invalid/model.tar.bz2",
        archive_bytes=len(payload),
        files=("encoder.int8.onnx", "tokens.txt"),
        label="Parakeet v3",
        sha256=hashlib.sha256(payload).hexdigest(),
    )

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(models.urllib.request, "urlopen", lambda request: Response(payload))
    monkeypatch.setattr(models, "models_ready", lambda: False)
    download = models.ModelDownload()
    download._download_archive(model)
    target = windows / model.name
    assert (target / "encoder.int8.onnx").read_text() == "content of encoder.int8.onnx"
    assert download.done == len(payload)
    assert models._archive_ready(model)


def test_a_corrupt_archive_is_not_installed(windows, monkeypatch):
    payload = make_archive()
    model = models.ArchiveModel(
        name="bad",
        url="https://example.invalid/model.tar.bz2",
        archive_bytes=len(payload),
        files=("tokens.txt",),
        label="Bad archive",
        sha256="0" * 64,
    )

    class Response(io.BytesIO):
        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

    monkeypatch.setattr(models.urllib.request, "urlopen", lambda request: Response(payload))
    monkeypatch.setattr(models, "models_ready", lambda: False)
    with pytest.raises(RuntimeError, match="checksum mismatch"):
        models.ModelDownload()._download_archive(model)
    assert not (windows / "bad").exists()


def test_speech_is_ready_only_with_the_archive_files(windows, monkeypatch):
    model = models.PARAKEET_ARCHIVE
    monkeypatch.setattr(models, "_hub_ready", lambda hub: True)
    assert not models._speech_ready()
    target = windows / model.name
    target.mkdir(parents=True)
    for name in model.files:
        (target / name).write_text("x")
    assert models._speech_ready()
