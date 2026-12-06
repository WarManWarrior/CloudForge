"""Commit-aware AST diff engine driving selective re-profiling (Q-11)."""

from __future__ import annotations

import io
import subprocess
import tarfile
import tempfile
from pathlib import Path

from cloudforge.ast_intel.scorer import analyze_repository_full
from cloudforge.contracts.models import AstDiffResult, RepositoryAnalysisResult, RouteDiffEntry


def diff_analyses(
    base: RepositoryAnalysisResult, target: RepositoryAnalysisResult
) -> AstDiffResult:
    """Compare two repository analyses and emit selective re-profiling targets."""
    base_routes = {r.route_id: r for r in base.routes}
    target_routes = {r.route_id: r for r in target.routes}

    entries: list[RouteDiffEntry] = []
    reprofile_ids: list[str] = []
    unchanged_ids: list[str] = []

    for rid in sorted(set(base_routes) | set(target_routes)):
        in_base = rid in base_routes
        in_target = rid in target_routes

        if not in_base and in_target:
            entries.append(
                RouteDiffEntry(
                    route_id=rid,
                    change_type="added",
                    new_hash=target_routes[rid].ast_hash,
                )
            )
            reprofile_ids.append(rid)
        elif in_base and not in_target:
            entries.append(
                RouteDiffEntry(
                    route_id=rid,
                    change_type="deleted",
                    old_hash=base_routes[rid].ast_hash,
                )
            )
        else:
            old_r = base_routes[rid]
            new_r = target_routes[rid]
            if old_r.adapter_version != new_r.adapter_version:
                entries.append(
                    RouteDiffEntry(
                        route_id=rid,
                        change_type="modified",
                        old_hash=old_r.ast_hash,
                        new_hash=new_r.ast_hash,
                        reason="adapter_version_changed",
                    )
                )
                reprofile_ids.append(rid)
                continue
            if old_r.ast_hash != new_r.ast_hash:
                entries.append(
                    RouteDiffEntry(
                        route_id=rid,
                        change_type="modified",
                        old_hash=old_r.ast_hash,
                        new_hash=new_r.ast_hash,
                    )
                )
                reprofile_ids.append(rid)
            else:
                changed_helpers: list[str] = []
                base_graph = set(base.route_call_graphs.get(rid, []))
                target_graph = set(target.route_call_graphs.get(rid, []))
                for sym_id in sorted(base_graph | target_graph):
                    b_h = base.helpers.get(sym_id)
                    t_h = target.helpers.get(sym_id)
                    if b_h is None or t_h is None or b_h.ast_hash != t_h.ast_hash:
                        changed_helpers.append(sym_id)

                if changed_helpers:
                    entries.append(
                        RouteDiffEntry(
                            route_id=rid,
                            change_type="downstream_changed",
                            old_hash=old_r.ast_hash,
                            new_hash=new_r.ast_hash,
                            changed_helpers=changed_helpers,
                        )
                    )
                    reprofile_ids.append(rid)
                else:
                    unchanged_ids.append(rid)

    version_changed = (
        base.analyzer_version != target.analyzer_version
        or base.scorer_version != target.scorer_version
    )
    if version_changed:
        legacy_ids = sorted(
            rid
            for rid, route in target_routes.items()
            if route.adapter_id in {"legacy", "0"}
        )
        reprofile_ids = sorted(set(reprofile_ids) | set(legacy_ids))
        unchanged_ids = [rid for rid in unchanged_ids if rid not in legacy_ids]
        entries_by_id = {entry.route_id: entry for entry in entries}
        for rid in legacy_ids:
            if rid in entries_by_id:
                index = entries.index(entries_by_id[rid])
                entries[index] = entries_by_id[rid].model_copy(
                    update={"reason": "version_changed"}
                )
            else:
                entries.append(
                    RouteDiffEntry(
                        route_id=rid,
                        change_type="modified",
                        old_hash=target_routes[rid].ast_hash,
                        new_hash=target_routes[rid].ast_hash,
                        reason="version_changed",
                    )
                )

    return AstDiffResult(
        base_commit=base.commit_sha,
        target_commit=target.commit_sha,
        base_analyzer_version=base.analyzer_version,
        target_analyzer_version=target.analyzer_version,
        base_scorer_version=base.scorer_version,
        target_scorer_version=target.scorer_version,
        version_changed=version_changed,
        entries=entries,
        reprofile_route_ids=reprofile_ids,
        unchanged_route_ids=unchanged_ids,
    )


def _extract_git_ref(repo_path: Path, ref: str, dest: Path) -> str:
    sha_proc = subprocess.run(
        ["git", "-C", str(repo_path), "rev-parse", ref],
        capture_output=True,
        text=True,
        check=True,
    )
    commit_sha = sha_proc.stdout.strip()
    archive_proc = subprocess.run(
        ["git", "-C", str(repo_path), "archive", "--format=tar", commit_sha],
        capture_output=True,
        check=True,
    )
    with tarfile.open(fileobj=io.BytesIO(archive_proc.stdout), mode="r:") as tf:
        tf.extractall(dest, filter="data")
    return commit_sha


def diff_git_commits(
    repo_path: Path,
    base_ref: str,
    target_ref: str,
    framework_hint: str | None = None,
) -> AstDiffResult:
    """Extract two Git refs via `git archive` and return their AST diff."""
    with (
        tempfile.TemporaryDirectory() as base_dir,
        tempfile.TemporaryDirectory() as target_dir,
    ):
        base_path = Path(base_dir)
        target_path = Path(target_dir)
        base_sha = _extract_git_ref(repo_path, base_ref, base_path)
        target_sha = _extract_git_ref(repo_path, target_ref, target_path)

        base_analysis = analyze_repository_full(
            base_path, commit_sha=base_sha, framework_hint=framework_hint
        )
        target_analysis = analyze_repository_full(
            target_path, commit_sha=target_sha, framework_hint=framework_hint
        )
        return diff_analyses(base_analysis, target_analysis)
