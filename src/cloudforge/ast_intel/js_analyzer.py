"""Tree-sitter JS/TS route extractor, normalizer, and feature walker for Express.js."""

from __future__ import annotations

import hashlib
from pathlib import Path

import tree_sitter_javascript as ts_js
import tree_sitter_typescript as ts_ts
from tree_sitter import Language, Node, Parser

from cloudforge.contracts.models import FeatureTrace, RouteRecord

_JS_LANGUAGE = Language(ts_js.language())
_TS_LANGUAGE = Language(ts_ts.language_typescript())

_HTTP_METHODS = {"get", "post", "put", "delete", "patch", "options", "head"}
_LOOP_TYPES = {
    "for_statement",
    "for_in_statement",
    "while_statement",
    "do_statement",
}
_ITERATION_METHODS = {"map", "forEach", "reduce", "filter"}
_CRYPTO_KDF = {"pbkdf2Sync", "pbkdf2", "scryptSync", "scrypt", "hashSync", "compareSync"}
_CRYPTO_LIGHT = {"createHash", "createHmac"}
_SERIAL_METHODS = {"stringify"}
_ALLOC_CALLEES = {"alloc", "allocUnsafe", "from"}
_READ_CALLEES = {"readFileSync", "readFile", "read"}


def _parser_for_suffix(suffix: str) -> Parser:
    lang = _TS_LANGUAGE if suffix in {".ts", ".tsx"} else _JS_LANGUAGE
    return Parser(lang)


def _node_text(node: Node, source_bytes: bytes) -> str:
    return source_bytes[node.start_byte : node.end_byte].decode("utf-8", errors="replace")


def normalize_js_subtree(node: Node, source_bytes: bytes) -> str:
    """Return SHA-256 hex digest of a normalized JS/TS Tree-sitter subtree (Q-11)."""
    tokens: list[str] = []

    def walk(cur: Node) -> None:
        if cur.type == "comment":
            return
        if not cur.children:
            if cur.type in {"identifier", "shorthand_property_identifier"}:
                tokens.append(f"{cur.type}:_id")
            else:
                tokens.append(f"{cur.type}:{_node_text(cur, source_bytes)}")
            return
        tokens.append(f"({cur.type}")
        for child in cur.children:
            walk(child)
        tokens.append(")")

    walk(node)
    return hashlib.sha256(" ".join(tokens).encode("utf-8")).hexdigest()


def _extract_env_keys(root: Node, source_bytes: bytes) -> list[str]:
    keys: set[str] = set()

    def walk(cur: Node) -> None:
        if cur.type == "member_expression":
            text = _node_text(cur, source_bytes)
            if text.startswith("process.env."):
                keys.add(text.split("process.env.", 1)[1].split(".")[0])
        for child in cur.children:
            walk(child)

    walk(root)
    return sorted(keys)


def _collect_local_functions(root: Node, source_bytes: bytes) -> dict[str, Node]:
    funcs: dict[str, Node] = {}
    for child in root.children:
        if child.type == "function_declaration":
            name_node = child.child_by_field_name("name")
            if name_node is not None:
                funcs[_node_text(name_node, source_bytes)] = child
    return funcs


def _callee_name(call_node: Node, source_bytes: bytes) -> str | None:
    func = call_node.child_by_field_name("function")
    if func is None:
        return None
    if func.type == "identifier":
        return _node_text(func, source_bytes)
    if func.type == "member_expression":
        prop = func.child_by_field_name("property")
        if prop is not None:
            return _node_text(prop, source_bytes)
    return None


def _walk_js_features(
    node: Node,
    source_bytes: bytes,
    local_funcs: dict[str, Node],
    visited: set[str],
) -> tuple[float, int, int, int, int, int, int, int]:
    """Return (loop_w, crypto, serial, alloc, reads, orm, max_call_depth, zero_fill)."""
    loop_w = 0.0
    crypto = 0
    serial = 0
    alloc = 0
    reads = 0
    orm = 0
    max_depth = 0
    zero_fill = 0

    def visit(cur: Node, loop_depth: int) -> None:
        nonlocal loop_w, crypto, serial, alloc, reads, orm, max_depth, zero_fill
        is_loop = cur.type in _LOOP_TYPES
        if cur.type == "call_expression":
            cname = _callee_name(cur, source_bytes)
            if cname in _ITERATION_METHODS:
                is_loop = True
        next_depth = loop_depth + 1 if is_loop else loop_depth
        if is_loop:
            loop_w += float(2 ** (next_depth - 1))

        if cur.type in {"array", "object"} and cur.named_child_count > 0:
            alloc += 1

        if cur.type == "call_expression":
            cname = _callee_name(cur, source_bytes)
            if cname in _CRYPTO_KDF:
                crypto += 3
            elif cname in _CRYPTO_LIGHT:
                crypto += 1
            if cname in _SERIAL_METHODS:
                serial += 1
            if cname in _ALLOC_CALLEES:
                alloc += 1
                if cname == "alloc":
                    zero_fill += 1
            if cname in _READ_CALLEES:
                reads += 1
            if cname and cname in local_funcs and cname not in visited:
                visited.add(cname)
                sub = _walk_js_features(local_funcs[cname], source_bytes, local_funcs, visited)
                loop_w += sub[0]
                crypto += sub[1]
                serial += sub[2]
                alloc += sub[3]
                reads += sub[4]
                orm += sub[5]
                max_depth = max(max_depth, 1 + sub[6])
                zero_fill += sub[7]

        for child in cur.children:
            visit(child, next_depth)

    visit(node, 0)
    return loop_w, crypto, serial, alloc, reads, orm, max_depth, zero_fill


def analyze_express_file(file_path: Path, root: Path) -> list[RouteRecord]:
    """Extract Express.js route records from a JS/TS source file."""
    from cloudforge.ast_intel.scorer import compute_static_scores

    source_bytes = file_path.read_bytes()
    parser = _parser_for_suffix(file_path.suffix)
    tree = parser.parse(source_bytes)
    root_node = tree.root_node

    env_keys = _extract_env_keys(root_node, source_bytes)
    local_funcs = _collect_local_functions(root_node, source_bytes)
    rel_path = str(file_path.relative_to(root)).replace("\\", "/")
    routes: list[RouteRecord] = []

    def scan(cur: Node) -> None:
        if cur.type == "call_expression":
            func = cur.child_by_field_name("function")
            args = cur.child_by_field_name("arguments")
            if func is not None and func.type == "member_expression" and args is not None:
                prop = func.child_by_field_name("property")
                if prop is not None:
                    method_name = _node_text(prop, source_bytes).lower()
                    if method_name in _HTTP_METHODS and args.named_child_count >= 2:
                        first_arg = args.named_children[0]
                        if first_arg.type == "string":
                            route_path = _node_text(first_arg, source_bytes).strip("\"'`")
                            handler_node = args.named_children[-1]
                            feats = _walk_js_features(
                                handler_node, source_bytes, local_funcs, set()
                            )
                            trace = FeatureTrace(
                                loop_depth_weights=feats[0],
                                crypto_calls=feats[1],
                                sync_serialization_calls=feats[2],
                                collection_allocations=feats[3],
                                file_buffer_reads=feats[4],
                                orm_materializations=feats[5],
                                call_graph_depth=feats[6],
                                zero_fill_allocations=feats[7],
                            )
                            cpu_score, mem_score, w_cpu, w_mem = compute_static_scores(
                                trace, framework="express"
                            )
                            method_upper = method_name.upper()
                            slug = route_path.strip("/").replace("/", "_") or "root"
                            routes.append(
                                RouteRecord(
                                    route_id=f"express:{method_upper}:{route_path}",
                                    framework="express",
                                    method=method_upper,
                                    path=route_path,
                                    handler_name=f"{method_name}_{slug}",
                                    source_file=rel_path,
                                    ast_hash=normalize_js_subtree(handler_node, source_bytes),
                                    env_keys=env_keys,
                                    static_cpu_score=cpu_score,
                                    static_mem_score=mem_score,
                                    w_cpu_static=w_cpu,
                                    w_mem_static=w_mem,
                                    feature_trace=trace,
                                )
                            )
        for child in cur.children:
            scan(child)

    scan(root_node)
    return routes
