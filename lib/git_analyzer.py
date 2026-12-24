"""Git repository analysis: dataclass, scanner, and git command wrappers."""

from __future__ import annotations

import subprocess
from dataclasses import asdict, dataclass, field
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any

from .utils import format_size, get_dir_size_fast, parse_git_date, relative_time, SKIP_DIRS


class RepoStatus(str, Enum):
    CLEAN = "CLEAN"
    MODIFIED = "MODIFIED"
    STAGED = "STAGED"
    UNTRACKED = "UNTRACKED"
    DELETED = "DELETED"
    MIXED = "MIXED"
    NO_REMOTE = "NO_REMOTE"
    AHEAD = "AHEAD"
    BEHIND = "BEHIND"
    DIVERGED = "DIVERGED"
    ERRORED = "ERRORED"


@dataclass
class GitRepo:
    path: Path
    name: str = ""
    is_git: bool = True
    branch: str | None = None
    last_commit_hash: str | None = None
    last_commit_message: str | None = None
    last_commit_date: datetime | None = None
    last_commit_author: str | None = None
    remote_url: str | None = None
    status: RepoStatus = RepoStatus.CLEAN
    uncommitted_count: int = 0
    untracked_count: int = 0
    ahead_count: int = 0
    behind_count: int = 0
    is_bare: bool = False
    size_bytes: float = 0.0
    error: str | None = None

    def __post_init__(self) -> None:
        if not self.name:
            self.name = self.path.name

    def to_dict(self) -> dict[str, Any]:
        d = asdict(self)
        d["path"] = str(self.path)
        d["status"] = self.status.value
        d["last_commit_date"] = self.last_commit_date.isoformat() if self.last_commit_date else None
        d["last_commit_relative"] = relative_time(self.last_commit_date)
        d["size_human"] = format_size(self.size_bytes)
        return d


class GitAnalyzer:
    """Wraps git CLI commands to build GitRepo objects."""

    def __init__(self, path: Path):
        self.path = path.resolve()
        self.git_dir = self.path / ".git"

    def _run(self, *args: str, timeout: int = 10) -> str:
        result = subprocess.run(
            ["git", *args],
            cwd=str(self.path),
            capture_output=True,
            text=True,
            timeout=timeout,
        )
        if result.returncode != 0:
            raise subprocess.CalledProcessError(
                result.returncode, ["git", *args], output=result.stdout, stderr=result.stderr
            )
        return result.stdout.strip()

    def _run_optional(self, *args: str, timeout: int = 10) -> str | None:
        try:
            return self._run(*args, timeout=timeout)
        except (subprocess.CalledProcessError, subprocess.TimeoutExpired, FileNotFoundError):
            return None

    def analyze(self) -> GitRepo:
        repo = GitRepo(path=self.path, name=self.path.name)

        if not self.git_dir.exists():
            repo.is_git = False
            repo.status = RepoStatus.ERRORED
            repo.error = "Not a git repository"
            return repo

        try:
            # Branch
            repo.branch = self._run_optional("branch", "--show-current")
            if repo.branch is None:
                repo.branch = self._run_optional("rev-parse", "--abbrev-ref", "HEAD")

            # Bare check
            bare_out = self._run_optional("rev-parse", "--is-bare-repository")
            repo.is_bare = bare_out == "true"

            # Last commit
            log_fmt = "%H|%s|%ci|%an"
            log_out = self._run_optional("log", "-1", f"--format={log_fmt}")
            if log_out:
                parts = log_out.split("|", 3)
                if len(parts) == 4:
                    repo.last_commit_hash = parts[0][:7]
                    repo.last_commit_message = parts[1]
                    repo.last_commit_date = parse_git_date(parts[2])
                    repo.last_commit_author = parts[3]

            # Remote
            repo.remote_url = self._run_optional("remote", "get-url", "origin")
            if repo.remote_url is None:
                remotes = self._run_optional("remote")
                if remotes:
                    first = remotes.splitlines()[0].strip()
                    repo.remote_url = self._run_optional("remote", "get-url", first)

            # Status --porcelain
            status_out = self._run_optional("status", "--porcelain")
            modified = staged = deleted = untracked = 0
            if status_out is not None:
                for line in status_out.splitlines():
                    if not line:
                        continue
                    code = line[:2]
                    if code == "??":
                        untracked += 1
                    else:
                        if code[0] in ("M", "A", "R", "C"):
                            staged += 1
                        if code[1] in ("M", "A", "R", "C"):
                            modified += 1
                        if "D" in code:
                            deleted += 1

            repo.untracked_count = untracked
            repo.uncommitted_count = modified + staged + deleted + untracked

            # Determine base status from working tree
            has_changes = modified > 0 or staged > 0 or deleted > 0 or untracked > 0
            if has_changes:
                if modified and staged:
                    repo.status = RepoStatus.MIXED
                elif staged:
                    repo.status = RepoStatus.STAGED
                elif modified:
                    repo.status = RepoStatus.MODIFIED
                elif deleted:
                    repo.status = RepoStatus.DELETED
                elif untracked:
                    repo.status = RepoStatus.UNTRACKED
                else:
                    repo.status = RepoStatus.MIXED
            else:
                repo.status = RepoStatus.CLEAN

            # Ahead / behind (only if remote tracking branch exists)
            if repo.branch and not repo.is_bare:
                upstream = self._run_optional("rev-parse", "--abbrev-ref", "@{u}")
                if upstream:
                    ahead = self._run_optional("rev-list", "--count", "@{u}..HEAD")
                    behind = self._run_optional("rev-list", "--count", "HEAD..@{u}")
                    try:
                        repo.ahead_count = int(ahead) if ahead else 0
                        repo.behind_count = int(behind) if behind else 0
                    except ValueError:
                        repo.ahead_count = repo.behind_count = 0

                    if repo.status == RepoStatus.CLEAN:
                        if repo.ahead_count > 0 and repo.behind_count > 0:
                            repo.status = RepoStatus.DIVERGED
                        elif repo.ahead_count > 0:
                            repo.status = RepoStatus.AHEAD
                        elif repo.behind_count > 0:
                            repo.status = RepoStatus.BEHIND
                else:
                    if repo.status == RepoStatus.CLEAN:
                        repo.status = RepoStatus.NO_REMOTE

            # Size
            repo.size_bytes = get_dir_size_fast(self.path)

        except subprocess.CalledProcessError as exc:
            repo.status = RepoStatus.ERRORED
            repo.error = str(exc.stderr or exc.output or "Git command failed")
        except Exception as exc:
            repo.status = RepoStatus.ERRORED
            repo.error = str(exc)

        return repo


def scan_repositories(root: Path, max_depth: int = 2) -> list[GitRepo]:
    """Walk root and return analyzed GitRepo objects."""
    repos: list[GitRepo] = []
    seen_paths: set[Path] = set()

    if max_depth < 1:
        max_depth = 1

    for git_dir in root.rglob(".git"):
        # Respect depth limit relative to root
        try:
            depth = len(git_dir.relative_to(root).parts) - 1
        except ValueError:
            continue
        if depth > max_depth:
            continue

        # Skip if any parent part is in SKIP_DIRS (exclude .git itself)
        if any(part in SKIP_DIRS for part in git_dir.parent.parts):
            continue

        repo_path = git_dir.parent.resolve()
        if repo_path in seen_paths:
            continue
        seen_paths.add(repo_path)

        analyzer = GitAnalyzer(repo_path)
        repo = analyzer.analyze()
        # Use relative path from root as display name for nested repos
        try:
            rel = repo_path.relative_to(root.resolve())
            if len(rel.parts) > 1:
                repo.name = str(rel)
        except ValueError:
            pass
        repos.append(repo)

    # Sort by name for stable output
    repos.sort(key=lambda r: r.name.lower())
    return repos


def scan_all_directories(root: Path, max_depth: int = 2) -> tuple[list[GitRepo], list[Path]]:
    """Return (git_repos, non_git_dirs)."""
    git_repos = scan_repositories(root, max_depth)
    git_paths = {r.path.resolve() for r in git_repos}

    non_git: list[Path] = []
    try:
        for item in root.iterdir():
            if not item.is_dir():
                continue
            if item.name.startswith(".") and item.name not in (".github",):
                continue
            if item.name in SKIP_DIRS:
                continue
            resolved = item.resolve()
            if resolved not in git_paths:
                non_git.append(resolved)
    except PermissionError:
        pass

    non_git.sort(key=lambda p: p.name.lower())
    return git_repos, non_git
