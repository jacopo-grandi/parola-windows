# Windows development setup

The port targets **Windows 11 x64**, Python **3.12** (managed by `uv`) and Edge WebView2
(preinstalled on Windows 11).

## First setup

From a PowerShell in the repository root:

```powershell
git clone https://github.com/jacopo-grandi/parola-windows.git
cd parola-windows

# uv: https://docs.astral.sh/uv/  (one of these)
pip install --user uv
# or: winget install astral-sh.uv

uv python install 3.12
uv sync
```

`uv sync` installs the Windows dependency set: fastapi, faster-whisper, sherpa-onnx,
ctranslate2, pywebview and the shared packages. The MLX packages are marked macOS-only in
`pyproject.toml` and are not installed on Windows.

## Run

```powershell
uv run parola desktop                 # native window; data in %LOCALAPPDATA%\PAROLA\calls
uv run parola desktop --debug         # with WebView developer tools
uv run parola serve --port 8765       # same app in a normal browser
uv run parola transcribe .\call.m4a --lang it
uv run parola doctor
```

Useful overrides for development:

```powershell
$env:PAROLA_HOME = "$PWD\.scratch\home"      # everything (calls, logs, cache, models)
$env:PAROLA_DATA_DIR = "$PWD\.scratch\calls" # calls only
$env:PAROLA_MODELS_DIR = "$PWD\.scratch\models"
$env:PAROLA_FFMPEG = "C:\ffmpeg\bin\ffmpeg.exe"
```

## Tests and lint

```powershell
uv run pytest
uv run ruff check . ; uv run ruff format --check .
```

Some tests describe the Mac-only Swift/POSIX capture helper, MLX decoding, or the MLX model
plan; they are skipped on Windows with explicit reasons. The Windows foundation is covered by
`tests/test_host.py`, `tests/test_faster_whisper_backend.py`,
`tests/test_sherpa_parakeet_backend.py`, `tests/test_windows_models.py` and
`tests/test_desktop.py`.

## ffmpeg

`parola transcribe` can decode with PyAV when ffmpeg is not on PATH. ffmpeg is still needed for
lossless FLAC compression, playback of FLAC files and loudness measurement:

```powershell
winget install Gyan.FFmpeg
```

For packaging, ship an LGPL ffmpeg build (not GPL) and keep its licence with the installer.

## Audio capture

On Windows `uv sync` installs `capture-system-or-process-audio` (cspa) for microphone and
system-output loopback. A manual smoke test of the helper, without the app:

```powershell
uv run python -m parola.capture.windows_capture --out-dir .scratch\calls --name prova --levels --duration 3
```

It writes `prova.mic.wav`, `prova.system.wav` and `prova.capture.json` and prints levels on
stderr. The real-device test is opt-in:

```powershell
$env:PAROLA_TEST_AUDIO = "1"
uv run pytest tests/test_windows_capture.py -q
```

## Models

Models are not committed. The app asks before downloading them on first start. The Windows
download plan (about 2.23 GB once) is:

- Whisper: `dropbox-dash/faster-whisper-large-v3-turbo` (CTranslate2, MIT; about 1.6 GB)
- Parakeet: `sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8` archive (about 488 MB, SHA-256 pinned
  in `src/parola/models.py`)
- Voices: pyannote segmentation + WeSpeaker embedding (about 33 MB, SHA-256 checked)
- ToTTI v1: `jacopo-grandi/totti-en-it` (CTranslate2 int8, CC BY 4.0, about 91 MB), pinned to
  the commit of tag `v1` and installed into
  `%LOCALAPPDATA%\PAROLA\models\opus-mt-en-it-totti-v1-ct2`

For a quick smoke test without the large model, `parola transcribe --model tiny` downloads
the small Whisper model into the Hugging Face cache.

To try the translation without the UI, after the models are downloaded:

```powershell
uv run python -c "from parola.totti.translator import Translator; print(Translator().translate(['The meeting is postponed until next week.']))"
```
