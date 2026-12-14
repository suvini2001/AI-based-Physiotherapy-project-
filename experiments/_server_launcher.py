"""
experiments/_server_launcher.py — runs the real API server as its own process,
for the server-crash experiment (n13_server_restart.py).

  python experiments/_server_launcher.py PORT [--crash-after-sync N]

--crash-after-sync N: the process exits at once after the N-th successful
/api/sync has been handled and committed, before the reply is sent. This is
the worst moment for a crash: the session is stored, but the device never
hears so, and must retry. Configuration (database, secrets) comes from the
environment, set by the experiment.
"""
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "backend"))     # first, so "import main" is backend/main.py, not the laptop app


class CrashAfterSync:
    """ASGI wrapper: when the N-th /api/sync reply is about to start, exit."""

    def __init__(self, app, n):
        self.app, self.n, self.count = app, n, 0

    async def __call__(self, scope, receive, send):
        if scope.get("type") == "http" and scope.get("path") == "/api/sync":
            async def send_or_crash(message):
                if message["type"] == "http.response.start" and message["status"] == 200:
                    self.count += 1
                    if self.count >= self.n:
                        os._exit(3)               # stored and committed; the reply never leaves
                await send(message)
            return await self.app(scope, receive, send_or_crash)
        return await self.app(scope, receive, send)


def main():
    port = int(sys.argv[1])
    crash = int(sys.argv[sys.argv.index("--crash-after-sync") + 1]) if "--crash-after-sync" in sys.argv else None
    import uvicorn
    import main as backend
    app = CrashAfterSync(backend.app, crash) if crash else backend.app
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="warning")


if __name__ == "__main__":
    main()
