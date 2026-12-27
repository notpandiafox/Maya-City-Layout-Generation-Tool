"""citymaya's modules use only each other's public names (plan M19)."""

import ast
from pathlib import Path

PACKAGE = Path(__file__).resolve().parent.parent / "src" / "citymaya"
MODULES = {path.stem for path in PACKAGE.glob("*.py")}


def private_uses(source):
    """`module._name` and `from citymaya.module import _name`, for citymaya's own modules."""
    found = []
    for node in ast.walk(ast.parse(source)):
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in MODULES and node.attr.startswith("_"):
                found.append(f"{node.value.id}.{node.attr}")
        if isinstance(node, ast.ImportFrom) and (node.module or "").startswith("citymaya."):
            found += [f"{node.module}.{a.name}" for a in node.names if a.name.startswith("_")]
    return found


def test_private_uses_are_found():
    assert private_uses("from citymaya import draw\ndraw._undo_off()") == ["draw._undo_off"]
    assert private_uses("from citymaya.rules import _span") == ["citymaya.rules._span"]
    assert private_uses("from citymaya.rules import leaves as _leaves\nself._x") == []


def test_no_module_uses_another_modules_private_names():
    uses = {
        path.name: private_uses(path.read_text(encoding="utf-8"))
        for path in sorted(PACKAGE.glob("*.py"))
    }
    assert {name: found for name, found in uses.items() if found} == {}
