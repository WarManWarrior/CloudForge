"""Go route discovery using tree-sitter-go with a regex fallback."""

from __future__ import annotations

import re
from pathlib import Path

_HANDLE = re.compile(
    r"(?:http|mux|router|r)\.(?:HandleFunc|Handle|GET|POST|PUT|DELETE|PATCH)\(\s*\"([^\"]+)\""
)
_HANDLE_METHOD = re.compile(
    r"\.(GET|POST|PUT|DELETE|PATCH)\(\s*\"([^\"]+)\""
)


def _regex_routes(text: str) -> set[tuple[str, str]]:
    routes: set[tuple[str, str]] = set()
    for match in _HANDLE.finditer(text):
        routes.add(("GET", match.group(1)))
    for match in _HANDLE_METHOD.finditer(text):
        routes.add((match.group(1), match.group(2)))
    return routes


def _tree_sitter_routes(text: str) -> set[tuple[str, str]]:
    try:
        import tree_sitter_go as ts_go
        from tree_sitter import Language, Parser
    except Exception:
        return set()
    parser = Parser(Language(ts_go.language()))
    source = text.encode("utf-8")
    tree = parser.parse(source)
    routes: set[tuple[str, str]] = set()

    def walk(node) -> None:
        if node.type == "call_expression":
            call_text = source[node.start_byte : node.end_byte].decode("utf-8", "replace")
            for method, path in _regex_routes(call_text):
                routes.add((method, path))
        for child in node.children:
            walk(child)

    walk(tree.root_node)
    return routes


def discover_go_routes(root: Path) -> list[tuple[str, str, str]]:
    found: set[tuple[str, str]] = set()
    for source in sorted(Path(root).rglob("*.go")):
        text = source.read_text(encoding="utf-8", errors="ignore")
        found |= _tree_sitter_routes(text)
        found |= _regex_routes(text)
    return sorted((method, path, "go_handler") for method, path in found)


__all__ = ["discover_go_routes"]
