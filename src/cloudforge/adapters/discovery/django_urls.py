"""Static Django URLconf discovery (no repository code execution)."""

from __future__ import annotations

import ast
import re
from pathlib import Path

_URL_CALLS = {"path", "re_path", "url"}


def _normalize(raw: str) -> str:
    value = raw.strip()
    value = value.lstrip("^").rstrip("$")
    if not value.startswith("/"):
        value = f"/{value}"
    return re.sub(r"/+", "/", value) or "/"


def discover_django_urls(root: Path) -> list[tuple[str, str]]:
    """Return ``(path, handler)`` pairs from every ``urls.py`` URLconf."""
    found: dict[str, str] = {}
    for urls_file in sorted(Path(root).rglob("urls.py")):
        try:
            source = urls_file.read_text(encoding="utf-8-sig", errors="ignore").lstrip(
                "\ufeff"
            )
            tree = ast.parse(source, filename=str(urls_file))
        except (OSError, SyntaxError, ValueError):
            continue
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or not node.args:
                continue
            func = node.func
            name = func.id if isinstance(func, ast.Name) else getattr(func, "attr", "")
            if name not in _URL_CALLS:
                continue
            first = node.args[0]
            if not (isinstance(first, ast.Constant) and isinstance(first.value, str)):
                continue
            handler = ""
            if len(node.args) > 1:
                target = node.args[1]
                handler = (
                    target.id
                    if isinstance(target, ast.Name)
                    else getattr(target, "attr", "")
                )
            found[_normalize(first.value)] = handler or "django_view"
    return sorted(found.items())


__all__ = ["discover_django_urls"]
