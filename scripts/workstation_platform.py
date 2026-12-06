"""Select native demo dependencies without importing ML packages."""
import os
import platform
import re
import subprocess
import sys
from pathlib import Path


def profile(system, machine, cuda_version=None, preference="auto"):
    if preference not in ("auto", "cpu", "cuda"):
        raise ValueError("PEEKABOT_TORCH must be auto, cpu or cuda")
    if system == "Darwin" and machine in ("arm64", "x86_64"):
        if preference == "cuda":
            raise ValueError("CUDA wheels are not supported on macOS")
        if machine == "arm64":
            return ("mac-arm64", "2.15.0", "0.29.2", "pypi")
        return ("mac-intel", "2.2.2", "0.17.2", "pypi")
    if system == "Linux" and machine == "x86_64":
        compatible = cuda_version is not None and cuda_version >= (12, 8)
        if preference == "cuda" and not compatible:
            raise ValueError("CUDA setup requires an NVIDIA driver advertising CUDA 12.8 or newer")
        flavor = "cu128" if compatible and preference != "cpu" else "cpu"
        return ("linux-" + flavor, "2.8.0+" + flavor, "0.23.0+" + flavor,
                "https://download.pytorch.org/whl/" + flavor)
    raise ValueError("Use native macOS arm64/x86_64 or Linux x86_64 (including WSL2); native Windows is not supported")


def cuda_version():
    try:
        result = subprocess.run(["nvidia-smi"], capture_output=True, text=True,
                                timeout=5, check=True)
    except (OSError, subprocess.SubprocessError):
        return None
    match = re.search(r"CUDA Version:\s*(\d+)\.(\d+)", result.stdout)
    return tuple(map(int, match.groups())) if match else None


def check_python():
    if sys.version_info[:2] != (3, 11):
        raise ValueError("Use native Python 3.11; set PYTHON311 to its executable if needed")
    system, machine = platform.system(), platform.machine()
    if system == "Darwin" and machine == "x86_64":
        result = subprocess.run(["sysctl", "-n", "sysctl.proc_translated"],
                                capture_output=True, text=True)
        if result.returncode == 0 and result.stdout.strip() == "1":
            raise ValueError("Rosetta Python detected; use native arm64 Python 3.11")
    profile(system, machine)
    return system, machine


def main():
    try:
        system, machine = check_python()
        if sys.argv[1:] == ["--check"]:
            return
        if sys.argv[1:] != ["--profile"]:
            raise ValueError("Use --check or --profile")
        choice = profile(system, machine, cuda_version() if system == "Linux" else None,
                         os.environ.get("PEEKABOT_TORCH", "auto"))
        print(*choice)
    except ValueError as error:
        raise SystemExit(str(error)) from error


if __name__ == "__main__":
    main()
