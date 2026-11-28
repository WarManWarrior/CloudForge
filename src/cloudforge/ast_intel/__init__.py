"""Static AST intelligence for FastAPI, Flask, and Express.js."""

from cloudforge.ast_intel.diff_engine import diff_analyses, diff_git_commits
from cloudforge.ast_intel.scorer import (
    analyze_repository,
    analyze_repository_full,
    compute_static_scores,
)

__all__ = [
    "analyze_repository",
    "analyze_repository_full",
    "compute_static_scores",
    "diff_analyses",
    "diff_git_commits",
]
