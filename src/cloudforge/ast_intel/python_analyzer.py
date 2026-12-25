"""Python AST route extractor, normalizer, and call-graph walker for FastAPI/Flask."""

from __future__ import annotations

import ast
import copy
import hashlib
import logging
from pathlib import Path
from typing import Literal

from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    FeatureTrace,
    HelperSubtreeRecord,
    RouteRecord,
)

MAX_CALL_GRAPH_DEPTH = 16
logger = logging.getLogger(__name__)

_HTTP_METHODS = {"get", "post", "put", "delete", "patch", "options", "head"}
_CRYPTO_LIGHT = {"sha256", "sha512", "sha1", "md5", "blake2b", "blake2s", "hmac"}
_CRYPTO_KDF = {"pbkdf2_hmac", "scrypt", "hashpw", "checkpw"}
_SERIALIZATION_FUNCS = {"dumps", "dump", "model_dump", "model_dump_json", "dict", "json", "jsonify"}
_ALLOC_FUNCS = {"bytearray", "bytes", "list", "dict", "set"}
_FILE_READ_FUNCS = {"open", "read", "readlines", "read_bytes", "read_text"}
_ORM_FUNCS = {"all", "fetchall", "fetchmany", "fetchone", "scalars", "execute"}


class _AstNormalizer(ast.NodeTransformer):
    """Strip docstrings and canonicalize local variable/argument names (Q-11)."""

    def __init__(self, local_names: set[str]) -> None:
        self._local_names = local_names

    def _strip_docstring(self, body: list[ast.stmt]) -> list[ast.stmt]:
        if (
            body
            and isinstance(body[0], ast.Expr)
            and isinstance(body[0].value, ast.Constant)
            and isinstance(body[0].value.value, str)
        ):
            return body[1:]
        return body

    def visit_FunctionDef(self, node: ast.FunctionDef) -> ast.AST:
        node = self.generic_visit(node)  # type: ignore[assignment]
        assert isinstance(node, ast.FunctionDef)
        node.body = self._strip_docstring(node.body)
        node.name = "_fn"
        return node

    def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> ast.AST:
        node = self.generic_visit(node)  # type: ignore[assignment]
        assert isinstance(node, ast.AsyncFunctionDef)
        node.body = self._strip_docstring(node.body)
        node.name = "_fn"
        return node

    def visit_arg(self, node: ast.arg) -> ast.AST:
        node.arg = "_arg"
        return node

    def visit_Name(self, node: ast.Name) -> ast.AST:
        if node.id in self._local_names or isinstance(node.ctx, (ast.Store, ast.Del)):
            node.id = "_v"
        return node


def _collect_local_names(node: ast.AST) -> set[str]:
    names: set[str] = set()
    for cur in ast.walk(node):
        if isinstance(cur, ast.arg):
            names.add(cur.arg)
        elif isinstance(cur, ast.Name) and isinstance(cur.ctx, (ast.Store, ast.Del)):
            names.add(cur.id)
    return names


def normalize_python_subtree(node: ast.AST) -> str:
    """Return SHA-256 hex digest of a normalized Python AST subtree."""
    cloned = copy.deepcopy(node)
    local_names = _collect_local_names(cloned)
    normalized = _AstNormalizer(local_names).visit(cloned)
    ast.fix_missing_locations(normalized)
    dumped = ast.dump(normalized, include_attributes=False)
    return hashlib.sha256(dumped.encode("utf-8")).hexdigest()


def _join_paths(prefix: str, path: str) -> str:
    p1 = prefix.strip("/")
    p2 = path.strip("/")
    joined = "/".join(part for part in (p1, p2) if part)
    return f"/{joined}" if joined else "/"


def _extract_call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


def _extract_call_target(call: ast.Call) -> tuple[str | None, str | None]:
    """Return (qualifier, name) for `fn()` or `mod.fn()`."""
    if isinstance(call.func, ast.Name):
        return None, call.func.id
    if isinstance(call.func, ast.Attribute) and isinstance(call.func.value, ast.Name):
        return call.func.value.id, call.func.attr
    return None, None


def _constant_str(node: ast.AST | None) -> str | None:
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _settings_keys(node: ast.ClassDef) -> set[str]:
    """Environment names read by a pydantic ``BaseSettings`` class."""

    prefix = ""
    fields: list[tuple[str, str | None]] = []
    for item in node.body:
        config = item.value if isinstance(item, ast.Assign) else None
        if isinstance(item, ast.ClassDef) and item.name == "Config":
            for line in item.body:
                if isinstance(line, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == "env_prefix" for t in line.targets
                ):
                    prefix = _constant_str(line.value) or ""
        elif isinstance(config, ast.Call) and _extract_call_name(config) in {
            "SettingsConfigDict",
            "ConfigDict",
        }:
            for keyword in config.keywords:
                if keyword.arg == "env_prefix":
                    prefix = _constant_str(keyword.value) or ""
        elif isinstance(item, ast.AnnAssign) and isinstance(item.target, ast.Name):
            alias = None
            if isinstance(item.value, ast.Call) and _extract_call_name(item.value) == "Field":
                for keyword in item.value.keywords:
                    if keyword.arg in {"alias", "validation_alias", "env"}:
                        alias = _constant_str(keyword.value)
            fields.append((item.target.id, alias))
    return {
        (alias or f"{prefix}{name}").upper()
        for name, alias in fields
        if name != "model_config" and not name.startswith("_")
    }


def _extract_env_keys(tree: ast.AST) -> list[str]:
    """Names read through ``os``, names imported from it, or pydantic settings."""

    environ = {"os.environ"}
    getenv = {"os.getenv"}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            for alias in node.names:
                if alias.name == "environ":
                    environ.add(alias.asname or alias.name)
                elif alias.name == "getenv":
                    getenv.add(alias.asname or alias.name)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == "os" and alias.asname:
                    environ.add(f"{alias.asname}.environ")
                    getenv.add(f"{alias.asname}.getenv")

    keys: set[str] = set()
    for node in ast.walk(tree):
        key: str | None = None
        if isinstance(node, ast.Call) and node.args:
            target = ast.unparse(node.func)
            owner, _, method = target.rpartition(".")
            if target in getenv or (
                owner in environ and method in {"get", "pop", "setdefault"}
            ):
                key = _constant_str(node.args[0])
        elif isinstance(node, ast.Subscript) and ast.unparse(node.value) in environ:
            key = _constant_str(node.slice)
        elif isinstance(node, ast.ClassDef) and any(
            ast.unparse(base).split(".")[-1] == "BaseSettings" for base in node.bases
        ):
            keys |= _settings_keys(node)
        if key:
            keys.add(key)
    return sorted(keys)


def _detect_framework(tree: ast.Module) -> Literal["fastapi", "flask"]:
    for node in ast.walk(tree):
        modules: list[str] = []
        if isinstance(node, ast.ImportFrom) and node.module and node.level == 0:
            modules = [node.module]
        elif isinstance(node, ast.Import):
            modules = [alias.name for alias in node.names]
        if any(module.split(".")[0].lower() == "flask" for module in modules):
            return "flask"
    return "fastapi"


def _module_name_for_file(file_path: Path, root: Path) -> str:
    rel = file_path.relative_to(root).with_suffix("")
    parts = list(rel.parts)
    if parts and parts[-1] == "__init__":
        parts = parts[:-1]
    return ".".join(parts)


class _PythonFileInfo:
    def __init__(self, rel_path: str, module_name: str, tree: ast.Module) -> None:
        self.rel_path = rel_path
        self.module_name = module_name
        self.tree = tree
        self.framework: Literal["fastapi", "flask"] = _detect_framework(tree)
        self.env_keys = _extract_env_keys(tree)
        self.funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {
            node.name: node
            for node in tree.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        # Map local alias -> (target_module_name, symbol_name_or_None)
        self.imports: dict[str, tuple[str, str | None]] = {}
        self._collect_imports()

    def _collect_imports(self) -> None:
        pkg_parts = self.module_name.split(".")[:-1]
        # App factories import their routers inside the function.
        for node in ast.walk(self.tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    local_name = alias.asname or alias.name.split(".")[0]
                    self.imports[local_name] = (alias.name, None)
            elif isinstance(node, ast.ImportFrom):
                mod = node.module or ""
                if node.level > 0:
                    up = node.level - 1
                    base = pkg_parts[: len(pkg_parts) - up] if up <= len(pkg_parts) else []
                    mod = ".".join([*base, *([mod] if mod else [])])
                for alias in node.names:
                    local_name = alias.asname or alias.name
                    self.imports[local_name] = (mod, alias.name)


RouterKey = tuple[str, str]


class _RouterGraph:
    """Which router is mounted where, across files, with every prefix applied."""

    def __init__(self, files: dict[str, _PythonFileInfo], infos: list[_PythonFileInfo]) -> None:
        self._files = files
        self._local: dict[RouterKey, str] = {}
        self._mounts: dict[RouterKey, list[tuple[RouterKey, str | None]]] = {}
        self._overrides: set[RouterKey] = set()
        for info in infos:
            self._read_routers(info)
        for info in infos:
            self._read_mounts(info)

    def prefixes(self, info: _PythonFileInfo, router: str) -> list[str]:
        """Every path prefix the router's routes are served under."""

        key = self._key(info, ast.Name(id=router)) or (info.module_name, router)
        return sorted(self._resolve(key, frozenset()))

    def text(self, info: _PythonFileInfo, node: ast.AST | None, depth: int = 0) -> str | None:
        """A string literal, or a module constant that holds one."""

        value = _constant_str(node)
        if value is not None or depth > 4:
            return value
        if isinstance(node, ast.JoinedStr):
            parts = [
                self.text(info, getattr(part, "value", None), depth + 1)
                if isinstance(part, ast.FormattedValue)
                else _constant_str(part)
                for part in node.values
            ]
            return None if None in parts else "".join(part or "" for part in parts)
        if isinstance(node, ast.BinOp) and isinstance(node.op, ast.Add):
            left = self.text(info, node.left, depth + 1)
            right = self.text(info, node.right, depth + 1)
            return None if left is None or right is None else left + right
        if isinstance(node, ast.Name):
            for item in info.tree.body:
                if isinstance(item, ast.Assign) and any(
                    isinstance(t, ast.Name) and t.id == node.id for t in item.targets
                ):
                    return self.text(info, item.value, depth + 1)
            module, symbol = info.imports.get(node.id, ("", None))
            source = self._files.get(module)
            if source is not None and symbol and source is not info:
                return self.text(source, ast.Name(id=symbol), depth + 1)
        return None

    def _read_routers(self, info: _PythonFileInfo) -> None:
        for node in ast.walk(info.tree):
            targets: list[ast.expr] = []
            if isinstance(node, ast.Assign):
                targets = node.targets
            elif isinstance(node, ast.AnnAssign):
                targets = [node.target]
            call = getattr(node, "value", None)
            if not targets or not isinstance(call, ast.Call):
                continue
            if _extract_call_name(call) not in {"APIRouter", "Blueprint"}:
                continue
            for keyword in call.keywords:
                if keyword.arg in {"prefix", "url_prefix"}:
                    prefix = self.text(info, keyword.value)
                    for target in targets:
                        if prefix and isinstance(target, ast.Name):
                            self._local[(info.module_name, target.id)] = prefix

    def _read_mounts(self, info: _PythonFileInfo) -> None:
        for node in ast.walk(info.tree):
            if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
                continue
            if node.func.attr not in {"include_router", "register_blueprint"} or not node.args:
                continue
            child = self._key(info, node.args[0])
            parent = self._key(info, node.func.value)
            if child is None or parent is None or child == parent:
                continue
            prefix = next(
                (
                    self.text(info, keyword.value)
                    for keyword in node.keywords
                    if keyword.arg in {"prefix", "url_prefix"}
                ),
                None,
            )
            if node.func.attr == "register_blueprint":
                # Flask replaces the blueprint's own url_prefix with this one.
                self._overrides.add(child)
            self._mounts.setdefault(child, []).append((parent, prefix))

    def _key(self, info: _PythonFileInfo, node: ast.AST, depth: int = 0) -> RouterKey | None:
        if depth > 6:
            return None
        if isinstance(node, ast.Name):
            if node.id not in info.imports:
                return info.module_name, node.id
            module, symbol = info.imports[node.id]
            source = self._files.get(module)
            if symbol is None:
                # The module itself was passed, so every router in it counts.
                return (source.module_name if source else module), "*"
            if source is None:
                return module, symbol
            if source is not info and symbol in source.imports:
                return self._key(source, ast.Name(id=symbol), depth + 1)
            return source.module_name, symbol
        if isinstance(node, ast.Attribute):
            parts = ast.unparse(node.value).split(".")
            module, symbol = info.imports.get(parts[0], (parts[0], None))
            if symbol is None and len(parts) > 1:
                name = ".".join(parts)
            else:
                name = ".".join([module, *([symbol] if symbol else []), *parts[1:]])
            source = self._files.get(name)
            if source is None:
                return None
            if source is not info and node.attr in source.imports:
                return self._key(source, ast.Name(id=node.attr), depth + 1)
            return source.module_name, node.attr
        return None

    def _resolve(self, key: RouterKey, seen: frozenset[RouterKey]) -> set[str]:
        local = self._local.get(key, "")
        mounted = key if key in self._mounts else (key[0], "*")
        if key in seen or mounted not in self._mounts:
            return {local}
        result: set[str] = set()
        for parent, prefix in self._mounts[mounted]:
            own = local
            if mounted in self._overrides and prefix is not None:
                own = ""
            for base in self._resolve(parent, seen | {key}):
                result.add(_join_prefixes(base, prefix or "", own))
        return result


def _join_prefixes(*parts: str) -> str:
    joined = "/".join(part.strip("/") for part in parts if part.strip("/"))
    return f"/{joined}" if joined else ""


def _route_declarations(
    info: _PythonFileInfo, graph: _RouterGraph
) -> list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str, str, list[str]]]:
    """Return ``(handler, router, path, methods)`` for decorators and direct calls."""

    found: list[tuple[ast.FunctionDef | ast.AsyncFunctionDef, str, str, list[str]]] = []
    functions = {
        node.name: node
        for node in ast.walk(info.tree)
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    def path_of(call: ast.Call) -> str | None:
        node = call.args[0] if call.args else None
        for keyword in call.keywords:
            if node is None and keyword.arg in {"path", "rule"}:
                node = keyword.value
        return graph.text(info, node)

    for node in ast.walk(info.tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                    continue
                methods = _extract_route_methods(dec, dec.func.attr.lower())
                path = path_of(dec) if methods else None
                if path is None or not (path == "" or path.startswith("/")):
                    continue
                router = dec.func.value.id if isinstance(dec.func.value, ast.Name) else ""
                found.append((node, router, path, methods))
        elif (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Attribute)
            and node.func.attr in {"add_api_route", "add_url_rule"}
        ):
            handler = next(
                (k.value for k in node.keywords if k.arg in {"endpoint", "view_func"}
                 and isinstance(k.value, ast.Name)),
                None,
            )
            position = 1 if node.func.attr == "add_api_route" else 2
            if handler is None and len(node.args) > position:
                handler = node.args[position]
            path = path_of(node)
            # Control endpoints under /internal/ aren't customer traffic to profile.
            if path is None or path.startswith("/internal/"):
                continue
            if not isinstance(handler, ast.Name) or handler.id not in functions:
                continue
            router = node.func.value.id if isinstance(node.func.value, ast.Name) else ""
            methods = _extract_route_methods(node, "route")
            found.append((functions[handler.id], router, path, methods))
    found.sort(key=lambda item: item[0].lineno)
    return found


def _extract_route_methods(dec: ast.Call, attr: str) -> list[str]:
    if attr in _HTTP_METHODS:
        return [attr.upper()]
    if attr in {"route", "api_route"}:
        for kw in dec.keywords:
            if kw.arg == "methods" and isinstance(kw.value, (ast.List, ast.Tuple, ast.Set)):
                methods = [
                    str(elt.value).upper()
                    for elt in kw.value.elts
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                ]
                if methods:
                    return methods
        return ["GET"]
    return []


def _walk_python_call_graph(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    file_info: _PythonFileInfo,
    files_by_module: dict[str, _PythonFileInfo],
    visited: set[str],
    depth: int,
    collected_helpers: dict[str, HelperSubtreeRecord],
    call_graph_ids: list[str],
) -> tuple[float, int, int, int, int, int, int]:
    """Walk handler/helper AST and intra-repo call graph safely."""
    loop_w = 0.0
    crypto = 0
    serial = 0
    alloc = 0
    reads = 0
    orm = 0
    max_depth = 0
    direct_callees: list[str] = []

    def resolve_helper(qual: str | None, cname: str | None) -> tuple[_PythonFileInfo, str] | None:
        if cname is None:
            return None
        if qual is None:
            if cname in file_info.funcs:
                return file_info, cname
            if cname in file_info.imports:
                mod_name, sym_name = file_info.imports[cname]
                target_file = files_by_module.get(mod_name)
                if target_file and sym_name and sym_name in target_file.funcs:
                    return target_file, sym_name
        else:
            if qual in file_info.imports:
                mod_name, _ = file_info.imports[qual]
                target_file = files_by_module.get(mod_name)
                if target_file and cname in target_file.funcs:
                    return target_file, cname
        return None

    def visit_node(node: ast.AST, loop_depth: int) -> None:
        nonlocal loop_w, crypto, serial, alloc, reads, orm, max_depth
        is_loop = isinstance(
            node,
            (
                ast.For,
                ast.AsyncFor,
                ast.While,
                ast.ListComp,
                ast.SetComp,
                ast.DictComp,
                ast.GeneratorExp,
            ),
        )
        next_depth = loop_depth + 1 if is_loop else loop_depth
        if is_loop:
            loop_w += float(2 ** (next_depth - 1))

        if isinstance(node, ast.List | ast.Dict | ast.Set):
            if len(node.elts if hasattr(node, "elts") else node.keys) > 0:
                alloc += 1

        if isinstance(node, ast.Call):
            cname = _extract_call_name(node)
            if cname in _CRYPTO_KDF:
                crypto += 3
            elif cname in _CRYPTO_LIGHT:
                crypto += 1
            if cname in _SERIALIZATION_FUNCS:
                serial += 1
            if cname in _ALLOC_FUNCS:
                alloc += 1
            if cname in _FILE_READ_FUNCS:
                reads += 1
            if cname in _ORM_FUNCS:
                orm += 1

            qual, target_name = _extract_call_target(node)
            resolved = resolve_helper(qual, target_name)
            if resolved is not None and depth < MAX_CALL_GRAPH_DEPTH:
                target_file, target_fn_name = resolved
                sym_id = f"{target_file.rel_path}:{target_fn_name}"
                if sym_id not in direct_callees:
                    direct_callees.append(sym_id)
                if sym_id not in call_graph_ids:
                    call_graph_ids.append(sym_id)
                if sym_id not in visited:
                    visited.add(sym_id)
                    target_fn = target_file.funcs[target_fn_name]
                    sub_callees: list[str] = []
                    sub = _walk_python_call_graph(
                        target_fn,
                        target_file,
                        files_by_module,
                        visited,
                        depth + 1,
                        collected_helpers,
                        sub_callees,
                    )
                    for sc in sub_callees:
                        if sc not in call_graph_ids:
                            call_graph_ids.append(sc)
                    if sym_id not in collected_helpers:
                        collected_helpers[sym_id] = HelperSubtreeRecord(
                            symbol_id=sym_id,
                            symbol_name=target_fn_name,
                            source_file=target_file.rel_path,
                            ast_hash=normalize_python_subtree(target_fn),
                            called_symbols=sub_callees,
                        )
                    loop_w += sub[0]
                    crypto += sub[1]
                    serial += sub[2]
                    alloc += sub[3]
                    reads += sub[4]
                    orm += sub[5]
                    max_depth = max(max_depth, 1 + sub[6])

        for child in ast.iter_child_nodes(node):
            visit_node(child, next_depth)

    for stmt in fn_node.body:
        visit_node(stmt, 0)

    return loop_w, crypto, serial, alloc, reads, orm, max_depth


def analyze_python_project(
    py_files: list[Path], root: Path
) -> tuple[list[RouteRecord], dict[str, HelperSubtreeRecord], dict[str, list[str]], list[str]]:
    """Analyze a collection of Python files with cross-file router/call-graph resolution."""
    from cloudforge.ast_intel.scorer import compute_static_scores

    file_infos: list[_PythonFileInfo] = []
    files_by_module: dict[str, _PythonFileInfo] = {}
    all_env_keys: set[str] = set()

    for fp in sorted(py_files):
        rel_path = str(fp.relative_to(root)).replace("\\", "/")
        try:
            source = fp.read_text(encoding="utf-8-sig", errors="replace").lstrip("\ufeff")
            tree = ast.parse(source, filename=rel_path)
        except (OSError, SyntaxError, ValueError) as exc:
            # One malformed or unreadable file must not fail the whole pipeline.
            logger.warning(
                "skipping unparseable Python source %s: %s",
                rel_path,
                type(exc).__name__,
            )
            continue
        mod_name = _module_name_for_file(fp, root)
        info = _PythonFileInfo(rel_path, mod_name, tree)
        file_infos.append(info)
        all_env_keys.update(info.env_keys)
        if mod_name:
            files_by_module[mod_name] = info

    # `src/shop/api.py` is imported as `shop.api` when src is the import root.
    for name, info in list(files_by_module.items()):
        shorter = name.partition(".")[2]
        if shorter:
            files_by_module.setdefault(shorter, info)
    graph = _RouterGraph(files_by_module, file_infos)

    routes: list[RouteRecord] = []
    helpers: dict[str, HelperSubtreeRecord] = {}
    route_call_graphs: dict[str, list[str]] = {}

    for info in file_infos:
        for node, router_var, raw_path, methods in _route_declarations(info, graph):
            for prefix in graph.prefixes(info, router_var):
                full_path = _join_paths(prefix, raw_path)

                handler_sym_id = f"{info.rel_path}:{node.name}"
                call_graph: list[str] = []
                feats = _walk_python_call_graph(
                    node,
                    info,
                    files_by_module,
                    {handler_sym_id},
                    0,
                    helpers,
                    call_graph,
                )
                trace = FeatureTrace(
                    loop_depth_weights=feats[0],
                    crypto_calls=feats[1],
                    sync_serialization_calls=feats[2],
                    collection_allocations=feats[3],
                    file_buffer_reads=feats[4],
                    orm_materializations=feats[5],
                    call_graph_depth=feats[6],
                )
                cpu_score, mem_score, w_cpu, w_mem = compute_static_scores(
                    trace, framework=info.framework
                )
                ast_hash = normalize_python_subtree(node)
                for method in methods:
                    rid = f"{info.framework}:{method}:{full_path}"
                    route_call_graphs[rid] = list(call_graph)
                    routes.append(
                        RouteRecord(
                            route_id=rid,
                            framework=info.framework,
                            method=method,
                            path=full_path,
                            handler_name=node.name,
                            source_file=info.rel_path,
                            ast_hash=ast_hash,
                            env_keys=info.env_keys,
                            static_cpu_score=cpu_score,
                            static_mem_score=mem_score,
                            w_cpu_static=w_cpu,
                            w_mem_static=w_mem,
                            feature_trace=trace,
                            analyzer_version=ANALYZER_VERSION,
                            scorer_version=SCORER_VERSION,
                        )
                    )
    return routes, helpers, route_call_graphs, sorted(all_env_keys)


def analyze_python_file(file_path: Path, root: Path) -> list[RouteRecord]:
    """Extract FastAPI/Flask route records from a single Python source file."""
    routes, _, _, _ = analyze_python_project([file_path], root)
    return routes
