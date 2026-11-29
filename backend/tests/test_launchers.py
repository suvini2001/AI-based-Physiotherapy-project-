"""Launcher contracts: platform paths, no shell, and failure before DB setup."""
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / 'scripts'))
import web_runtime
import start_ai_demo


def test_windows_and_unix_virtual_environment_paths(tmp_path):
    assert web_runtime.venv_python(tmp_path, windows=True) == tmp_path / 'Scripts/python.exe'
    assert web_runtime.venv_python(tmp_path, windows=False) == tmp_path / 'bin/python'


def test_frontend_uses_node_directly_even_with_spaces(tmp_path, monkeypatch):
    vite = tmp_path / 'dashboard/node_modules/vite/bin/vite.js'
    vite.parent.mkdir(parents=True)
    vite.write_text('// test fixture')
    monkeypatch.setattr(web_runtime, 'ROOT', tmp_path)
    monkeypatch.setattr(web_runtime.shutil, 'which', lambda name: 'C:/Program Files/nodejs/node.exe')
    command = web_runtime.frontend_command(5180)
    assert command[:2] == ['C:/Program Files/nodejs/node.exe', str(vite)]
    assert '--strictPort' in command


def test_demo_checks_installation_before_configuring_database(tmp_path, monkeypatch):
    monkeypatch.setattr(start_ai_demo, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['start_ai_demo.py'])
    monkeypatch.setattr(start_ai_demo, 'configure', lambda: pytest.fail('DB must not be configured before preflight'))
    with pytest.raises(SystemExit, match='setup_web_ai'):
        start_ai_demo.main()


def test_demo_stop_reaps_child():
    import subprocess
    child = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'])
    web_runtime.stop_process(child)
    assert child.poll() is not None
