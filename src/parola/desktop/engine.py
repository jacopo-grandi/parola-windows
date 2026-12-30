"""The FastAPI engine running in a background thread for the desktop shell.

The Mac app starts ``parola serve`` as a child process (Engine.swift). For the Windows shell
the engine runs in the same process: one executable to ship, one process to stop, and the
window can call the HTTP API on localhost without a port race with another copy of the app.
The server binds to 127.0.0.1 only, as ``parola serve`` does.
"""

from __future__ import annotations

import socket
import threading
import time
import urllib.error
import urllib.request
from pathlib import Path

from parola import host


class EngineError(RuntimeError):
    """The local engine could not start, answer, or stop."""


def free_port() -> int:
    """An unused port on the loopback interface."""
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class LocalEngine:
    """The local web engine in a daemon thread, with a readiness check."""

    def __init__(
        self,
        folder: Path | None = None,
        *,
        host_name: str = "127.0.0.1",
        port: int = 0,
        log_level: str = "info",
    ) -> None:
        self.folder = Path(folder) if folder is not None else host.calls_dir()
        self.host = host_name
        self.port = port or free_port()
        self.log_level = log_level
        self._server = None
        self._thread: threading.Thread | None = None
        self._error: BaseException | None = None

    @property
    def url(self) -> str:
        return f"http://{self.host}:{self.port}/"

    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, timeout: float = 60.0) -> LocalEngine:
        """Start the server and wait until it answers on localhost."""
        if self.running:
            return self
        import uvicorn

        from parola.app.server import create_app

        self.folder.mkdir(parents=True, exist_ok=True)
        self._error = None
        app = create_app(self.folder)
        config = uvicorn.Config(
            app,
            host=self.host,
            port=self.port,
            log_level=self.log_level,
            access_log=False,
            lifespan="on",
        )
        server = uvicorn.Server(config)
        # Signal handlers can only be installed on the main thread; the shell owns that one.
        server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
        self._server = server

        def run() -> None:
            try:
                server.run()
            except BaseException as e:  # keep the reason for the window / the log
                self._error = e

        self._thread = threading.Thread(target=run, name="parola-engine", daemon=True)
        self._thread.start()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if self._error is not None:
                raise EngineError(f"engine failed: {self._error}") from self._error
            if not self._thread.is_alive():
                raise EngineError("engine stopped before it was ready")
            if self._answers():
                return self
            time.sleep(0.1)
        self.stop()
        raise EngineError(f"engine did not answer on {self.url} within {timeout:.0f} s")

    def _answers(self) -> bool:
        try:
            with urllib.request.urlopen(f"{self.url}api/record/status", timeout=0.5) as response:
                return response.status == 200
        except (OSError, urllib.error.URLError):
            return False

    def stop(self, timeout: float = 10.0) -> None:
        """Ask the server to shut down and wait for its lifespan cleanup."""
        server, thread = self._server, self._thread
        self._server, self._thread = None, None
        if server is not None:
            server.should_exit = True
        if thread is not None:
            thread.join(timeout)
            if thread.is_alive():
                raise EngineError("engine did not stop in time")
