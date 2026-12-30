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
    assert [m.repo for m in hub] == [
        "dropbox-dash/faster-whisper-large-v3-turbo",
        "jacopo-grandi/totti-en-it",
    ]
    assert hub[0].files is None  # the complete snapshot, so the offline cache check works
    totti = hub[1]
    assert totti.target_dir == "opus-mt-en-it-totti-v1-ct2"
    assert totti.revision == "5d98a40ea0f9c63870e658aa8ad6a662df6fdde2"
    assert set(totti.files) == {
        "config.json",
        "model.bin",
        "shared_vocabulary.json",
        "source.spm",
        "target.spm",
    }
    assert models.speech_repos() == ["dropbox-dash/faster-whisper-large-v3-turbo"]
    from parola.asr.faster_whisper_backend import MODEL_FILES

    assert "model.bin" in MODEL_FILES
    assert [a.name for a in archives] == ["sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8"]
    assert models.approx_bytes() == models.WINDOWS_APPROX_BYTES
    assert models.approx_bytes() > 2_000_000_000


def test_totti_target_is_ready_when_its_files_are_on_disk(windows):
    totti = next(m for m in models.WINDOWS_HUB if m.target_dir)
    assert not models._hub_ready((totti,))
    base = windows / totti.target_dir
    base.mkdir(parents=True)
    for name in totti.files:
        (base / name).write_bytes(b"x")
    assert models._hub_ready((totti,))


def test_totti_download_uses_the_pinned_revision_and_local_dir(windows, monkeypatch):
    from types import SimpleNamespace

    import huggingface_hub

    totti = next(m for m in models.WINDOWS_HUB if m.target_dir)
    info = [
        SimpleNamespace(filename=name, file_size=10, will_download=True) for name in totti.files
    ]
    calls = []

    def snapshot_download(repo, dry_run=False, revision=None):
        assert dry_run and repo == totti.repo and revision == totti.revision
        return info

    def hf_hub_download(repo, filename, tqdm_class, revision=None, local_dir=None):
        calls.append((repo, filename, revision, local_dir))

    monkeypatch.setattr(huggingface_hub, "snapshot_download", snapshot_download)
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", hf_hub_download)
    monkeypatch.setattr(models, "speech_models", lambda: ((totti,), ()))
    monkeypatch.setattr(models, "_diarization_ready", lambda: True)
    monkeypatch.setattr(models, "models_ready", lambda: False)
    monkeypatch.delenv("HF_HUB_OFFLINE", raising=False)
    download = models.ModelDownload()
    download._download()
    assert calls == [
        (totti.repo, name, totti.revision, str(windows / totti.target_dir)) for name in totti.files
    ]
    assert download.done == download.total == 5 * 10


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
