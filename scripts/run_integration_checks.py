"""Start an isolated live service and run a smoke, UI-logic or browser check."""

import os
import socket
import subprocess
import sys
import time
from pathlib import Path
from urllib.request import urlopen


def main() -> int:
    """Input: --ui or --browser; default HTTP smoke. Output: process exit code.

    Pick a free port, wait for service health, run the client in the same
    network namespace, and clean up even after test failure. Save server logs.
    """
    root = Path(__file__).resolve().parents[1]
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    env = dict(os.environ, BASE_URL=f"http://127.0.0.1:{port}")
    output = root / "validation"
    output.mkdir(exist_ok=True)
    with (output / "service.log").open("w") as log:
        server = subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "peekabot.web.app:app",
                "--host",
                "127.0.0.1",
                "--port",
                str(port),
            ],
            cwd=root,
            stdout=log,
            stderr=log,
        )
        try:
            for _ in range(100):
                try:
                    with urlopen(env["BASE_URL"] + "/healthz", timeout=0.5) as response:
                        if response.status == 200:
                            break
                except OSError:
                    time.sleep(0.05)
            else:
                raise RuntimeError("Service not ready; inspect validation/service.log")
            args = [sys.executable, "scripts/smoke_recovery_map.py", env["BASE_URL"]]
            if "--ui" in sys.argv:
                args = ["node", "validation/studio-unit.mjs"]
            if "--browser" in sys.argv:
                args = ["node", "validation/studio-browser.cjs"]
            return subprocess.run(args, cwd=root, env=env, timeout=60).returncode
        finally:
            server.terminate()
            try:
                server.wait(timeout=5)
            except subprocess.TimeoutExpired:
                server.kill()
                server.wait()


if __name__ == "__main__":
    raise SystemExit(main())
