"""Regenerate callable documentation and the REST schema from local source."""

import ast
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def describe(nodes: list[ast.stmt], prefix: str = "") -> list[str]:
    """Input: AST statements/scope. Output: Markdown for classes and functions."""
    result = []
    for node in nodes:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            continue
        name = prefix + node.name
        result += [f"### `{name}`", ""]
        if isinstance(node, ast.ClassDef):
            fields = [
                ast.unparse(item)
                for item in node.body
                if isinstance(item, ast.AnnAssign)
            ]
            if fields:
                result += ["```python", *fields, "```", ""]
        else:
            returns = " -> " + ast.unparse(node.returns) if node.returns else ""
            keyword = "async def" if isinstance(node, ast.AsyncFunctionDef) else "def"
            result += [
                "```python",
                f"{keyword} {name}({ast.unparse(node.args)}){returns}",
                "```",
                "",
            ]
        # Do not invent a class contract when a callable has no docstring.
        docstring = ast.get_docstring(node)
        if docstring:
            result += [docstring, ""]
        result += describe(node.body, name + ".")
    return result


def main() -> None:
    """Input: checked-in Python. Output: API_REFERENCE.md and openapi.json."""
    doc = [
        "# Generated recovery, identity, and tracking interface reference",
        "",
        "Signatures, annotated fields and docstrings from the source. API.md explains units and exact REST fields. Includes private helpers for debugging.",
        "",
    ]
    paths = (
        sorted((ROOT / "peekabot/recovery").glob("*.py"))
        + sorted((ROOT / "peekabot/state_machine").glob("*.py"))
        + sorted((ROOT / "peekabot/web").glob("*.py"))
        + sorted((ROOT / "peekabot/identity").glob("*.py"))
        + sorted((ROOT / "peekabot/tracker").glob("*.py"))
        + sorted((ROOT / "peekabot/depth").glob("*.py"))
    )
    paths += [ROOT / "examples/run_recovery_tracking_webcam.py"]
    for path in paths:
        tree = ast.parse(path.read_text())
        doc += [
            "## " + str(path.relative_to(ROOT)),
            "",
            ast.get_docstring(tree) or "",
            "",
        ]
        doc += describe(tree.body)
    destination = ROOT / "docs/recovery"
    destination.mkdir(parents=True, exist_ok=True)
    (destination / "API_REFERENCE.md").write_text("\n".join(doc))
    from peekabot.web.app import create_app

    (destination / "openapi.json").write_text(
        json.dumps(create_app(run_clock=False).openapi(), indent=2) + "\n"
    )


if __name__ == "__main__":
    main()
