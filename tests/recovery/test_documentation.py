"""Guard documented callables and prevent coupling to supervisor internals."""

import ast
from pathlib import Path


def test_recovery_callables_have_docstrings():
    root = Path(__file__).resolve().parents[2]
    missing = []
    for directory in ("recovery", "state_machine", "web"):
        for path in (root / "peekabot" / directory).glob("*.py"):
            for node in ast.walk(ast.parse(path.read_text())):
                if isinstance(
                    node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)
                ) and not ast.get_docstring(node):
                    missing.append(f"{path.name}:{node.name}")
    assert not missing, missing


def test_controller_does_not_access_supervisor_private_fields():
    path = Path(__file__).resolve().parents[2] / "peekabot/recovery/controller.py"
    tree = ast.parse(path.read_text())
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Attribute)
            and node.value.attr == "supervisor"
        ):
            assert not node.attr.startswith("_"), node.attr
