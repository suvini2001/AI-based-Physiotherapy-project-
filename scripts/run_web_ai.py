"""Run the web API with the separate AI interpreter; never rewrites .env.local."""
import argparse
import base64
import json
import sys
import os
from pathlib import Path
import subprocess
from web_runtime import venv_python, stop_process

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--check', action='store_true', help='Run real model/blank-frame diagnostic, no camera or DB')
    parser.add_argument('--port', type=int, default=8000)
    args = parser.parse_args()
    python = venv_python(ROOT / '.venv-ai')
    if not python.is_file():
        raise SystemExit('Run scripts/setup_web_ai.py first.')
    if args.check:
        # Exercise the same pipe transport as real HTTP sessions, not just imports.
        sys.path.insert(0, str(ROOT / 'backend'))
        from ai_adapter import Worker
        jpeg = base64.b64encode((ROOT / 'backend/tests/fixtures/blank.jpg').read_bytes()).decode('ascii')
        checked = []
        for exercise in ('elbow_flexion', 'shoulder_abduction'):
            worker = Worker(str(python))
            try:
                worker.call(dict(op='start', exercise=exercise, side='right', target_reps=1))
                frame = worker.call(dict(op='frame', jpeg=jpeg, timestamp=0))
                summary = worker.call(dict(op='finish'))
                if frame['tracking'] or frame['rep_count'] or summary['reps']:
                    raise SystemExit('Blank-frame diagnostic returned unexpected measurements.')
                checked.append(exercise)
            finally:
                worker.close()
        print(json.dumps(dict(available=True, mode='research_pipeline', transport='passed', exercises=checked)))
        return
    web = venv_python(ROOT / '.venv-web')
    if not web.is_file():
        raise SystemExit('Set up the web environment with backend/requirements-web.txt first.')
    if not (ROOT / '.env.local').is_file() and not os.getenv('DATABASE_URL'):
        raise SystemExit('Configure the local database and authentication using scripts/configure_web_demo.py first.')
    env = {**os.environ, 'AI_PYTHON': str(python), 'WEB_CONCURRENCY': '1', 'PYTHONUTF8': '1'}
    command = [str(web), '-m', 'uvicorn', 'main:app', '--app-dir', str(ROOT / 'backend'),
               '--host', '127.0.0.1', '--port', str(args.port), '--workers', '1']
    if (ROOT / '.env.local').is_file():
        command += ['--env-file', str(ROOT / '.env.local')]
    child = subprocess.Popen(command, cwd=ROOT, env=env)
    try:
        raise SystemExit(child.wait())
    except KeyboardInterrupt:
        pass
    finally:
        stop_process(child)


if __name__ == '__main__':
    main()
