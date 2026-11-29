"""Platform helpers for the web integration; research code stays unchanged."""
import os
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]


def venv_python(directory, windows=None):
    windows = os.name == 'nt' if windows is None else windows
    return Path(directory) / ('Scripts/python.exe' if windows else 'bin/python')


def find_ai_python(requested=None):
    if requested:
        return requested
    if sys.version_info[:2] == (3, 11):
        return sys.executable
    python = shutil.which('python3.11')
    if python:
        return python
    if os.name == 'nt' and shutil.which('py'):
        try:
            return subprocess.check_output(['py', '-3.11', '-c', 'import sys; print(sys.executable)'], text=True).strip()
        except subprocess.CalledProcessError:
            pass
    raise SystemExit('Python 3.11 is required. On Windows run: py -3.11 scripts/setup_web_ai.py')


def frontend_command(port):
    # Invoke Node directly: npm.cmd needs a shell on Windows and can orphan Vite on exit.
    node = shutil.which('node')
    vite = ROOT / 'dashboard/node_modules/vite/bin/vite.js'
    if not node or not vite.is_file():
        raise SystemExit('Install Node.js 22.12+ and run npm ci in dashboard first.')
    return [node, str(vite), '--host', 'localhost', '--port', str(port), '--strictPort']


def stop_process(child):
    if child.poll() is None:
        child.terminate()
        try:
            child.wait(timeout=5)
        except subprocess.TimeoutExpired:
            child.kill()
            child.wait(timeout=5)
