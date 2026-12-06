import importlib.util
from pathlib import Path
import pytest

spec = importlib.util.spec_from_file_location(
    "workstation_platform", Path(__file__).resolve().parents[2] / "scripts/workstation_platform.py")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
profile = module.profile


@pytest.mark.parametrize("system,machine,cuda,preference,expected", [
    ("Darwin", "arm64", None, "auto", ("mac-arm64", "2.15.0", "0.29.2", "pypi")),
    ("Darwin", "x86_64", None, "auto", ("mac-intel", "2.2.2", "0.17.2", "pypi")),
    ("Linux", "x86_64", None, "auto", ("linux-cpu", "2.8.0+cpu", "0.23.0+cpu", "https://download.pytorch.org/whl/cpu")),
    ("Linux", "x86_64", (12, 7), "auto", ("linux-cpu", "2.8.0+cpu", "0.23.0+cpu", "https://download.pytorch.org/whl/cpu")),
    ("Linux", "x86_64", (12, 8), "auto", ("linux-cu128", "2.8.0+cu128", "0.23.0+cu128", "https://download.pytorch.org/whl/cu128")),
    ("Linux", "x86_64", (13, 0), "cpu", ("linux-cpu", "2.8.0+cpu", "0.23.0+cpu", "https://download.pytorch.org/whl/cpu")),
])
def test_profiles(system, machine, cuda, preference, expected):
    assert profile(system, machine, cuda, preference) == expected


@pytest.mark.parametrize("args", [
    ("Windows", "AMD64"), ("Linux", "aarch64"),
    ("Linux", "x86_64", None, "cuda"), ("Darwin", "arm64", None, "cuda"),
    ("Linux", "x86_64", None, "invalid"),
])
def test_reject_unsupported(args):
    with pytest.raises(ValueError):
        profile(*args)
