"""Validate modules in dependency order; stop immediately after a failure."""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def main():
    """Return first failing exit code; do not require detector dependencies."""
    stages = [
        ("tests/state_machine", "test_machine.py"),
        ("tests/recovery", "test_contracts.py"),
        ("tests/recovery", "test_geometry.py"),
        ("tests/recovery", "test_planning.py"),
        ("tests/recovery", "test_viewpoints.py"),
        ("tests/demo", "test_session.py"),
        ("tests/demo", "test_server.py"),
    ]
    for directory, pattern in stages:
        result = subprocess.run(
            [sys.executable, "-m", "unittest", "discover", "-s", directory, "-p", pattern, "-v"],
            cwd=ROOT, check=False,
        )
        if result.returncode:
            return result.returncode
    print("All recovery Python modules passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
