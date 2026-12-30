"""The models: what is on disk, and the first download the person agrees to.

The Mac and Windows builds run different runtimes on the same weights, so the download plan
is chosen by host: MLX snapshots from Hugging Face on the Mac; a CTranslate2 Whisper snapshot
and the sherpa-onnx Parakeet archive on Windows. The Windows plan also installs ToTTI v1
(``jacopo-grandi/totti-en-it``, CC BY 4.0) for EN->IT translation. Once every file is on
disk, huggingface_hub is switched to offline mode: CLAUDE.md allows the network only for
that first download.
"""

from __future__ import annotations

import hashlib
import os
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from dataclasses import dataclass
from pathlib import Path

from parola import host


@dataclass(frozen=True)
class HubModel:
    """A model downloaded file by file from a Hugging Face repository."""

    repo: str
    files: tuple[str, ...] | None  # None: the whole snapshot
    label: str
    approx_bytes: int
    # A model installed in its own folder under models_dir (e.g. ToTTI, loaded by CTranslate2
    # from that directory) instead of staying in the Hugging Face cache.
    target_dir: str | None = None
    # Pinned Hugging Face revision (tag or commit) when the repository is not the Mac's.
    revision: str | None = None


@dataclass(frozen=True)
class ArchiveModel:
    """A model distributed as one archive, extracted under ``<models>/<name>``."""

    name: str
    url: str
    archive_bytes: int
    files: tuple[str, ...]
    label: str
    sha256: str | None = None


# ---------------------------------------------------------------- the Mac (MLX)
MAC_HUB = (
    HubModel("mlx-community/whisper-large-v3-turbo", None, "Whisper large-v3-turbo", 1_613_980_000),
    HubModel(
        "mlx-community/parakeet-tdt-0.6b-v3",
        ("config.json", "model.safetensors"),
        "Parakeet v3",
        2_508_533_000,
    ),
)
# Kept for readers of the old module: the files each MLX library reads.
SPEECH_FILES = {m.repo: (list(m.files) if m.files is not None else None) for m in MAC_HUB}
APPROX_BYTES = sum(m.approx_bytes for m in MAC_HUB) + 33_489_000

# ---------------------------------------------------------------- Windows
# faster-whisper's CTranslate2 conversion of openai/whisper-large-v3-turbo (MIT). The
# repository is third-party: its WER must be checked against the MLX baseline before release.
WINDOWS_HUB = (
    HubModel(
        "dropbox-dash/faster-whisper-large-v3-turbo",
        # The whole snapshot, as on the Mac: huggingface_hub's local-only check requires the
        # snapshot to be complete, and the extra README/.gitattributes are a few kilobytes.
        None,
        "Whisper large-v3-turbo",
        1_617_884_929,
    ),
    HubModel(
        "jacopo-grandi/totti-en-it",
        (
            "config.json",
            "model.bin",
            "shared_vocabulary.json",
            "source.spm",
            "target.spm",
        ),
        "ToTTI v1 (EN→IT)",
        90_951_232,
        target_dir="opus-mt-en-it-totti-v1-ct2",
        # Tag v1; pin the commit it points to so a moved tag cannot change the weights.
        revision="5d98a40ea0f9c63870e658aa8ad6a662df6fdde2",
    ),
)
PARAKEET_ARCHIVE = ArchiveModel(
    name="sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8",
    url=(
        "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
        "sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8.tar.bz2"
    ),
    archive_bytes=488_140_948,
    files=(
        "encoder.int8.onnx",
        "encoder.int8.weights",
        "decoder.int8.onnx",
        "joiner.int8.onnx",
        "tokens.txt",
    ),
    label="Parakeet v3",
    sha256="45894326B0394A80B928BE7F80DAD937E94275ACD0EBBD8DE356C95F4D539F9D".lower(),
)
WINDOWS_ARCHIVES = (PARAKEET_ARCHIVE,)
WINDOWS_APPROX_BYTES = (
    sum(m.approx_bytes for m in WINDOWS_HUB) + PARAKEET_ARCHIVE.archive_bytes + 33_489_000
)

# Measured on 2026-10-16, to say how much will be downloaded before asking (no network yet):
# Whisper 1.61 GB, Parakeet 2.51 GB, the two voice models 33.5 MB.
DIARIZATION_BYTES = 33_489_000


def speech_models() -> tuple[tuple[HubModel, ...], tuple[ArchiveModel, ...]]:
    """The hub and archive models a transcription needs on this host."""
    if host.is_windows():
        return WINDOWS_HUB, WINDOWS_ARCHIVES
    return MAC_HUB, ()


def approx_bytes() -> int:
    """A size to show before the exact file list is known."""
    return WINDOWS_APPROX_BYTES if host.is_windows() else APPROX_BYTES


def speech_repos() -> list[str]:
    """Hugging Face repositories whose cache decides whether speech models are ready."""
    hub, _ = speech_models()
    return [m.repo for m in hub if m.target_dir is None]


def is_cached(repo: str) -> bool:
    from huggingface_hub import snapshot_download

    try:
        snapshot_download(repo, local_files_only=True)
    except Exception:
        return False
    return True


def offline_if_cached(repos: list[str]) -> bool:
    """Set HF_HUB_OFFLINE=1 if all ``repos`` are cached; otherwise allow the first download.

    Returns True when offline. An explicit HF_HUB_OFFLINE set by the user is respected."""
    if "HF_HUB_OFFLINE" in os.environ:
        return os.environ["HF_HUB_OFFLINE"] not in ("", "0", "false")
    missing = [r for r in repos if not is_cached(r)]
    if missing:
        print(f"downloading models (first use only): {', '.join(missing)}", file=sys.stderr)
        return False
    os.environ["HF_HUB_OFFLINE"] = "1"
    # huggingface_hub reads the variable at import: update the already imported constant too.
    try:
        from huggingface_hub import constants

        constants.HF_HUB_OFFLINE = True
    except ImportError:
        pass
    return True


# ---------------------------------------------------------------- readiness


def _hub_ready(hub: tuple[HubModel, ...]) -> bool:
    for model in hub:
        if model.target_dir is not None:
            base = host.models_dir() / model.target_dir
            if not all((base / filename).is_file() for filename in model.files or ()):
                return False
            continue
        try:
            from huggingface_hub import try_to_load_from_cache
        except ImportError:
            return False
        for filename in model.files or ("config.json",):
            if not isinstance(try_to_load_from_cache(model.repo, filename), str):
                return False
        if model.files is None and not is_cached(model.repo):
            return False
    return True


def archive_dir(model: ArchiveModel) -> Path:
    return host.models_dir() / model.name


def _archive_ready(model: ArchiveModel) -> bool:
    base = archive_dir(model)
    return all((base / filename).is_file() for filename in model.files)


def _speech_ready() -> bool:
    hub, archives = speech_models()
    return _hub_ready(hub) and all(_archive_ready(m) for m in archives)


def _diarization_ready() -> bool:
    from parola import diarize

    return not diarize.installed() or diarize.available()


def models_ready() -> bool:
    """Every model a call needs is on disk: nothing will be downloaded."""
    return _speech_ready() and _diarization_ready()


class ModelDownload:
    """The first download, run when the person agrees to it, with its progress for the UI.

    States: ``missing`` (nothing asked yet), ``downloading``, ``error`` (it can be retried; what
    was already downloaded stays), ``ready``."""

    def __init__(self) -> None:
        import threading

        self._lock = threading.Lock()
        self.state = "ready" if models_ready() else "missing"
        self.done = 0
        self.total = approx_bytes()
        self._finished = 0
        self.message = ""

    def status(self) -> dict:
        with self._lock:
            if self.state == "missing" and models_ready():
                self.state = "ready"  # downloaded meanwhile, e.g. by `parola transcribe`
            return self._status()

    def _status(self) -> dict:
        return {"state": self.state, "done": self.done, "total": self.total,
                "message": self.message}  # fmt: skip

    def start(self) -> dict:
        import threading

        with self._lock:
            if self.state in ("downloading", "ready"):
                return self._status()
            self.state, self.done, self.message = "downloading", 0, ""
            self._finished = 0  # bytes of the files already downloaded
        threading.Thread(target=self._run, daemon=True).start()
        return self.status()

    def _partial(self, n: int) -> None:
        """``n`` bytes of the file being downloaded now."""
        with self._lock:
            self.done = self._finished + n

    def _file_done(self, size: int) -> None:
        with self._lock:
            self._finished += size
            self.done = self._finished

    def _run(self) -> None:
        try:
            self._download()
            with self._lock:
                self.state, self.done = "ready", self.total
        except Exception as e:  # shown in the UI, with a retry button
            with self._lock:
                self.state, self.message = "error", str(e) or e.__class__.__name__

    def _download(self) -> None:
        from huggingface_hub import hf_hub_download, snapshot_download

        from parola import diarize

        if os.environ.get("HF_HUB_OFFLINE") not in (None, "", "0", "false"):
            raise RuntimeError("HF_HUB_OFFLINE is set: the models cannot be downloaded")
        hub, archives = speech_models()
        plan = []  # (model, filename, size) still to download
        for model in hub:
            kwargs: dict = {"dry_run": True}
            if model.revision is not None:
                kwargs["revision"] = model.revision
            for info in snapshot_download(model.repo, **kwargs):
                if model.files is not None and info.filename not in model.files:
                    continue
                if model.target_dir is not None:
                    # The HF cache's dry run does not know about our target folder: ask the
                    # target itself which files are still missing.
                    base = host.models_dir() / model.target_dir
                    if (base / info.filename).is_file():
                        continue
                elif not info.will_download:
                    continue
                plan.append((model, info.filename, info.file_size or 0))
        archives_missing = [a for a in archives if not _archive_ready(a)]
        voices = DIARIZATION_BYTES if not _diarization_ready() else 0
        with self._lock:
            self.total = (
                sum(size for *_, size in plan)
                + sum(a.archive_bytes for a in archives_missing)
                + voices
            )
        for model, filename, size in plan:
            kwargs = {"tqdm_class": _progress_class(self._partial, size)}
            if model.revision is not None:
                kwargs["revision"] = model.revision
            if model.target_dir is not None:
                kwargs["local_dir"] = str(host.models_dir() / model.target_dir)
            hf_hub_download(model.repo, filename, **kwargs)
            self._file_done(size)
        for archive in archives_missing:
            self._download_archive(archive)
        if voices:
            received = 0

            def on_bytes(n: int) -> None:
                nonlocal received
                received += n
                self._partial(min(received, voices))

            diarize.ensure_models(on_bytes)

    def _download_archive(self, model: ArchiveModel) -> None:
        """Fetch one archive, check it, extract it to ``<models>/<name>`` with progress."""
        target = archive_dir(model)
        root = target.parent
        root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix=f".{model.name}-", dir=root) as tmp:
            tmp_path = Path(tmp)
            archive_path = tmp_path / "model.tar.bz2"
            received = 0
            request = urllib.request.Request(model.url, headers={"User-Agent": "parola"})
            with urllib.request.urlopen(request) as response, archive_path.open("wb") as out:
                while chunk := response.read(1 << 20):
                    out.write(chunk)
                    received += len(chunk)
                    self._partial(min(received, model.archive_bytes))
            if model.sha256:
                digest = hashlib.sha256()
                with archive_path.open("rb") as f:
                    for block in iter(lambda: f.read(1 << 20), b""):
                        digest.update(block)
                if digest.hexdigest() != model.sha256:
                    raise RuntimeError(f"{model.label}: checksum mismatch, not installed")
            extracted = tmp_path / "extracted"
            extracted.mkdir()
            with tarfile.open(archive_path, "r:bz2") as tar:
                tar.extractall(extracted, filter="data")
            source = _archive_source(extracted, model)
            if target.exists():
                shutil.rmtree(target)
            shutil.move(str(source), str(target))
        if not _archive_ready(model):
            raise RuntimeError(f"{model.label}: archive did not contain the expected files")
        self._file_done(model.archive_bytes)


def _archive_source(extracted: Path, model: ArchiveModel) -> Path:
    """The directory inside the archive that holds the model files."""
    candidates = [extracted / model.name, extracted]
    candidates += [p for p in extracted.iterdir() if p.is_dir()]
    for candidate in candidates:
        if all((candidate / name).is_file() for name in model.files):
            return candidate
    raise RuntimeError(f"{model.label}: archive does not contain the expected files")


def _progress_class(report, size: int):
    """A stand-in for tqdm that reports how much of a ``size``-byte file has arrived.

    huggingface_hub's Xet downloads give two counts: bytes received from the network
    (``update_transfer``, steady) and bytes written to the file (``update``, which can stall for
    a minute and then jump while chunks are reassembled). The larger of the two, capped at the
    file's size, moves steadily and never counts a byte twice."""

    class Progress:
        def __init__(self, *args, total=None, initial=0, **kwargs):
            self.total, self.n, self.received = total, initial, 0
            self._report()

        def _report(self):
            report(min(size, max(self.n, self.received)))

        def update(self, n=1):
            self.n += n or 0
            self._report()

        def update_transfer(self, n=1):
            self.received += n or 0
            self._report()

        def __enter__(self):
            return self

        def __exit__(self, *exc):
            return False

        def __getattr__(self, name):  # set_postfix_str, refresh, close...: nothing to draw
            return lambda *args, **kwargs: None

    return Progress
