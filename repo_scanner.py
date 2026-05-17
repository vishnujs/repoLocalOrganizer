"""Main CLI entrypoint for repository scanner."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from rich.console import Console

from lib.git_analyzer import scan_all_directories, scan_repositories, RepoStatus
from lib.reporter import Reporter


def do_pull_all(repos: list, console: Console) -> None:
    """Pull all clean repos that have a remote."""
    import subprocess
    pulled = 0
    skipped = 0
    failed = 0

    for repo in repos:
        if repo.status != RepoStatus.CLEAN:
            console.print(f"[dim]⏭  {repo.name}: skipped (not clean)[/dim]")
            skipped += 1
            continue
        if not repo.remote_url:
            console.print(f"[dim]⏭  {repo.name}: skipped (no remote)[/dim]")
            skipped += 1
            continue

        try:
            result = subprocess.run(
                ["git", "pull"],
                cwd=str(repo.path),
                capture_output=True,
                text=True,
                timeout=30,
            )
            if result.returncode == 0:
                console.print(f"[green]✓  {repo.name}: pulled[/green]")
                pulled += 1
            else:
                console.print(f"[red]✗  {repo.name}: pull failed — {result.stderr.strip() or result.stdout.strip()}[/red]")
                failed += 1
        except Exception as exc:
            console.print(f"[red]✗  {repo.name}: error — {exc}[/red]")
            failed += 1

    console.print(f"\n[bold]Summary:[/bold] {pulled} pulled | {skipped} skipped | {failed} failed")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Scan directories for Git repositories and report their status.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python repo_scanner.py                          # scan current directory
  python repo_scanner.py --dirty-only             # only show repos with changes
  python repo_scanner.py --json > report.json     # export JSON
  python repo_scanner.py --md --output report.md  # export Markdown
  python repo_scanner.py --pull-all               # pull all clean repos
  python repo_scanner.py --stale-days 14          # flag repos older than 14 days
        """,
    )
    parser.add_argument("--path", type=Path, default=Path.cwd(), help="Root directory to scan (default: current)")
    parser.add_argument("--max-depth", type=int, default=2, help="Maximum scan depth (default: 2)")
    parser.add_argument("--dirty-only", action="store_true", help="Show only repos with uncommitted changes")
    parser.add_argument("--show-all", action="store_true", help="Include non-git directories")
    parser.add_argument("--json", action="store_true", help="Output as JSON")
    parser.add_argument("--md", action="store_true", help="Output as Markdown")
    parser.add_argument("--output", type=Path, default=None, help="Write output to file instead of stdout")
    parser.add_argument("--pull-all", action="store_true", help="Pull all clean repos with remotes")
    parser.add_argument("--stale-days", type=int, default=None, help="Flag repos with last commit older than N days")
    parser.add_argument("--summary", action="store_true", help="Print compact summary only")

    args = parser.parse_args()
    console = Console()
    reporter = Reporter(console)

    root = args.path.expanduser().resolve()
    if not root.is_dir():
        console.print(f"[red]Error: {root} is not a directory[/red]")
        return 1

    if args.show_all:
        repos, non_git = scan_all_directories(root, args.max_depth)
    else:
        repos = scan_repositories(root, args.max_depth)
        non_git = []

    if args.dirty_only:
        repos = [r for r in repos if r.status in {
            RepoStatus.MODIFIED, RepoStatus.STAGED, RepoStatus.UNTRACKED,
            RepoStatus.DELETED, RepoStatus.MIXED
        }]

    if args.pull_all:
        do_pull_all(repos, console)
        return 0

    if args.summary:
        reporter.summary_stats(repos, stale_days=args.stale_days)
        return 0

    if args.json:
        output = reporter.json_report(repos, root)
        if args.output:
            args.output.write_text(output, encoding="utf-8")
            console.print(f"[green]JSON report written to {args.output}[/green]")
        else:
            print(output)
        return 0

    if args.md:
        output = reporter.markdown_report(repos, root, stale_days=args.stale_days)
        if args.output:
            args.output.write_text(output, encoding="utf-8")
            console.print(f"[green]Markdown report written to {args.output}[/green]")
        else:
            print(output)
        return 0

    # Default: console table
    reporter.console_report(repos, show_all=args.show_all, non_git_dirs=non_git, stale_days=args.stale_days)
    console.print()
    reporter.summary_stats(repos, stale_days=args.stale_days)
    return 0


if __name__ == "__main__":
    sys.exit(main())
