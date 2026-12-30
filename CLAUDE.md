# CLAUDE.md

Personal open source project: **P.A.R.O.L.A. for Windows**, the Windows port of **verbatim**
transcription of audio and calls, **100% local**, Italian and English (also mixed in the same
sentence).

The macOS app lives in a separate repository: <https://github.com/jacopo-grandi/parola>. This
repository is the Windows app. Do not add Windows-specific code to the Mac repository, and do not
put Mac-only shell or capture code here. Shared-core changes are copied by hand; keep them
portable.

The porting plan and the current phase are in `docs/windows/PORTING_PLAN.md`. Read it before
starting any work. There is no local `docs/PLAN.md` in this repository.

## What we build

1. A Windows app that takes audio/video and produces a faithful verbatim transcript (fillers,
   repetitions, truncated words, false starts).
2. A "clean" layer derived from the verbatim one, never the other way around.
3. A local app that records calls (e.g. Google Meet) and transcribes them; call recording is
   port phase 2.
4. The same measurement and review workflow as the macOS app.

## Non-negotiable principles

- **Everything local.** No network calls at runtime, apart from the initial download of the
  models. No cloud APIs, no telemetry.
- **The verbatim is the source of truth.** The clean layer is generated from the verbatim with
  explicit rules. Every clean sentence must trace back to the verbatim words and to the audio
  (timestamps).
- **The clean layer never adds content.** It can only remove or normalise according to
  `docs/conventions.md`. It must be tested.
- **Measure first, then change.** No changes to models or parameters without numbers on the test
  set.
- **Never commit audio or personal data.** `data/raw/`, `data/private/` and every audio file are
  in `.gitignore`. Recordings are used only with the participants' consent.
- **Licences tracked.** Every data source has its licence recorded in the manifest. The licence
  of the model weights depends on the data used to train it.
- **No remote assets at runtime.** Fonts, icons, images and JS/CSS libraries must be included in
  the repo or in the bundle. No CDNs, Google Fonts or remote images in the app, even if a skill
  suggests them.

## Stack

- Windows 11 x64, Python 3.12 managed with `uv`; `ruff` for lint and format; `pytest` for tests.
- Primary ASR: `faster-whisper` (CTranslate2, CPU, int8) with
  `dropbox-dash/faster-whisper-large-v3-turbo`.
- Second opinion: `sherpa-onnx` with `sherpa-onnx-nemo-parakeet-tdt-0.6b-v3-int8`.
- Diarization: `sherpa-onnx` (pyannote segmentation + WeSpeaker embedding) and `scipy`.
- Translation: `ctranslate2` + `sentencepiece` (Opus-MT / ToTTI), not yet validated on Windows.
- Native shell: `pywebview` + Edge WebView2, around FastAPI + the static web UI.
- File decoding: ffmpeg when available, PyAV fallback for ASR input.
- `ffmpeg` is optional for transcription; it is still needed for FLAC compression, FLAC
  playback and loudness measurement.
- Host abstraction: `src/parola/host.py`; backend choice: `src/parola/asr/factory.py`.
- The macOS backends (MLX) and the Swift/POSIX capture tests remain in the tree from upstream;
  they are skipped on Windows and are not part of the Windows app.

## Working rules

- Work **one phase at a time** as per `docs/windows/PORTING_PLAN.md`. Do not move to the next
  phase until the "Done when" criteria are met.
- Tasks marked **[JACOPO]** need a human decision or action: stop and ask, do not make things up.
- **Do not download datasets** without asking first. Do not take a corpus's licence for granted:
  it must be checked by hand.
- Ask before adding heavy dependencies (e.g. torch in the inference environment).
- The skills in `.claude/skills/` are third-party: before running a script provided by a skill,
  show what it does and ask.
- Everything is written **in English**: code, comments, docstrings, README, commit messages, and
  the documents in `docs/` and `results/`. Only the app's interface text is in Italian.
- Every non-obvious design choice must be recorded in `docs/windows/PORTING_PLAN.md` (or a local
  `docs/decisions/` note); what public readers need goes in the plan or `METHODOLOGY.md`.
- Metrics have unit tests with hand-built cases: they must be right before the numbers can be
  trusted.
- Small, descriptive commits; update the status in `docs/windows/PORTING_PLAN.md` at the end of
  each phase.
- Windows dev commands: `uv sync`, `uv run parola desktop`, `uv run pytest`. Use
  `PAROLA_HOME`/`PAROLA_DATA_DIR`/`PAROLA_MODELS_DIR` to keep development data out of
  `%LOCALAPPDATA%\PAROLA`.
