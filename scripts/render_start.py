"""Run the API and durable task worker in one Render service.

Render disks are attached to one service, so the API and worker share the
same SQLite database and artifact directory without cross-service locking.
"""
from __future__ import annotations

import os
import signal
import subprocess
import sys
import time


def main() -> int:
    worker = subprocess.Popen([sys.executable, "-m", "app.worker"])
    api = subprocess.Popen([
        sys.executable, "-m", "uvicorn", "app.main:app",
        "--host", "0.0.0.0", "--port", os.getenv("PORT", "8000"),
    ])

    stopping = False

    def stop(_signum, _frame):
        nonlocal stopping
        stopping = True
        for process in (api, worker):
            if process.poll() is None:
                process.terminate()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)

    try:
        while not stopping:
            api_code = api.poll()
            worker_code = worker.poll()
            if api_code is not None:
                return api_code
            if worker_code is not None:
                print(
                    f"NEXUS worker exited ({worker_code}); restarting in 5 seconds",
                    flush=True,
                )
                time.sleep(5)
                if not stopping:
                    worker = subprocess.Popen([sys.executable, "-m", "app.worker"])
            time.sleep(1)
        return 0
    finally:
        for process in (api, worker):
            if process.poll() is None:
                process.terminate()
        for process in (api, worker):
            try:
                process.wait(timeout=10)
            except subprocess.TimeoutExpired:
                process.kill()


if __name__ == "__main__":
    raise SystemExit(main())
