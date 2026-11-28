"""Python AST route extractor, normalizer, and feature walker for FastAPI/Flask."""

from __future__ import annotations

import ast
import copy
import hashlib
from pathlib import Path
from typing import Literal

from cloudforge.contracts.models import FeatureTrace, RouteRecord

_HTTP_METHODS = {"get", "post", "put", "delete", "patch", "options", "head"}
_CRYPTO_LIGHT = {"sha256", "sha512", "sha1", "md5", "blake2b", "blake2s", "hmac"}
_CRYPTO_KDF = {"pbkdf2_hmac", "scrypt", "hashpw", "checkpw"}
_SERIALIZATION_FUNCS = {"dumps", "dump", "model_dump", "model_dump_json", "dict", "json"}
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


def _extract_call_name(call: ast.Call) -> str | None:
    if isinstance(call.func, ast.Name):
        return call.func.id
    if isinstance(call.func, ast.Attribute):
        return call.func.attr
    return None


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
    return sorted(keys)


def _walk_function_features(
    fn_node: ast.FunctionDef | ast.AsyncFunctionDef,
    local_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef],
    visited: set[str],
) -> tuple[float, int, int, int, int, int, int]:
    """Return (loop_w, crypto, serial, alloc, reads, orm, max_call_depth)."""
    loop_w = 0.0
    crypto = 0
    serial = 0
    alloc = 0
    reads = 0
    orm = 0
    max_depth = 0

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
            if cname and cname in local_funcs and cname not in visited:
                visited.add(cname)
                sub = _walk_function_features(local_funcs[cname], local_funcs, visited)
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


def _detect_framework(tree: ast.Module) -> Literal["fastapi", "flask"]:
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module and "flask" in node.module.lower():
            return "flask"
        if isinstance(node, ast.Import):
            for alias in node.names:
                if "flask" in alias.name.lower():
                    return "flask"
    return "fastapi"


def analyze_python_file(file_path: Path, root: Path) -> list[RouteRecord]:
    """Extract FastAPI/Flask route records from a Python source file."""
    from cloudforge.ast_intel.scorer import compute_static_scores

    source = file_path.read_text(encoding="utf-8")
    tree = ast.parse(source)
    framework = _detect_framework(tree)
    env_keys = _extract_env_keys(tree)

    local_funcs: dict[str, ast.FunctionDef | ast.AsyncFunctionDef] = {
        node.name: node
        for node in tree.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
    }

    routes: list[RouteRecord] = []
    rel_path = str(file_path.relative_to(root)).replace("\\", "/")

    for node in tree.body:
        if not isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        for dec in node.decorator_list:
            if not isinstance(dec, ast.Call) or not isinstance(dec.func, ast.Attribute):
                continue
            attr = dec.func.attr.lower()
            if attr not in _HTTP_METHODS:
                continue
            if not dec.args or not isinstance(dec.args[0], ast.Constant):
                continue
            route_path = str(dec.args[0].value)
            method = attr.upper()

            feats = _walk_function_features(node, local_funcs, {node.name})
            trace = FeatureTrace(
                loop_depth_weights=feats[0],
                crypto_calls=feats[1],
                sync_serialization_calls=feats[2],
                collection_allocations=feats[3],
                file_buffer_reads=feats[4],
                orm_materializations=feats[5],
                call_graph_depth=feats[6],
            )
            cpu_score, mem_score, w_cpu, w_mem = compute_static_scores(trace)
            routes.append(
                RouteRecord(
                    route_id=f"{framework}:{method}:{route_path}",
                    framework=framework,
                    method=method,
                    path=route_path,
                    handler_name=node.name,
                    source_file=rel_path,
                    ast_hash=normalize_python_subtree(node),
                    env_keys=env_keys,
                    static_cpu_score=cpu_score,
                    static_mem_score=mem_score,
                    w_cpu_static=w_cpu,
                    w_mem_static=w_mem,
                    feature_trace=trace,
                )
            )
    return routes
