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


def _extract_env_keys(tree: ast.AST) -> list[str]:
    keys: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _extract_call_name(node)
            if name in {"getenv", "get"} and node.args:
                if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                    if isinstance(node.func, ast.Attribute) and (
                        (isinstance(node.func.value, ast.Name) and node.func.value.id == "os")
                        or (
                            isinstance(node.func.value, ast.Attribute)
                            and node.func.value.attr == "environ"
                        )
                    ):
                        keys.add(node.args[0].value)
        elif isinstance(node, ast.Subscript):
            if (
                isinstance(node.value, ast.Attribute)
                and isinstance(node.value.value, ast.Name)
                and node.value.value.id == "os"
                and node.value.attr == "environ"
                and isinstance(node.slice, ast.Constant)
                and isinstance(node.slice.value, str)
            ):
                keys.add(node.slice.value)
    return sorted(keys)


def _detect_framework(tree: ast.Module) -> Literal["fastapi", "flask"]:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and "flask" in node.module.lower():
            return "flask"
        if isinstance(node, ast.Import):
            for alias in node.names:
                if "flask" in alias.name.lower():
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
        for node in self.tree.body:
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


def _resolve_router_prefixes(tree: ast.Module) -> dict[str, str]:
    """Extract APIRouter(prefix=...) / Blueprint(..., url_prefix=...) variable prefixes."""
    prefixes: dict[str, str] = {}
    for node in tree.body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and isinstance(node.value, ast.Call):
                cname = _extract_call_name(node.value)
                if cname in {"APIRouter", "Blueprint"}:
                    for kw in node.value.keywords:
                        if kw.arg in {"prefix", "url_prefix"} and isinstance(
                            kw.value, ast.Constant
                        ):
                            prefixes[target.id] = str(kw.value.value)
    return prefixes


def _resolve_mount_prefixes(tree: ast.Module) -> dict[str, str]:
    """Extract include_router / register_blueprint prefixes."""
    mounts: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
            if node.func.attr in {"include_router", "register_blueprint"} and node.args:
                arg0 = node.args[0]
                if isinstance(arg0, ast.Name):
                    for kw in node.keywords:
                        if kw.arg in {"prefix", "url_prefix"} and isinstance(
                            kw.value, ast.Constant
                        ):
                            mounts[arg0.id] = str(kw.value.value)
    return mounts


def _extract_route_methods(dec: ast.Call, attr: str) -> list[str]:
    if attr in _HTTP_METHODS:
        return [attr.upper()]
    if attr == "route":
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
    mount_prefixes_by_mod: dict[str, str] = {}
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
        for var_name, prefix in _resolve_mount_prefixes(tree).items():
            if var_name in info.imports:
                imp_mod, _ = info.imports[var_name]
                mount_prefixes_by_mod[imp_mod] = prefix
            else:
                mount_prefixes_by_mod[f"{mod_name}:{var_name}"] = prefix

    routes: list[RouteRecord] = []
    helpers: dict[str, HelperSubtreeRecord] = {}
    route_call_graphs: dict[str, list[str]] = {}

    for info in file_infos:
        router_prefixes = _resolve_router_prefixes(info.tree)
        for node in info.tree.body:
            if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            for dec in node.decorator_list:
                if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                    continue
                attr = dec.func.attr.lower()
                methods = _extract_route_methods(dec, attr)
                if not methods:
                    continue
                if not dec.args or not isinstance(dec.args[0], ast.Constant):
                    continue

                raw_path = str(dec.args[0].value)
                router_var = dec.func.value.id if isinstance(dec.func.value, ast.Name) else ""
                local_prefix = router_prefixes.get(router_var, "")
                mount_prefix = (
                    mount_prefixes_by_mod.get(info.module_name, "")
                    or mount_prefixes_by_mod.get(f"{info.module_name}:{router_var}", "")
                )
                full_path = _join_paths(_join_paths(mount_prefix, local_prefix), raw_path)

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
