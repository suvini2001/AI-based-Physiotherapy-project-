"""Install an isolated inference environment without changing research environments."""
import argparse
from pathlib import Path
from web_runtime import find_ai_python, venv_python
import subprocess

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--python', help='Path to a Python 3.11 interpreter (auto-detected by default)')
    args = parser.parse_args()
    args.python = find_ai_python(args.python)
    version = subprocess.check_output([args.python, '-c', 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'], text=True).strip()
    if version != '3.11':
        raise SystemExit('This tested runtime uses Python 3.11. Existing environments will not be changed.')
    env = ROOT / '.venv-ai'
    if not env.exists():
        subprocess.run([args.python, '-m', 'venv', str(env)], check=True)
    python = venv_python(env)
    installed_version = subprocess.check_output([str(python), '-c', 'import sys; print(f"{sys.version_info.major}.{sys.version_info.minor}")'], text=True).strip()
    if installed_version != '3.11':
        raise SystemExit('Existing .venv-ai has a different Python version; no changes made.')
    subprocess.run([str(python), '-m', 'pip', 'install', '-r', str(ROOT / 'backend/requirements-ai-lock.txt')], check=True)
    print('Isolated AI environment ready. Run scripts/run_web_ai.py --check with your web Python interpreter.')


if __name__ == '__main__':
    main()
