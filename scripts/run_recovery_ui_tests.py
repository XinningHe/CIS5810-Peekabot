"""Launch service and Node UI tests in one network/process environment."""
import shutil
import subprocess
import sys
from pathlib import Path
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from peekabot.demo.server import DemoServer


def main():
    """Return Node's exit code and always release server threads/sockets."""
    node = shutil.which("node")
    if not node:
        raise SystemExit("Node is required only for JavaScript validation")
    with DemoServer(("127.0.0.1", 0)) as server:
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            return subprocess.run(
                [node, str(ROOT / "scripts/test_recovery_ui.cjs"),
                 f"http://127.0.0.1:{server.server_port}"],
                cwd=ROOT, timeout=30, check=False,
            ).returncode
        finally:
            server.shutdown()
            thread.join(timeout=2)


if __name__ == "__main__":
    raise SystemExit(main())
