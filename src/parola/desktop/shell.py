"""The P.A.R.O.L.A. window on Windows: Edge WebView2 through pywebview, around the local engine."""

from __future__ import annotations

import sys
from pathlib import Path

from parola import host
from parola.desktop.engine import EngineError, LocalEngine


def run_desktop(data_dir: Path | None = None, debug: bool = False) -> int:
    """Open the main window; return a process exit code when the window closes."""
    folder = Path(data_dir) if data_dir is not None else host.calls_dir()
    try:
        import webview
    except ImportError:
        print(
            "error: the desktop shell needs pywebview: install the Windows dependencies with "
            "`uv sync` (or `pip install pywebview`)",
            file=sys.stderr,
        )
        return 1

    engine = LocalEngine(folder)
    try:
        engine.start()
    except Exception as e:
        print(f"error: {e}", file=sys.stderr)
        return 1
    window = webview.create_window(
        "P.A.R.O.L.A.",
        engine.url,
        width=1200,
        height=800,
        min_size=(820, 520),
        background_color="#000000",
    )

    def mark_native() -> None:
        # The web UI uses this to hide browser-only controls (the pop-out recorder).
        window.evaluate_js("window.parolaNative = true")

    window.events.loaded += mark_native
    try:
        webview.start(debug=debug)
    except Exception as e:
        print(f"error: could not open the app window: {e}", file=sys.stderr)
        return 1
    finally:
        try:
            engine.stop()
        except EngineError as e:
            print(f"warning: {e}", file=sys.stderr)
    return 0
