"""Pre-commit guard: secrets, personal data and oversized files.

scan_paths() checks files about to be committed; scan_commits() checks what
unpushed commits would publish. Findings never contain the matched value.
"""
import hashlib
import re
import subprocess
from pathlib import Path

MAX_BYTES = 20 * 1024 * 1024  # GitHub rejects 100 MB; 20 MB is already not source

CONTENT_RULES = {
    "private key": r"-----BEGIN (?:[A-Z]+ )*PRIVATE KEY-----\s+[A-Za-z0-9+/=]{20}",
    "AWS key": r"\bAKIA[0-9A-Z]{16}\b",
    "GitHub token": r"\bgh[pousr]_[A-Za-z0-9]{36}|\bgithub_pat_[A-Za-z0-9_]{50,}",
    "OpenAI/Anthropic key": r"\bsk-(?:ant-|proj-)[A-Za-z0-9_-]{24,}|\bsk-[A-Za-z0-9]{40,}\b",
    "Google key": r"\bAIza[0-9A-Za-z_-]{35}",
    "Slack token": r"\bxox[baprs]-\d{6,}-[0-9A-Za-z-]{10,}|hooks\.slack\.com/services/T[A-Z0-9]{6,}/",
    "Hugging Face token": r"\bhf_[A-Za-z0-9]{30,}",
    "Stripe live key": r"\b[sr]k_live_[A-Za-z0-9]{16,}",
    "Pinecone key": r"\bpcsk_[A-Za-z0-9_]{30,}",
    "Supabase/JWT token": r"\beyJ[A-Za-z0-9_-]{15,}\.eyJ[A-Za-z0-9_-]{15,}\.[A-Za-z0-9_-]{20,}",
    "SSN": r"\b(?!000|666|9)\d{3}-(?!00)\d{2}-(?!0000)\d{4}\b",
    "password in URL": r"://[^/\s:@{}$<>\"']+:[^/\s:@{}$<>\"']{6,}@[A-Za-z0-9.-]+\.[a-z]{2,}",
    "hardcoded password": r"(?i)\b(?:password|passwd|client_secret|api_?key)[\"']?\s*[:=]\s*[\"'](?![^\"']*(?:\$|\{|<|example|your|change|test|dummy|placeholder|xxx|secret|password))[^\"'\s]{8,}[\"']",
}
_COMPILED = {k: re.compile(v) for k, v in CONTENT_RULES.items()}

NAME_RULE = re.compile(
    r"(?i)(^|/)(\.env(\.(?!example|sample|template)[\w.-]+)?|credentials\.json|.*\.(pem|p12|jks|keystore|key)"
    r"|.*\.(db|sqlite3?|db-journal)|\.user-data/.*|cookies|login data|.*resume.*\.(pdf|docx?)"
    r"|.*(passport|i-?94|visa|i-?539|g-?28|i-?797|i-?20).*\.(pdf|png|jpe?g|docx?)|autofill\.yaml|local\.properties)$")


def personal_rules(extra_file: Path) -> dict[str, re.Pattern]:
    """Local-only literals (own phone, address...), one `label = text` per line."""
    rules = {}
    if extra_file.is_file():
        for line in extra_file.read_text().splitlines():
            if "=" in line and not line.startswith("#"):
                label, text = (p.strip() for p in line.split("=", 1))
                if text:
                    rules[f"personal: {label}"] = re.compile(re.escape(text), re.I)
    return rules


def _scan_text(text: str, rules) -> list[tuple[str, int]]:
    return [(name, text.count("\n", 0, m.start()) + 1)
            for name, rx in rules.items() if (m := rx.search(text))]


def _check(path: str, size: int, read, rules) -> list[dict]:
    """`id` ties a finding to this exact content, so accepting it once does not
    excuse a different secret added to the same file later."""
    hits = [("sensitive file name", 0)] if NAME_RULE.search(path) else []
    if size > MAX_BYTES:
        hits.append((f"large file ({size // 1048576} MB)", 0))
        digest = f"size:{size}"
    else:
        data = read()
        digest = hashlib.sha256(data).hexdigest()
        hits += _scan_text(data.decode("utf-8", "replace"), rules)
    return [{"path": path, "rule": rule, "line": line, "id": f"{digest}|{path}|{rule}"} for rule, line in hits]


def scan_paths(repo: Path, paths: list[str], extra_file: Path) -> list[dict]:
    rules = _COMPILED | personal_rules(extra_file)
    out = []
    for p in paths:
        f = repo / p
        if f.is_symlink() or not f.is_file():
            continue
        out += _check(p, f.stat().st_size, f.read_bytes, rules)
    return out


def _git(repo: Path, *args: str, stdin: bytes | None = None) -> bytes:
    return subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True, input=stdin).stdout


def scan_commits(repo: Path, extra_file: Path) -> list[dict]:
    """Every blob in commits no remote has yet, including files deleted later."""
    rules = _COMPILED | personal_rules(extra_file)
    listing = _git(repo, "rev-list", "--objects", "HEAD", "--not", "--remotes")
    objects = [line.partition(b" ") for line in listing.splitlines()]
    info = _git(repo, "cat-file", "--batch-check=%(objecttype) %(objectsize)",
                stdin=b"".join(sha + b"\n" for sha, _, _ in objects)).decode().splitlines()
    out = []
    for (sha, _, path), meta in zip(objects, info, strict=True):
        kind, size = meta.split()
        if kind == "blob":
            out += _check(path.decode("utf-8", "replace"), int(size),
                          lambda s=sha.decode(): _git(repo, "cat-file", "blob", s), rules)
    return out
