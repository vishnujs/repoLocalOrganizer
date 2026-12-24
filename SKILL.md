# SKILL.md — repoLocalOrganizer

## Skill: Repository Workspace Scanner

A Python CLI tool that scans a directory tree for Git repositories, analyzes their status, and produces human-readable or machine-readable reports.

---

## Quick Reference

```bash
# Scan current directory (default)
python repo_scanner.py

# Scan a specific path
python repo_scanner.py --path ~/projects

# Show only repos needing attention
python repo_scanner.py --dirty-only

# Include non-git directories
python repo_scanner.py --show-all

# Export JSON
python repo_scanner.py --json [--output report.json]

# Export Markdown
python repo_scanner.py --md [--output report.md]

# Pull all clean repos (batch sync)
python repo_scanner.py --pull-all

# Flag stale repos (no commits in N days)
python repo_scanner.py --stale-days 30

# Compact summary only
python repo_scanner.py --summary
```

---

## Commit tracker (`tracker.py`)

Reviews, commits and pushes from a local web page. Needs `git`, a logged-in `gh`,
and the `claude` CLI for drafted messages. No Python packages required.

```bash
python3 tracker.py --path ~/source          # open the review page
python3 tracker.py --path ~/source --check  # print what needs attention
python3 test_tracker.py                     # run the checks
```

- **Nothing happens without a click.** Agents may run `--check`, but must not commit or push through the page unless the user asks.
- **Only your repos.** It refuses to commit or push where any origin URL belongs to someone else.
- **Private by default.** New repos are created private. A public repo needs its box ticked for every push.
- **Scans twice.** Files are scanned before a commit, and all unpushed commits before a push (`lib/guard.py`). It looks for secrets, personal data, sensitive file names and files over 20 MB. It is pattern matching, so still read the diff.
- **Your own details.** Put phone numbers, addresses and similar in `~/.config/repo-tracker/personal.txt`, one `label = text` per line. That file stays on your computer.
- **Drafting sends the selected diff to Claude.** Flagged files are never sent.
- **Ignore** writes to `.git/info/exclude`, so private file names are not published in `.gitignore`.

---

## RepoStatus Enum

| Status | Meaning |
|---|---|
| `CLEAN` | Working tree clean, no uncommitted changes |
| `MODIFIED` | Files modified but not staged |
| `STAGED` | Changes staged for commit |
| `UNTRACKED` | New untracked files present |
| `DELETED` | Files deleted in working tree |
| `MIXED` | Combination of the above |
| `NO_REMOTE` | No remote configured (orphaned repo) |
| `AHEAD` | Local branch ahead of remote |
| `BEHIND` | Local branch behind remote |
| `DIVERGED` | Local and remote have diverged |
| `ERRORED` | Git command failed; repo state unknown |

---

## JSON Output Schema

```json
{
  "scan_time": "ISO-8601 timestamp",
  "root_path": "/absolute/path/to/scan/root",
  "total_repos": 25,
  "dirty_repos": 9,
  "no_remote_repos": 1,
  "stale_repos": 4,
  "repositories": [
    {
      "name": "repo-name",
      "path": "/absolute/path/to/repo",
      "is_git": true,
      "branch": "main",
      "last_commit_hash": "abc1234",
      "last_commit_message": "feat: add feature",
      "last_commit_date": "2026-05-01T12:00:00",
      "last_commit_author": "User Name",
      "remote_url": "https://github.com/user/repo.git",
      "status": "DIRTY",
      "uncommitted_count": 5,
      "untracked_count": 2,
      "ahead_count": 0,
      "behind_count": 0,
      "is_bare": false,
      "size_mb": 12.5
    }
  ]
}
```

---

## Design Decisions

- **Read-only default**: The scanner never modifies git state unless `--pull-all` is explicitly passed.
- **Depth limit**: Scans only 2 levels deep to avoid crawling `node_modules`, `.venv`, and other deeply nested non-repo directories.
- **Subprocess over GitPython**: Uses `git` CLI directly to avoid extra dependencies and ensure compatibility with any git version.
- **Graceful degradation**: If one repo errors during scan, the tool continues and reports the error in that repo's entry rather than crashing.

## Common Recipes

### Find all dirty repos and print their names only
```bash
python repo_scanner.py --json | jq -r '.repositories[] | select(.status == "DIRTY") | .name'
```

### Generate a weekly stale-repo report
```bash
python repo_scanner.py --stale-days 7 --md --output weekly.md
```

### Count repos by status
```bash
python repo_scanner.py --json | jq '.repositories | group_by(.status) | map({status: .[0].status, count: length})'
```

### Check if any repo is ahead of remote (needs push)
```bash
python repo_scanner.py --json | jq '.repositories[] | select(.ahead_count > 0) | .name'
```

---

## File Locations

| File | Purpose |
|---|---|
| `repoLocalOrganizer/repo_scanner.py` | CLI entrypoint |
| `repoLocalOrganizer/lib/git_analyzer.py` | Git parsing logic |
| `repoLocalOrganizer/lib/reporter.py` | Output formatters |
| `repoLocalOrganizer/lib/utils.py` | Helper functions |
| `repoLocalOrganizer/requirements.txt` | Python dependencies |

---

## Dependencies

- `rich` (PyPI) — console tables and colors
- `git` (system) — required on PATH

No API keys, no cloud services, no write permissions needed for basic scanning.
