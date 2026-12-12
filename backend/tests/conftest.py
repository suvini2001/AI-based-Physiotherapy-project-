"""Shared test setup: fresh rate limits and live rooms for every test."""
import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("LIVE_LOG", "0")


@pytest.fixture(autouse=True)
def _fresh_state(tmp_path, monkeypatch):
    import ratelimit
    import live
    monkeypatch.setenv("REPLAY_DIR", str(tmp_path / "replays"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    ratelimit.reset_all()
    live.hub.reset()
    yield
    live.hub.reset()
