"""High-confidence repository secret scanner for CI.

Scans tracked files (and optionally full Git history) for private keys, cloud
provider tokens, and generic credential assignments. Values are always redacted.

Usage:
    python scripts/secret_scan.py
    python scripts/secret_scan.py --history
"""

from __future__ import annotations

import argparse
import math
import re
import subprocess
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

SENSITIVE_PATH = re.compile(
    r"(^|/)(?:\.env(?:$|\.(?!example$)[^/]*)|id_rsa|id_dsa|id_ecdsa|id_ed25519|"
    r"[^/]+\.(?:pem|key|p12|pfx|jks|db|sqlite3))$",
    re.IGNORECASE,
)

PATTERNS = [
    ("private_key", re.compile(r"-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----")),
    ("aws_access_key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github_token", re.compile(
        r"\b(?:gh[pousr]_[A-Za-z0-9]{36,}|github_pat_[A-Za-z0-9_]{50,})\b"
    )),
    ("slack_token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("google_api_key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("openai_key", re.compile(r"\bsk-(?:proj-)?[A-Za-z0-9_-]{24,}\b")),
    ("anthropic_key", re.compile(r"\bsk-ant-[A-Za-z0-9_-]{24,}\b")),
    ("db_url_credentials", re.compile(r"(?i)\b(?:postgres|postgresql|mysql|mongodb|redis)://[^:\s]+:[^@\s]+@")),
]

GENERIC_ASSIGNMENT = re.compile(
    r"""(?i)['"]?(?:api[_-]?key|secret|token|password|passwd|pwd|private[_-]?key|access[_-]?key)['"]?\s*[:=]\s*['"]([^'"]{16,})['"]"""
)

PLACEHOLDERS = (
    "example", "placeholder", "changeme", "change-me", "replace", "your_", "your-",
    "dummy", "test", "xxx", "redacted", "not-a-secret", "sample", "fake", "local-dev",
    "gateb-local-dev-token", "<", ">",
)

SKIP_PARTS = {
    ".git",
    ".agents",
    ".taste-skill",
    ".claude",
    ".cursor",
    ".codex",
    ".gemini",
    "artifacts",
    "docs",
    "corpus",
    "corpus_holdout",
    "build",
    "dist",
    "node_modules",
    "frontend/dist",
    "__pycache__",
}
SKIP_SUFFIXES = {".png", ".jpg", ".jpeg", ".gif", ".docx", ".pdf", ".zip", ".whl", ".lock"}
SKIP_FILES = {"skills-lock.json"}


def entropy(value: str) -> float:
    if not value:
        return 0.0
    counts = Counter(value)
    n = len(value)
    return -sum((count / n) * math.log2(count / n) for count in counts.values())


def redact(value: str) -> str:
    value = value.strip()
    return "***" if len(value) <= 8 else value[:4] + "…" + value[-4:]


def tracked_files() -> list[Path]:
    proc = subprocess.run(
        ["git", "ls-files", "--cached", "--others", "--exclude-standard"],
        cwd=ROOT,
        capture_output=True,
        text=True,
        check=True,
    )
    return [ROOT / line for line in proc.stdout.splitlines() if line]


def should_skip(path: Path) -> bool:
    rel = path.relative_to(ROOT)
    if any(part in SKIP_PARTS for part in rel.parts):
        return True
    if path.name in SKIP_FILES:
        return True
    return path.suffix.lower() in SKIP_SUFFIXES


def scan_file(path: Path) -> list[tuple[str, int, str]]:
    findings: list[tuple[str, int, str]] = []
    rel = path.relative_to(ROOT)
    if SENSITIVE_PATH.search(rel.as_posix()):
        findings.append(("sensitive_file", 0, rel.as_posix()))
    try:
        text = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return findings
    for line_no, line in enumerate(text.splitlines(), start=1):
        for name, pattern in PATTERNS:
            for match in pattern.finditer(line):
                findings.append((name, line_no, redact(match.group(0))))
        if "tests" in rel.parts:
            continue
        for match in GENERIC_ASSIGNMENT.finditer(line):
            value = match.group(1)
            lower = value.lower()
            if "${" in value or "?set " in value:
                continue
            if any(token in lower for token in PLACEHOLDERS):
                continue
            if entropy(value) >= 3.5:
                findings.append(("generic_secret", line_no, redact(value)))
    return findings


def scan_history() -> list[tuple[str, str, int, str]]:
    proc = subprocess.run(
        [
            "git",
            "log",
            "-p",
            "--all",
            "--full-history",
            "--no-color",
            "--no-ext-diff",
            "--unified=0",
        ],
        cwd=ROOT,
        capture_output=True,
        text=True,
        errors="replace",
        check=True,
    )
    findings: list[tuple[str, str, int, str]] = []
    commit = ""
    path = ""
    line_no = 0
    for raw in proc.stdout.splitlines():
        if raw.startswith("commit "):
            commit = raw.split()[1][:12]
            path = ""
            line_no = 0
        elif raw.startswith("diff --git "):
            match = re.search(r" b/(.+)$", raw)
            path = match.group(1) if match else ""
            line_no = 0
        elif raw.startswith("@@"):
            match = re.search(r"\+(\d+)", raw)
            line_no = int(match.group(1)) if match else 0
        elif raw.startswith("+") and not raw.startswith("+++"):
            line = raw[1:]
            if SENSITIVE_PATH.search(path):
                findings.append(("sensitive_file", commit, line_no, path))
            for name, pattern in PATTERNS:
                for match in pattern.finditer(line):
                    findings.append((name, commit, line_no, redact(match.group(0))))
            line_no += 1
    return findings


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", action="store_true", help="also scan full Git history")
    args = parser.parse_args()

    current = []
    for path in tracked_files():
        if should_skip(path):
            continue
        current.extend((str(path.relative_to(ROOT)),) + finding for finding in scan_file(path))

    history = []
    if args.history:
        history = scan_history()

    for path, name, line_no, value in current:
        print(f"{name}: {path}:{line_no} {value}")
    for name, commit, _line_no, value in history:
        print(f"{name}: {commit} {value}")

    total = len(current) + len(history)
    suffix = " and history" if args.history else ""
    print(f"secret_scan: {total} finding(s) in tracked files{suffix}")
    return 1 if total else 0


if __name__ == "__main__":
    raise SystemExit(main())
