"""Next.js filesystem route discovery for pages/ and app/ routers."""

from __future__ import annotations

from pathlib import Path

_SKIP_STEMS = {"_app", "_document", "_error", "404", "500"}


def _normalize(segments: list[str]) -> str:
    cleaned = [segment for segment in segments if segment and not segment.startswith("(")]
    return "/" + "/".join(cleaned) if cleaned else "/"


def discover_nextjs_routes(root: Path) -> list[tuple[str, str]]:
    root = Path(root)
    found: dict[str, str] = {}

    api_root = root / "pages" / "api"
    if api_root.is_dir():
        for path in sorted(api_root.rglob("*")):
            if not path.is_file() or path.suffix not in {".js", ".jsx", ".ts", ".tsx"}:
                continue
            relative = path.relative_to(api_root).with_suffix("")
            parts = list(relative.parts)
            if parts and parts[-1] == "index":
                parts = parts[:-1]
            found[_normalize(["api", *parts])] = path.stem

    pages_root = root / "pages"
    if pages_root.is_dir():
        for path in sorted(pages_root.rglob("*")):
            if not path.is_file() or path.suffix not in {".js", ".jsx", ".ts", ".tsx"}:
                continue
            relative = path.relative_to(pages_root).with_suffix("")
            if relative.parts and (
                relative.parts[0] == "api" or relative.stem in _SKIP_STEMS
            ):
                continue
            parts = list(relative.parts)
            if parts and parts[-1] == "index":
                parts = parts[:-1]
            found[_normalize(parts)] = path.stem

    app_root = root / "app"
    if app_root.is_dir():
        for path in sorted(app_root.rglob("route.*")):
            if path.suffix not in {".js", ".jsx", ".ts", ".tsx"}:
                continue
            parts = list(path.relative_to(app_root).parent.parts)
            found[_normalize(parts)] = path.stem

    return sorted(found.items())


__all__ = ["discover_nextjs_routes"]
