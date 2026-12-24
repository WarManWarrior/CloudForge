"""Tree-sitter JS/TS route extractor, normalizer, and call-graph walker for Express.js."""

from __future__ import annotations

import hashlib
import logging
from pathlib import Path

import tree_sitter_javascript as ts_js
import tree_sitter_typescript as ts_ts
from tree_sitter import Language, Node, Parser

from cloudforge.contracts.models import (
    ANALYZER_VERSION,
    SCORER_VERSION,
    FeatureTrace,
    HelperSubtreeRecord,
    RouteRecord,
)

MAX_CALL_GRAPH_DEPTH = 16
logger = logging.getLogger(__name__)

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


def _join_paths(prefix: str, path: str) -> str:
    p1 = prefix.strip("/")
    p2 = path.strip("/")
    joined = "/".join(part for part in (p1, p2) if part)
    return f"/{joined}" if joined else "/"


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
        elif cur.type == "subscript_expression":
            obj = cur.child_by_field_name("object")
            idx = cur.child_by_field_name("index")
            if (
                obj is not None
                and idx is not None
                and _node_text(obj, source_bytes) == "process.env"
                and idx.type == "string"
            ):
                keys.add(_node_text(idx, source_bytes).strip("\"'`"))
        for child in cur.children:
            walk(child)

    walk(root)
    return sorted(keys)


def _collect_local_functions(root: Node, source_bytes: bytes) -> dict[str, Node]:
    funcs: dict[str, Node] = {}

    def walk(cur: Node) -> None:
        if cur.type == "function_declaration":
            name_node = cur.child_by_field_name("name")
            if name_node is not None:
                funcs[_node_text(name_node, source_bytes)] = cur
        elif cur.type == "variable_declarator":
            name_node = cur.child_by_field_name("name")
            val_node = cur.child_by_field_name("value")
            if (
                name_node is not None
                and val_node is not None
                and val_node.type in {"arrow_function", "function_expression", "function"}
            ):
                funcs[_node_text(name_node, source_bytes)] = val_node
        for child in cur.children:
            if cur.type in {
                "program",
                "export_statement",
                "lexical_declaration",
                "variable_declaration",
            }:
                walk(child)

    walk(root)
    return funcs


def _resolve_relative_module(
    current_file: Path, specifier: str, by_path: dict[Path, _JsFileInfo]
) -> _JsFileInfo | None:
    if not specifier.startswith("."):
        return None
    base = (current_file.parent / specifier).resolve()
    candidates = [
        base,
        base.with_suffix(".js"),
        base.with_suffix(".ts"),
        base / "index.js",
        base / "index.ts",
    ]
    for cand in candidates:
        if cand in by_path:
            return by_path[cand]
    return None


class _JsFileInfo:
    def __init__(
        self, file_path: Path, rel_path: str, source_bytes: bytes, root_node: Node
    ) -> None:
        self.file_path = file_path.resolve()
        self.rel_path = rel_path
        self.source_bytes = source_bytes
        self.root_node = root_node
        self.env_keys = _extract_env_keys(root_node, source_bytes)
        self.funcs = _collect_local_functions(root_node, source_bytes)
        # local_name -> (module_specifier, imported_symbol_or_None)
        self.imports: dict[str, tuple[str, str | None]] = {}
        self.mount_prefixes: list[tuple[str, str]] = []
        self._collect_imports_and_mounts()

    def _collect_imports_and_mounts(self) -> None:
        def walk(cur: Node) -> None:
            # CommonJS: const x = require("./mod") or const { a, b } = require("./mod")
            if cur.type == "variable_declarator":
                name_node = cur.child_by_field_name("name")
                val_node = cur.child_by_field_name("value")
                if (
                    name_node is not None
                    and val_node is not None
                    and val_node.type == "call_expression"
                ):
                    callee = _callee_name(val_node, self.source_bytes)
                    args = val_node.child_by_field_name("arguments")
                    if callee == "require" and args is not None and args.named_child_count >= 1:
                        spec = _node_text(args.named_children[0], self.source_bytes).strip("\"'`")
                        if name_node.type == "identifier":
                            self.imports[_node_text(name_node, self.source_bytes)] = (spec, None)
                        elif name_node.type == "object_pattern":
                            for child in name_node.named_children:
                                ident = _node_text(child, self.source_bytes).split(":")[-1].strip()
                                if ident:
                                    self.imports[ident] = (spec, ident)
            # ES import: import { a } from "./mod" or import mod from "./mod"
            elif cur.type == "import_statement":
                src_node = cur.child_by_field_name("source")
                if src_node is not None:
                    spec = _node_text(src_node, self.source_bytes).strip("\"'`")
                    for child in cur.children:
                        if child.type == "import_clause":
                            for ic in child.named_children:
                                if ic.type == "identifier":
                                    self.imports[_node_text(ic, self.source_bytes)] = (spec, None)
                                elif ic.type == "named_imports":
                                    for spec_node in ic.named_children:
                                        name_n = spec_node.child_by_field_name("name")
                                        alias_n = spec_node.child_by_field_name("alias")
                                        if name_n is not None:
                                            orig = _node_text(name_n, self.source_bytes)
                                            local = (
                                                _node_text(alias_n, self.source_bytes)
                                                if alias_n
                                                else orig
                                            )
                                            self.imports[local] = (spec, orig)
            # Express mount: app.use("/prefix", routerVar)
            elif cur.type == "call_expression":
                func = cur.child_by_field_name("function")
                args = cur.child_by_field_name("arguments")
                if func is not None and func.type == "member_expression" and args is not None:
                    prop = func.child_by_field_name("property")
                    if prop is not None and _node_text(prop, self.source_bytes) == "use":
                        if args.named_child_count >= 2:
                            arg0 = args.named_children[0]
                            arg1 = args.named_children[1]
                            if arg0.type == "string" and arg1.type == "identifier":
                                prefix = _node_text(arg0, self.source_bytes).strip("\"'`")
                                target = _node_text(arg1, self.source_bytes)
                                self.mount_prefixes.append((target, prefix))
            for child in cur.children:
                walk(child)

        walk(self.root_node)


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


def _callee_parts(call_node: Node, source_bytes: bytes) -> tuple[str | None, str | None]:
    func = call_node.child_by_field_name("function")
    if func is None:
        return None, None
    if func.type == "identifier":
        return None, _node_text(func, source_bytes)
    if func.type == "member_expression":
        obj = func.child_by_field_name("object")
        prop = func.child_by_field_name("property")
        if obj is not None and obj.type == "identifier" and prop is not None:
            return _node_text(obj, source_bytes), _node_text(prop, source_bytes)
    return None, None


def _walk_js_call_graph(
    node: Node,
    file_info: _JsFileInfo,
    by_path: dict[Path, _JsFileInfo],
    visited: set[str],
    depth: int,
    collected_helpers: dict[str, HelperSubtreeRecord],
    call_graph_ids: list[str],
) -> tuple[float, int, int, int, int, int, int, int]:
    """Walk JS/TS handler and local/imported helper call graph safely."""
    loop_w = 0.0
    crypto = 0
    serial = 0
    alloc = 0
    reads = 0
    orm = 0
    max_depth = 0
    zero_fill = 0

    def resolve_helper(qual: str | None, cname: str | None) -> tuple[_JsFileInfo, str] | None:
        if cname is None:
            return None
        if qual is None:
            if cname in file_info.funcs:
                return file_info, cname
            if cname in file_info.imports:
                spec, sym = file_info.imports[cname]
                target = _resolve_relative_module(file_info.file_path, spec, by_path)
                if target is not None and sym and sym in target.funcs:
                    return target, sym
        else:
            if qual in file_info.imports:
                spec, _ = file_info.imports[qual]
                target = _resolve_relative_module(file_info.file_path, spec, by_path)
                if target is not None and cname in target.funcs:
                    return target, cname
        return None

    def visit(cur: Node, loop_depth: int) -> None:
        nonlocal loop_w, crypto, serial, alloc, reads, orm, max_depth, zero_fill
        is_loop = cur.type in _LOOP_TYPES
        if cur.type == "call_expression":
            cname = _callee_name(cur, file_info.source_bytes)
            if cname in _ITERATION_METHODS:
                is_loop = True
        next_depth = loop_depth + 1 if is_loop else loop_depth
        if is_loop:
            loop_w += float(2 ** (next_depth - 1))

        if cur.type in {"array", "object"} and cur.named_child_count > 0:
            alloc += 1

        if cur.type == "call_expression":
            cname = _callee_name(cur, file_info.source_bytes)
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

            qual, target_name = _callee_parts(cur, file_info.source_bytes)
            resolved = resolve_helper(qual, target_name)
            if resolved is not None and depth < MAX_CALL_GRAPH_DEPTH:
                target_file, target_fn_name = resolved
                sym_id = f"{target_file.rel_path}:{target_fn_name}"
                if sym_id not in call_graph_ids:
                    call_graph_ids.append(sym_id)
                if sym_id not in visited:
                    visited.add(sym_id)
                    target_fn = target_file.funcs[target_fn_name]
                    sub_callees: list[str] = []
                    sub = _walk_js_call_graph(
                        target_fn,
                        target_file,
                        by_path,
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
                            ast_hash=normalize_js_subtree(target_fn, target_file.source_bytes),
                            called_symbols=sub_callees,
                        )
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


def _resolve_handler_node(
    arg_node: Node,
    info: _JsFileInfo,
    by_path: dict[Path, _JsFileInfo],
    helpers: dict[str, HelperSubtreeRecord],
    call_graph: list[str],
) -> tuple[Node, _JsFileInfo]:
    """Resolve inline handler or named/imported controller function."""
    if arg_node.type == "identifier":
        name = _node_text(arg_node, info.source_bytes)
        if name in info.funcs:
            sym_id = f"{info.rel_path}:{name}"
            call_graph.append(sym_id)
            helpers.setdefault(
                sym_id,
                HelperSubtreeRecord(
                    symbol_id=sym_id,
                    symbol_name=name,
                    source_file=info.rel_path,
                    ast_hash=normalize_js_subtree(info.funcs[name], info.source_bytes),
                ),
            )
            return info.funcs[name], info
        if name in info.imports:
            spec, sym = info.imports[name]
            target = _resolve_relative_module(info.file_path, spec, by_path)
            if target is not None and sym and sym in target.funcs:
                sym_id = f"{target.rel_path}:{sym}"
                call_graph.append(sym_id)
                helpers.setdefault(
                    sym_id,
                    HelperSubtreeRecord(
                        symbol_id=sym_id,
                        symbol_name=sym,
                        source_file=target.rel_path,
                        ast_hash=normalize_js_subtree(target.funcs[sym], target.source_bytes),
                    ),
                )
                return target.funcs[sym], target
    elif arg_node.type == "member_expression":
        obj = arg_node.child_by_field_name("object")
        prop = arg_node.child_by_field_name("property")
        if obj is not None and prop is not None and obj.type == "identifier":
            qual = _node_text(obj, info.source_bytes)
            cname = _node_text(prop, info.source_bytes)
            if qual in info.imports:
                spec, _ = info.imports[qual]
                target = _resolve_relative_module(info.file_path, spec, by_path)
                if target is not None and cname in target.funcs:
                    sym_id = f"{target.rel_path}:{cname}"
                    call_graph.append(sym_id)
                    helpers.setdefault(
                        sym_id,
                        HelperSubtreeRecord(
                            symbol_id=sym_id,
                            symbol_name=cname,
                            source_file=target.rel_path,
                            ast_hash=normalize_js_subtree(
                                target.funcs[cname], target.source_bytes
                            ),
                        ),
                    )
                    return target.funcs[cname], target
    return arg_node, info


def _find_chained_route_path(obj: Node | None, source_bytes: bytes) -> str | None:
    """Walk chained calls like `router.route('/path').get(...).post(...)`."""
    cur = obj
    while cur is not None and cur.type == "call_expression":
        callee = _callee_name(cur, source_bytes)
        args = cur.child_by_field_name("arguments")
        if (
            callee == "route"
            and args is not None
            and args.named_child_count >= 1
            and args.named_children[0].type == "string"
        ):
            return _node_text(args.named_children[0], source_bytes).strip("\"'`")
        func = cur.child_by_field_name("function")
        if func is not None and func.type == "member_expression":
            cur = func.child_by_field_name("object")
        else:
            break
    return None


def analyze_express_project(
    js_files: list[Path], root: Path
) -> tuple[list[RouteRecord], dict[str, HelperSubtreeRecord], dict[str, list[str]], list[str]]:
    """Analyze a collection of JS/TS files with Express router mounts and call graphs."""
    from cloudforge.ast_intel.scorer import compute_static_scores

    file_infos: list[_JsFileInfo] = []
    by_path: dict[Path, _JsFileInfo] = {}
    all_env_keys: set[str] = set()

    for fp in sorted(js_files):
        rel_path = str(fp.relative_to(root)).replace("\\", "/")
        try:
            source_bytes = fp.read_text(
                encoding="utf-8-sig", errors="replace"
            ).encode("utf-8")
            tree = _parser_for_suffix(fp.suffix).parse(source_bytes)
        except (OSError, ValueError) as exc:
            logger.warning(
                "skipping unreadable JS/TS source %s: %s",
                rel_path,
                type(exc).__name__,
            )
            continue
        info = _JsFileInfo(fp, rel_path, source_bytes, tree.root_node)
        file_infos.append(info)
        by_path[info.file_path] = info
        all_env_keys.update(info.env_keys)

    mount_prefixes_by_file: dict[Path, str] = {}
    for info in file_infos:
        for target_var, prefix in info.mount_prefixes:
            if target_var in info.imports:
                spec, _ = info.imports[target_var]
                target_file = _resolve_relative_module(info.file_path, spec, by_path)
                if target_file is not None:
                    mount_prefixes_by_file[target_file.file_path] = prefix

    routes: list[RouteRecord] = []
    helpers: dict[str, HelperSubtreeRecord] = {}
    route_call_graphs: dict[str, list[str]] = {}

    for info in file_infos:
        file_prefix = mount_prefixes_by_file.get(info.file_path, "")

        def scan(cur: Node, current_info: _JsFileInfo = info, prefix: str = file_prefix) -> None:
            if cur.type == "call_expression":
                func = cur.child_by_field_name("function")
                args = cur.child_by_field_name("arguments")
                if func is not None and func.type == "member_expression" and args is not None:
                    prop = func.child_by_field_name("property")
                    obj = func.child_by_field_name("object")
                    if prop is not None:
                        method_name = _node_text(prop, current_info.source_bytes).lower()
                        raw_path: str | None = None
                        if (
                            method_name in _HTTP_METHODS
                            and args.named_child_count >= 2
                            and args.named_children[0].type == "string"
                        ):
                            raw_path = _node_text(
                                args.named_children[0], current_info.source_bytes
                            ).strip("\"'`")
                        elif (
                            method_name in _HTTP_METHODS
                            and args.named_child_count >= 1
                            and obj is not None
                            and obj.type == "call_expression"
                        ):
                            raw_path = _find_chained_route_path(obj, current_info.source_bytes)

                        if raw_path is not None:
                            full_path = _join_paths(prefix, raw_path)
                            call_graph: list[str] = []
                            handler_node, handler_info = _resolve_handler_node(
                                args.named_children[-1],
                                current_info,
                                by_path,
                                helpers,
                                call_graph,
                            )
                            feats = _walk_js_call_graph(
                                handler_node,
                                handler_info,
                                by_path,
                                set(call_graph),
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
                                zero_fill_allocations=feats[7],
                            )
                            cpu_score, mem_score, w_cpu, w_mem = compute_static_scores(
                                trace, framework="express"
                            )
                            method_upper = method_name.upper()
                            slug = full_path.strip("/").replace("/", "_") or "root"
                            rid = f"express:{method_upper}:{full_path}"
                            route_call_graphs[rid] = list(call_graph)
                            routes.append(
                                RouteRecord(
                                    route_id=rid,
                                    framework="express",
                                    method=method_upper,
                                    path=full_path,
                                    handler_name=f"{method_name}_{slug}",
                                    source_file=current_info.rel_path,
                                    ast_hash=normalize_js_subtree(
                                        handler_node, handler_info.source_bytes
                                    ),
                                    env_keys=current_info.env_keys,
                                    static_cpu_score=cpu_score,
                                    static_mem_score=mem_score,
                                    w_cpu_static=w_cpu,
                                    w_mem_static=w_mem,
                                    feature_trace=trace,
                                    analyzer_version=ANALYZER_VERSION,
                                    scorer_version=SCORER_VERSION,
                                )
                            )
            for child in cur.children:
                scan(child, current_info, prefix)

        scan(info.root_node)
    return routes, helpers, route_call_graphs, sorted(all_env_keys)


def analyze_express_file(file_path: Path, root: Path) -> list[RouteRecord]:
    """Extract Express.js route records from a single JS/TS source file."""
    routes, _, _, _ = analyze_express_project([file_path], root)
    return routes
