"""The Windows shell's local engine: starts on a free port, serves the UI, stops cleanly."""

import urllib.request

from parola.desktop.engine import LocalEngine, free_port


def test_free_port_is_usable():
    port = free_port()
    assert 1 <= port <= 65535


def test_local_engine_serves_the_app_and_stops(tmp_path):
    engine = LocalEngine(tmp_path / "calls", log_level="warning")
    engine.start(timeout=30)
    try:
        with urllib.request.urlopen(f"{engine.url}api/record/status", timeout=5) as r:
            assert r.status == 200
        with urllib.request.urlopen(engine.url, timeout=5) as r:
            html = r.read().decode("utf-8")
        assert "P.A.R.O.L.A." in html
        assert "window.parolaPlatform" in html
        assert (tmp_path / "calls").is_dir()
    finally:
        engine.stop()
    assert not engine.running
