"""Translation placeholders must be plain identifiers, as hassfest requires."""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

BASE = Path(__file__).parents[2] / "custom_components" / "notion_workspace" / "translations"
IDENTIFIER = re.compile(r"[a-zA-Z_][a-zA-Z0-9_]*")


def _strings(node: object, path: str = ""):
    if isinstance(node, dict):
        for key, value in node.items():
            yield from _strings(value, f"{path}.{key}")
    elif isinstance(node, str):
        yield path, node


@pytest.mark.parametrize("lang", ["en", "sv"])
def test_placeholders_are_identifiers(lang: str) -> None:
    data = json.loads((BASE / f"{lang}.json").read_text(encoding="utf-8"))
    bad = [
        (path, inner)
        for path, text in _strings(data)
        for inner in re.findall(r"\{([^{}]*)\}", text)
        if not IDENTIFIER.fullmatch(inner)
    ]
    assert bad == []
