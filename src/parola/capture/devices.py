"""The host's audio output and input devices.

On the Mac the capture helper (Core Audio) lists them and switches the system defaults. On
Windows cspa lists WASAPI endpoints; choosing a different default device is still done from
Windows Settings (port phase 4). The app's playback is plain ``<audio>`` in the WebView, which
follows the system default output.
"""

from __future__ import annotations

import json
import subprocess

from parola import host
from parola.capture.recorder import CaptureError, build_helper


def _windows_rows(targets, current: str | None) -> list[dict]:
    return [
        {"uid": target.id, "name": target.name or "Dispositivo audio",
         "kind": "WASAPI", "current": target.device_id == current}
        for target in targets
    ]  # fmt: skip


def outputs() -> list[dict]:
    """Every output device, as ``{uid, name, kind, current}`` rows."""
    if host.is_windows():
        try:
            import capture_system_or_process_audio as cspa

            return _windows_rows(cspa.output_devices(), cspa.default_output_device_id())
        except Exception as e:
            raise CaptureError(f"cannot list audio outputs: {e}") from e
    out = _run("--outputs")
    return json.loads(out)


def set_output(uid: str) -> None:
    """Make ``uid`` the default output (all audio moves there, not just the app's)."""
    if host.is_windows():
        raise CaptureError(
            "Per cambiare l'uscita audio su Windows usa Impostazioni > Sistema > Audio."
        )
    _run("--set-output", uid)


def inputs() -> list[dict]:
    """Every input device, as ``{uid, name, kind, current}`` rows."""
    if host.is_windows():
        try:
            import capture_system_or_process_audio as cspa

            return _windows_rows(cspa.input_devices(), cspa.default_input_device_id())
        except Exception as e:
            raise CaptureError(f"cannot list audio inputs: {e}") from e
    return json.loads(_run("--inputs"))


def set_input(uid: str) -> None:
    """Make ``uid`` the default input: the microphone of the calls and of dictation."""
    if host.is_windows():
        raise CaptureError(
            "Per cambiare il microfono su Windows usa Impostazioni > Sistema > Audio."
        )
    _run("--set-input", uid)


def _run(*args: str) -> str:
    result = subprocess.run([str(build_helper()), *args], capture_output=True, text=True,
                            check=False)  # fmt: skip
    if result.returncode != 0:
        raise CaptureError(result.stderr.strip() or f"parola-capture {args[0]} failed")
    return result.stdout
