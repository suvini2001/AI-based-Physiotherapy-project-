"""Real OS pipes without MediaPipe: the same transport runs on Windows and Unix."""
import sys
import time
from pathlib import Path

import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import ai_adapter
from ai_adapter import AIError, Worker


@pytest.fixture
def worker_script(tmp_path, monkeypatch):
    folder = tmp_path / 'backend'
    folder.mkdir()
    path = folder / 'ai_worker.py'
    monkeypatch.setattr(ai_adapter, 'ROOT', tmp_path)
    return path


def test_large_pipe_roundtrip_and_recovery(worker_script, monkeypatch):
    worker_script.write_text('''import json, sys
for line in sys.stdin:
    request = json.loads(line)
    if request.get('invalid'):
        print(json.dumps({'ok': False}), flush=True)
    else:
        print(json.dumps({'ok': True, 'result': {'size': len(request.get('payload', ''))}}), flush=True)
''', encoding='utf-8')
    monkeypatch.setenv('DATABASE_URL', 'never-forward-this')
    monkeypatch.setenv('PATIENT_JWT_SECRET', 'never-forward-this')
    worker = Worker(sys.executable)
    try:
        assert not {'DATABASE_URL', 'PATIENT_JWT_SECRET'} & worker.env.keys()
        assert worker.call({'op': 'start'}) == {'size': 0}
        assert worker.call({'op': 'frame', 'payload': 'x' * 350000}) == {'size': 350000}
        with pytest.raises(AIError) as error:
            worker.call({'op': 'frame', 'invalid': True})
        assert error.value.status == 422 and not worker.closed
        assert worker.call({'op': 'finish'}) == {'size': 0}
    finally:
        worker.close()
    assert worker.process.poll() is not None
    assert not worker.io_thread.is_alive()
    assert not worker.stderr_thread.is_alive()
    assert not Path(worker.temp.name).exists()


@pytest.mark.parametrize('reads_request', [True, False])
def test_deadline_cleans_blocked_read_and_write(worker_script, reads_request):
    # Reading consumes the input but never responds; not reading fills the OS pipe.
    worker_script.write_text('import sys,time\n' + ('sys.stdin.readline()\n' if reads_request else '') + 'time.sleep(60)\n', encoding='utf-8')
    worker = Worker(sys.executable)
    worker.FRAME_TIMEOUT = .25
    before = time.monotonic()
    with pytest.raises(AIError) as error:
        worker.call({'op': 'frame', 'payload': 'x' * 1000000})
    assert error.value.status == 503
    assert time.monotonic() - before < 5
    assert worker.closed and worker.process.poll() is not None
    assert not worker.io_thread.is_alive() and not worker.stderr_thread.is_alive()


@pytest.mark.parametrize('output', ['not-json', '{"ok": false}', 'oversized'])
def test_bad_startup_reply_fails_closed(worker_script, output):
    worker_script.write_text("import sys\nsys.stdin.readline()\nprint(" + repr('x' * 2048 if output == 'oversized' else output) + ", flush=True)\n", encoding='utf-8')
    worker = Worker(sys.executable)
    worker.MAX_REPLY_BYTES = 1024
    with pytest.raises(AIError) as error:
        worker.call({'op': 'start'})
    assert error.value.status == 503 and worker.closed


def test_startup_diagnostic_is_bounded_and_logged(worker_script, caplog):
    worker_script.write_text("import sys\nsys.stderr.write('x' * 30000 + 'Test startup error\\n')\nsys.stderr.flush()\n", encoding='utf-8')
    worker = Worker(sys.executable)
    with pytest.raises(AIError):
        worker.call({'op': 'start'})
    assert len(worker.stderr_tail) <= 16384
    assert 'Test startup error' in caplog.text
    assert worker.closed


def test_child_killed_before_request_still_cleans_buffered_stdin(worker_script):
    worker_script.write_text('import time; time.sleep(60)\n', encoding='utf-8')
    worker = Worker(sys.executable)
    worker.process.kill()
    worker.process.wait(timeout=5)
    with pytest.raises(AIError) as error:
        worker.call({'op': 'start'})
    assert error.value.status == 503 and worker.closed
    assert worker.process.stdin.closed
    assert not Path(worker.temp.name).exists()
