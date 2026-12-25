"""Work out how a repository starts, without running any of its code.

The generated image is only as good as its start command. This module finds the
module that creates the web app, the folder Python has to import from, the script
Node has to run, and imports that point at files the repository doesn't contain.
"""

from __future__ import annotations

import ast
import json
import re
import sys
import tomllib
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

SKIPPED_DIRS = frozenset(
    {
        ".git",
        ".next",
        ".tox",
        ".venv",
        "__pycache__",
        "build",
        "coverage",
        "dist",
        "node_modules",
        "site-packages",
        "venv",
    }
)
_TEST_DIRS = frozenset({"__tests__", "e2e", "spec", "test", "tests"})
_MAX_FILES = 2000
_MAX_FILE_BYTES = 512 * 1024

_APP_CLASSES = {"fastapi": "FastAPI", "flask": "Flask"}
_MODULE_NAMES = ("main", "app", "server", "asgi", "wsgi", "api", "run", "application")
_VARIABLE_NAMES = ("app", "application", "api", "server")
_FACTORY_NAMES = ("create_app", "make_app", "get_app", "build_app", "app_factory")

# Import names that don't match the name of the package that provides them.
_IMPORT_TO_PACKAGE = {
    "attr": "attrs",
    "bs4": "beautifulsoup4",
    "crypto": "pycryptodome",
    "cv2": "opencv-python",
    "dateutil": "python-dateutil",
    "docx": "python-docx",
    "dotenv": "python-dotenv",
    "fitz": "pymupdf",
    "git": "gitpython",
    "jose": "python-jose",
    "jwt": "pyjwt",
    "magic": "python-magic",
    "multipart": "python-multipart",
    "mysqldb": "mysqlclient",
    "openssl": "pyopenssl",
    "pil": "pillow",
    "pkg_resources": "setuptools",
    "rest_framework": "djangorestframework",
    "serial": "pyserial",
    "skimage": "scikit-image",
    "sklearn": "scikit-learn",
    "slugify": "python-slugify",
    "socketio": "python-socketio",
    "telegram": "python-telegram-bot",
    "win32api": "pywin32",
    "yaml": "pyyaml",
}
# Packages that arrive with a framework and are often imported directly.
_BUNDLED_WITH = {
    "fastapi": {"annotated_types", "anyio", "pydantic", "pydantic_core", "starlette",
                "typing_extensions", "idna"},
    "flask": {"blinker", "click", "itsdangerous", "jinja2", "markupsafe", "werkzeug"},
    "django": {"asgiref", "sqlparse"},
    "pydantic": {"annotated_types", "pydantic_core", "typing_extensions"},
    "requests": {"certifi", "charset_normalizer", "idna", "urllib3"},
    "httpx": {"anyio", "certifi", "h11", "httpcore", "idna", "sniffio"},
    "boto3": {"botocore", "dateutil", "jmespath", "s3transfer", "urllib3"},
    "pandas": {"dateutil", "numpy", "pytz"},
    "scikit-learn": {"joblib", "numpy", "scipy", "threadpoolctl"},
    "sqlalchemy": {"greenlet", "typing_extensions"},
    "flask-sqlalchemy": {"sqlalchemy"},
    "sqlmodel": {"pydantic", "sqlalchemy"},
}


@dataclass(frozen=True)
class PythonStart:
    """Where the web app object lives and how to import it."""

    entrypoint: str
    path: Path
    python_path: str = "."
    factory: bool = False


def _read(path: Path) -> str:
    try:
        if path.stat().st_size > _MAX_FILE_BYTES:
            return ""
        return path.read_text(encoding="utf-8-sig", errors="ignore")
    except OSError:
        return ""


def iter_source_files(
    root: Path, suffixes: set[str], *, include_tests: bool = False
) -> Iterator[Path]:
    """Yield the repository's own source files, nearest to the root first."""

    root = Path(root)
    skipped = SKIPPED_DIRS if include_tests else SKIPPED_DIRS | _TEST_DIRS
    found = 0
    pending = [root]
    while pending:
        folder = pending.pop(0)
        try:
            entries = sorted(folder.iterdir())
        except OSError:
            continue
        for entry in entries:
            if entry.is_symlink():
                continue
            if entry.is_dir():
                if entry.name not in skipped:
                    pending.append(entry)
            elif entry.suffix in suffixes:
                yield entry
                found += 1
                if found >= _MAX_FILES:
                    return


def _parse(path: Path) -> ast.Module | None:
    try:
        return ast.parse(_read(path))
    except (SyntaxError, ValueError, RecursionError):
        return None


# ----------------------------------------------------------------------
# Python dependencies
# ----------------------------------------------------------------------
def normalize_package(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).strip("-").lower()


def _requirement_name(line: str) -> str | None:
    line = line.split("#egg=")[-1] if "#egg=" in line else line.split("#", 1)[0]
    match = re.match(r"\s*([A-Za-z0-9][A-Za-z0-9._-]*)", line)
    return normalize_package(match.group(1)) if match else None


def _requirements_file(path: Path, root: Path, seen: set[Path]) -> set[str]:
    resolved = path.resolve()
    if resolved in seen or not resolved.is_relative_to(root.resolve()):
        return set()
    seen.add(resolved)
    names: set[str] = set()
    for line in _read(path).splitlines():
        include = re.match(r"\s*(?:-r|--requirement)[\s=]+(\S+)", line)
        if include:
            names |= _requirements_file(path.parent / include.group(1), root, seen)
        elif not line.strip().startswith("-"):
            name = _requirement_name(line)
            if name:
                names.add(name)
        elif "#egg=" in line:
            name = _requirement_name(line)
            if name:
                names.add(name)
    return names


def _load_toml(path: Path) -> dict[str, Any]:
    try:
        return tomllib.loads(_read(path))
    except tomllib.TOMLDecodeError:
        return {}


def pyproject_dependencies(root: Path) -> set[str]:
    data = _load_toml(Path(root) / "pyproject.toml")
    names: set[str] = set()
    project = data.get("project")
    if isinstance(project, dict):
        for item in project.get("dependencies") or []:
            name = _requirement_name(str(item))
            if name:
                names.add(name)
    tool = data.get("tool")
    poetry = tool.get("poetry") if isinstance(tool, dict) else None
    if isinstance(poetry, dict) and isinstance(poetry.get("dependencies"), dict):
        names.update(
            normalize_package(name) for name in poetry["dependencies"] if name != "python"
        )
    return names


def pyproject_is_installable(root: Path) -> bool:
    """False for a pyproject.toml that only configures tools such as Ruff."""

    data = _load_toml(Path(root) / "pyproject.toml")
    tool = data.get("tool")
    return "project" in data or (isinstance(tool, dict) and "poetry" in tool)


def uses_poetry_only(root: Path) -> bool:
    """True when only Poetry can read the dependencies, with or without a lock."""

    data = _load_toml(Path(root) / "pyproject.toml")
    tool = data.get("tool")
    return "project" not in data and isinstance(tool, dict) and "poetry" in tool


def direct_dependencies(root: Path) -> set[str]:
    """Packages the repository asks for by name."""

    root = Path(root)
    return _requirements_file(root / "requirements.txt", root, set()) | pyproject_dependencies(
        root
    )


def locked_dependencies(root: Path) -> set[str]:
    """Every package named in a lock file, indirect ones included."""

    names: set[str] = set()
    for lock in ("uv.lock", "poetry.lock"):
        packages = _load_toml(Path(root) / lock).get("package")
        if isinstance(packages, list):
            names.update(
                normalize_package(str(item["name"]))
                for item in packages
                if isinstance(item, dict) and item.get("name")
            )
    return names


# ----------------------------------------------------------------------
# Python entrypoint
# ----------------------------------------------------------------------
def _constructor_names(tree: ast.Module, framework: str) -> set[str]:
    wanted = _APP_CLASSES[framework]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module:
            if node.module.split(".")[0] == framework:
                names.update(a.asname or a.name for a in node.names if a.name == wanted)
        elif isinstance(node, ast.Import):
            names.update(
                f"{a.asname or a.name}.{wanted}" for a in node.names if a.name == framework
            )
    return names


def _call_name(node: ast.AST | None) -> str | None:
    if not isinstance(node, ast.Call):
        return None
    if isinstance(node.func, ast.Name):
        return node.func.id
    if isinstance(node.func, ast.Attribute) and isinstance(node.func.value, ast.Name):
        return f"{node.func.value.id}.{node.func.attr}"
    return None


def _needs_no_arguments(func: ast.FunctionDef) -> bool:
    args = func.args
    positional = len(args.posonlyargs) + len(args.args)
    return positional == len(args.defaults) and all(d is not None for d in args.kw_defaults)


def _app_objects(tree: ast.Module, framework: str) -> list[tuple[str, bool]]:
    """Return ``(name, is_factory)`` for module-level apps and app factories."""

    constructors = _constructor_names(tree, framework)
    factories = {
        node.name
        for node in tree.body
        if isinstance(node, ast.FunctionDef)
        and constructors
        and any(_call_name(item) in constructors for item in ast.walk(node))
        and any(isinstance(item, ast.Return) and item.value for item in ast.walk(node))
    }
    # A factory imported from another module still names itself clearly.
    imported = {
        alias.asname or alias.name
        for node in tree.body
        if isinstance(node, ast.ImportFrom)
        for alias in node.names
        if (alias.asname or alias.name) in _FACTORY_NAMES
    }
    found: list[tuple[str, bool]] = []
    for node in tree.body:
        targets: list[ast.expr] = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        if targets and _call_name(node.value) in constructors | factories | imported:  # type: ignore[attr-defined]
            found.extend((t.id, False) for t in targets if isinstance(t, ast.Name))
    if not found:
        found.extend(
            (node.name, True)
            for node in tree.body
            if isinstance(node, ast.FunctionDef)
            and node.name in factories
            and _needs_no_arguments(node)
        )
    return found


def _imports(tree: ast.Module) -> Iterator[tuple[str, list[str], int]]:
    """Yield ``(module, names, line)`` for absolute imports that always run."""

    def walk(body: list[ast.stmt]) -> Iterator[tuple[str, list[str], int]]:
        for node in body:
            if isinstance(node, ast.Import):
                for alias in node.names:
                    yield alias.name, [], node.lineno
            elif isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
                yield node.module, [alias.name for alias in node.names], node.lineno
            elif isinstance(node, (ast.With, ast.ClassDef)):
                yield from walk(node.body)

    # Imports inside functions, `if` and `try` may be optional, so they're left out.
    yield from walk(tree.body)


def _resolve(import_root: Path, module: str) -> Path | None:
    """The file or folder for a dotted module under ``import_root``."""

    base = import_root.joinpath(*module.split("."))
    if base.with_suffix(".py").is_file():
        return base.with_suffix(".py")
    if (base / "__init__.py").is_file():
        return base / "__init__.py"
    if base.is_dir() and any(base.glob("*.py")):
        return base
    return None


def _import_root(root: Path, path: Path, tree: ast.Module) -> Path:
    """The folder that has to be on ``sys.path`` for the file's own imports."""

    package_root = path.parent
    while package_root != root and (package_root / "__init__.py").is_file():
        package_root = package_root.parent
    choices = list(dict.fromkeys([root, package_root, root / "src", path.parent]))
    choices = [choice for choice in choices if path.is_relative_to(choice)]

    def resolved(choice: Path) -> int:
        return sum(_resolve(choice, module) is not None for module, _, _ in _imports(tree))

    best = max(choices, key=resolved)
    # With nothing to tell them apart, a src layout is importable from src.
    if resolved(best) == 0 and path.is_relative_to(root / "src") and package_root != path.parent:
        return package_root
    return best


def _rank(position: int, options: tuple[str, ...], name: str) -> int:
    return options.index(name) if name in options else len(options) + position


def find_python_start(root: Path, framework: str) -> PythonStart | None:
    """Find the FastAPI or Flask app the server should load."""

    if framework not in _APP_CLASSES:
        return None
    root = Path(root)
    found: list[tuple[tuple[int, ...], PythonStart]] = []
    for path in iter_source_files(root, {".py"}):
        if path.name.startswith("test_") or path.name == "conftest.py":
            continue
        tree = _parse(path)
        if tree is None:
            continue
        for order, (name, factory) in enumerate(_app_objects(tree, framework)):
            import_root = _import_root(root, path, tree)
            relative = path.relative_to(import_root).with_suffix("")
            parts = list(relative.parts)
            if parts[-1] == "__init__":
                parts.pop()
            if not parts or not all(part.isidentifier() for part in (*parts, name)):
                continue
            key = (
                int(factory),
                len(path.relative_to(root).parts),
                _rank(0, _MODULE_NAMES, path.stem),
                _rank(order, _VARIABLE_NAMES, name),
            )
            found.append(
                (
                    key,
                    PythonStart(
                        entrypoint=f"{'.'.join(parts)}:{name}",
                        path=path,
                        python_path=import_root.relative_to(root).as_posix(),
                        factory=factory,
                    ),
                )
            )
    return min(found, key=lambda item: item[0])[1] if found else None


# ----------------------------------------------------------------------
# Imports that can't be satisfied
# ----------------------------------------------------------------------
def _is_provided(module: str, packages: set[str]) -> bool:
    name = module.lower()
    package = _IMPORT_TO_PACKAGE.get(name, normalize_package(name))
    if package in packages:
        return True
    if any(module in _BUNDLED_WITH.get(item, ()) for item in packages):
        return True
    # psycopg2 from psycopg2-binary, google from google-cloud-storage, and so on.
    return any(
        package in item.split("-") or item.startswith(package) or item.endswith(f"-{package}")
        for item in packages
    )


def find_missing_imports(root: Path, start: PythonStart) -> list[str]:
    """Explain imports that will fail when the app starts.

    Follows imports from the entrypoint. A module inside one of the repository's
    own packages that isn't there is certain to fail. A top-level name found
    neither in the repository nor among its dependencies is very likely to.
    """

    root = Path(root)
    import_root = root / start.python_path
    packages = direct_dependencies(root) | locked_dependencies(root)
    if not packages:
        return []
    project = _load_toml(root / "pyproject.toml").get("project")
    if isinstance(project, dict) and project.get("name"):
        # `pip install .` makes the repository's own package importable.
        packages.add(normalize_package(str(project["name"])))
    missing: dict[str, tuple[str, int]] = {}
    seen: set[Path] = set()
    pending = [start.path]
    while pending and len(seen) < _MAX_FILES:
        path = pending.pop(0)
        if path in seen or not path.is_file():
            continue
        seen.add(path)
        tree = _parse(path)
        if tree is None:
            continue
        for module, names, line in _imports(tree):
            top = module.split(".")[0]
            if top in sys.stdlib_module_names or top == "__future__":
                continue
            target = _resolve(import_root, module)
            if target is not None:
                pending.append(target / "__init__.py" if target.is_dir() else target)
                pending.extend(
                    item
                    for name in names
                    if (item := _resolve(import_root, f"{module}.{name}")) is not None
                )
                continue
            if _resolve(import_root, top) is not None:
                name = module
            elif _is_provided(top, packages):
                continue
            else:
                name = top
            missing.setdefault(name, (path.relative_to(root).as_posix(), line))
    return [
        f"{source} line {line} imports '{name}', which isn't in the repository or its "
        "dependency list, so the app will probably stop at startup."
        for name, (source, line) in sorted(missing.items())
    ]


# ----------------------------------------------------------------------
# Node entrypoint
# ----------------------------------------------------------------------
_NODE_CANDIDATES = (
    "server",
    "app",
    "index",
    "main",
    "src/server",
    "src/app",
    "src/index",
    "src/main",
)
_JS_SUFFIXES = (".js", ".mjs", ".cjs")
_START_SCRIPT_RE = re.compile(r"(?:^|[\s;&|])node\s+((?:-\S+\s+)*)([^\s;&|]+)")
_SAFE_SCRIPT_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:js|cjs|mjs)$")


def _load_jsonc(path: Path) -> dict[str, Any]:
    """tsconfig.json allows comments and trailing commas."""

    text = re.sub(r'("(?:\\.|[^"\\])*")|/\*.*?\*/|//[^\n]*',
                  lambda m: m.group(1) or "", _read(path), flags=re.S)
    text = re.sub(r",(\s*[}\]])", r"\1", text)
    try:
        value = json.loads(text)
    except json.JSONDecodeError:
        return {}
    return value if isinstance(value, dict) else {}


def _safe_script(value: str, *, built: bool, root: Path) -> str | None:
    value = value.strip("\"'").removeprefix("./")
    if not value.endswith(_JS_SUFFIXES):
        folder_index = (root / value / "index.js").is_file()
        value = f"{value.rstrip('/')}/index.js" if folder_index else f"{value}.js"
    if ".." in value.split("/") or not _SAFE_SCRIPT_RE.match(value):
        return None
    # A file the build step creates can't be checked here.
    return value if built or (root / value).is_file() else None


def find_node_entrypoint(root: Path, package: dict[str, Any]) -> str | None:
    """The script ``node`` should run, from the start script when there is one."""

    root = Path(root)
    scripts = package.get("scripts")
    scripts = scripts if isinstance(scripts, dict) else {}
    built = bool(scripts.get("build"))
    for script in ("start:prod", "start"):
        match = _START_SCRIPT_RE.search(str(scripts.get(script) or ""))
        if match:
            value = _safe_script(match.group(2), built=built, root=root)
            if value:
                return value
    if (root / "tsconfig.json").is_file() and built:
        options = _load_jsonc(root / "tsconfig.json").get("compilerOptions")
        options = options if isinstance(options, dict) else {}
        out_dir = str(options.get("outDir") or "dist").removeprefix("./").strip("/")
        root_dir = str(options.get("rootDir") or "").removeprefix("./").strip("/")
        for candidate in _NODE_CANDIDATES:
            if (root / f"{candidate}.ts").is_file():
                # Without a rootDir, tsc drops the folder all sources share.
                keep = root_dir == "." and candidate.startswith("src/")
                stem = candidate if keep else candidate.removeprefix("src/")
                return _safe_script(f"{out_dir}/{stem}.js", built=True, root=root)
        return _safe_script(f"{out_dir}/server.js", built=True, root=root)
    main = package.get("main")
    if isinstance(main, str) and main:
        value = _safe_script(main, built=built, root=root)
        if value:
            return value
    for candidate in _NODE_CANDIDATES:
        for suffix in _JS_SUFFIXES:
            if (root / f"{candidate}{suffix}").is_file():
                return f"{candidate}{suffix}"
    return None


__all__ = [
    "PythonStart",
    "direct_dependencies",
    "find_missing_imports",
    "find_node_entrypoint",
    "find_python_start",
    "iter_source_files",
    "locked_dependencies",
    "normalize_package",
    "pyproject_dependencies",
    "pyproject_is_installable",
    "uses_poetry_only",
]
