"""Output formatters: console table, JSON, Markdown."""

from __future__ import annotations

import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from rich.console import Console
from rich.table import Table

from .git_analyzer import GitRepo, RepoStatus
from .utils import format_size, relative_time


STATUS_ICONS = {
    RepoStatus.CLEAN: ("🟢", "green"),
    RepoStatus.MODIFIED: ("🔴", "red"),
    RepoStatus.STAGED: ("🔴", "red"),
    RepoStatus.UNTRACKED: ("🔴", "red"),
    RepoStatus.DELETED: ("🔴", "red"),
    RepoStatus.MIXED: ("🔴", "red"),
    RepoStatus.NO_REMOTE: ("🟡", "yellow"),
    RepoStatus.AHEAD: ("🔵", "blue"),
    RepoStatus.BEHIND: ("🔵", "blue"),
    RepoStatus.DIVERGED: ("🟣", "magenta"),
    RepoStatus.ERRORED: ("⚪", "white"),
}


class Reporter:
    def __init__(self, console: Console | None = None):
        self.console = console or Console()

    def _status_cell(self, repo: GitRepo) -> str:
        icon, color = STATUS_ICONS.get(repo.status, ("❓", "white"))
        parts = [repo.status.value]
        if repo.uncommitted_count > 0:
            parts.append(f"{repo.uncommitted_count} changed")
        if repo.untracked_count > 0 and repo.status not in (RepoStatus.UNTRACKED, RepoStatus.MIXED):
            parts.append(f"{repo.untracked_count} untracked")
        if repo.ahead_count > 0:
            parts.append(f"+{repo.ahead_count} ahead")
        if repo.behind_count > 0:
            parts.append(f"-{repo.behind_count} behind")
        detail = "\n".join(parts[1:]) if len(parts) > 1 else ""
        return icon, color, detail

    def console_report(
        self,
        repos: list[GitRepo],
        show_all: bool = False,
        non_git_dirs: list[Path] | None = None,
        stale_days: int | None = None,
    ) -> None:
        table = Table(title="Repository Status Report", show_lines=True)
        table.add_column("Repository", style="bold")
        table.add_column("Branch")
        table.add_column("Status", justify="center")
        table.add_column("Last Commit")
        table.add_column("Remote")
        table.add_column("Size", justify="right")

        for repo in repos:
            icon, color, detail = self._status_cell(repo)
            status_text = f"{icon} {repo.status.value}"
            if detail:
                status_text += f"\n[dim]{detail}[/dim]"

            last_commit = relative_time(repo.last_commit_date)
            if repo.last_commit_hash:
                last_commit = f"{repo.last_commit_hash} — {last_commit}"
            if repo.last_commit_message:
                msg = repo.last_commit_message[:40] + "..." if len(repo.last_commit_message) > 40 else repo.last_commit_message
                last_commit += f"\n[dim]{msg}[/dim]"

            remote = "✗ none" if not repo.remote_url else "✓ origin"
            if repo.remote_url and len(repo.remote_url) > 35:
                remote += f"\n[dim]{repo.remote_url[:32]}...[/dim]"
            elif repo.remote_url:
                remote += f"\n[dim]{repo.remote_url}[/dim]"

            size = format_size(repo.size_bytes)

            table.add_row(
                repo.name,
                repo.branch or "—",
                f"[{color}]{status_text}[/{color}]",
                last_commit,
                remote,
                size,
            )

        if show_all and non_git_dirs:
            for d in non_git_dirs:
                table.add_row(
                    d.name,
                    "—",
                    "[dim]not a repo[/dim]",
                    "—",
                    "—",
                    "—",
                )

        self.console.print(table)

    def summary_stats(
        self,
        repos: list[GitRepo],
        stale_days: int | None = None,
    ) -> None:
        total = len(repos)
        dirty = sum(1 for r in repos if r.status in {
            RepoStatus.MODIFIED, RepoStatus.STAGED, RepoStatus.UNTRACKED,
            RepoStatus.DELETED, RepoStatus.MIXED
        })
        no_remote = sum(1 for r in repos if r.status == RepoStatus.NO_REMOTE)
        clean = sum(1 for r in repos if r.status == RepoStatus.CLEAN)
        ahead = sum(1 for r in repos if r.status in {RepoStatus.AHEAD, RepoStatus.DIVERGED})
        behind = sum(1 for r in repos if r.status in {RepoStatus.BEHIND, RepoStatus.DIVERGED})
        errored = sum(1 for r in repos if r.status == RepoStatus.ERRORED)

        stale = 0
        if stale_days is not None:
            now = datetime.now(timezone.utc)
            stale = sum(
                1 for r in repos
                if r.last_commit_date and (now - r.last_commit_date).days > stale_days
            )

        parts = [
            f"[bold]{total}[/bold] repos scanned",
            f"[red]{dirty} dirty[/red]",
            f"[yellow]{no_remote} no remote[/yellow]",
            f"[green]{clean} clean[/green]",
        ]
        if ahead:
            parts.append(f"[blue]{ahead} ahead[/blue]")
        if behind:
            parts.append(f"[cyan]{behind} behind[/cyan]")
        if errored:
            parts.append(f"[white]{errored} errored[/white]")
        if stale:
            parts.append(f"[dim]{stale} stale (> {stale_days}d)[/dim]")

        self.console.print(" | ".join(parts))

    def json_report(self, repos: list[GitRepo], root_path: Path) -> str:
        now = datetime.now(timezone.utc)
        dirty = sum(1 for r in repos if r.status in {
            RepoStatus.MODIFIED, RepoStatus.STAGED, RepoStatus.UNTRACKED,
            RepoStatus.DELETED, RepoStatus.MIXED
        })
        no_remote = sum(1 for r in repos if r.status == RepoStatus.NO_REMOTE)
        stale = sum(
            1 for r in repos
            if r.last_commit_date and (now - r.last_commit_date).days > 30
        )
        data = {
            "scan_time": now.isoformat(),
            "root_path": str(root_path.resolve()),
            "total_repos": len(repos),
            "dirty_repos": dirty,
            "no_remote_repos": no_remote,
            "stale_repos": stale,
            "repositories": [r.to_dict() for r in repos],
        }
        return json.dumps(data, indent=2)

    def markdown_report(
        self,
        repos: list[GitRepo],
        root_path: Path,
        stale_days: int | None = None,
    ) -> str:
        now = datetime.now(timezone.utc)
        dirty = [r for r in repos if r.status in {
            RepoStatus.MODIFIED, RepoStatus.STAGED, RepoStatus.UNTRACKED,
            RepoStatus.DELETED, RepoStatus.MIXED
        }]
        clean = [r for r in repos if r.status == RepoStatus.CLEAN]
        no_remote = [r for r in repos if r.status == RepoStatus.NO_REMOTE]
        ahead = [r for r in repos if r.status in {RepoStatus.AHEAD, RepoStatus.DIVERGED}]
        behind = [r for r in repos if r.status in {RepoStatus.BEHIND, RepoStatus.DIVERGED}]
        errored = [r for r in repos if r.status == RepoStatus.ERRORED]
        stale = []
        if stale_days is not None:
            stale = [
                r for r in repos
                if r.last_commit_date and (now - r.last_commit_date).days > stale_days
            ]

        lines: list[str] = [
            "# Repository Status Report",
            "",
            f"**Scan root:** `{root_path.resolve()}`",
            f"**Generated:** {now.strftime('%Y-%m-%d %H:%M:%S UTC')}",
            "",
            "## Summary",
            "",
            f"- **Total repos:** {len(repos)}",
            f"- **Dirty:** {len(dirty)}",
            f"- **Clean:** {len(clean)}",
            f"- **No remote:** {len(no_remote)}",
            f"- **Ahead:** {len(ahead)}",
            f"- **Behind:** {len(behind)}",
        ]
        if stale_days is not None:
            lines.append(f"- **Stale (> {stale_days}d):** {len(stale)}")
        if errored:
            lines.append(f"- **Errored:** {len(errored)}")
        lines.append("")

        def _section(title: str, repo_list: list[GitRepo]) -> None:
            if not repo_list:
                return
            lines.append(f"## {title}")
            lines.append("")
            lines.append("| Repository | Branch | Status | Last Commit | Remote | Size |")
            lines.append("|---|---|---|---|---|---|")
            for r in repo_list:
                remote = r.remote_url or "—"
                if len(remote) > 40:
                    remote = remote[:37] + "..."
                commit = relative_time(r.last_commit_date)
                if r.last_commit_hash:
                    commit = f"`{r.last_commit_hash}` {commit}"
                msg = (r.last_commit_message or "")[:35]
                if r.last_commit_message and len(r.last_commit_message) > 35:
                    msg += "..."
                if msg:
                    commit += f"<br>_{msg}_"
                lines.append(
                    f"| {r.name} | {r.branch or '—'} | {r.status.value} | {commit} | {remote} | {format_size(r.size_bytes)} |"
                )
            lines.append("")

        _section("🔴 Dirty Repositories", dirty)
        _section("🟡 No Remote", no_remote)
        _section("🔵 Ahead of Remote", ahead)
        _section("🔵 Behind Remote", behind)
        if stale_days is not None:
            _section(f"⏳ Stale (>{stale_days} days)", stale)
        if errored:
            _section("⚪ Errored", errored)
        _section("🟢 Clean Repositories", clean)

        return "\n".join(lines)
