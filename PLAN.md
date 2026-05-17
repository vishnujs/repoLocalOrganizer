# repoLocalOrganizer — Implementation Plan

## Context

A Python CLI tool to scan the local workspace, discover all Git repositories, and report their status in a clean, actionable dashboard. It answers the question: *"What repos need attention right now?"*

Two core problems solved:
1. **Visibility**: Quickly see which of 25+ repos are clean, dirty, ahead, behind, or orphaned (no remote).
2. **Batch management**: Run status checks, pull updates, and identify stale repos from one command.

Unlike the earlier auto-commit design, this tool is **manual and read-only by default** — it reports so you decide what to do.

---

## File Structure

```
repoLocalOrganizer/
├── PLAN.md              # This plan — purpose, commands, design decisions
├── AGENTS.md            # How agents (Claude Code, scripts) should interact with this tool
├── SKILL.md             # Reusable skill definition for loading into agent contexts
├── repo_scanner.py      # Main CLI entrypoint (~150 lines)
├── requirements.txt     # rich
├── lib/
│   ├── __init__.py
│   ├── git_analyzer.py  # Git command wrappers & repo dataclass (~200 lines)
│   ├── reporter.py      # Console table, JSON, Markdown output (~120 lines)
│   └── utils.py         # Colors, size formatters, date helpers (~50 lines)
└── reports/             # Generated reports (gitignored)
```

---

## Commands

### `python repo_scanner.py`
Default scan of current directory (`os.getcwd()`), discover all `.git` folders up to depth 2, print rich console table.

### `python repo_scanner.py --path <dir>`
Scan a different root directory.

### `python repo_scanner.py --dirty-only`
Show only repositories with uncommitted changes (modified, untracked, deleted, staged).

### `python repo_scanner.py --show-all`
Include non-git directories in the report (flagged as `not_a_repo`).

### `python repo_scanner.py --json [--output report.json]`
Export machine-readable JSON. If `--output` omitted, prints to stdout.

### `python repo_scanner.py --md [--output report.md]`
Export Markdown report. Good for pasting into weekly reviews or project wikis.

### `python repo_scanner.py --pull-all`
Batch `git pull` every repo that is clean and has a remote. Skips dirty repos to avoid merge conflicts.

### `python repo_scanner.py --stale-days <N>`
Flag repos whose last commit is older than `N` days. Default: 30.

### `python repo_scanner.py --summary`
Print a compact summary line instead of the full table:
```
Summary: 25 repos scanned | 9 dirty | 1 no remote | 15 clean
```

---

## GitRepo Dataclass

```python
@dataclass
class GitRepo:
    path: Path              # Absolute path
    name: str               # Directory name
    is_git: bool            # True if .git exists
    branch: str | None      # Current branch
    last_commit_hash: str | None
    last_commit_message: str | None
    last_commit_date: datetime | None
    last_commit_author: str | None
    remote_url: str | None
    status: RepoStatus      # Enum: CLEAN, MODIFIED, UNTRACKED, DELETED, STAGED, MIXED, NO_REMOTE, AHEAD, BEHIND, DIVERGED
    uncommitted_count: int  # Total changed files
    untracked_count: int
    ahead_count: int        # Commits ahead of @{u}
    behind_count: int       # Commits behind @{u}
    is_bare: bool
    size_mb: float          # .git + working tree size
```

---

## Scanning Logic

1. Walk `root_path` with `pathlib.rglob("*/.git")`, respecting `max_depth=2`.
2. Skip ignored directories: `.git`, `node_modules`, `venv`, `.venv`, `__pycache__`, `.claude`, `.idea`, `.vscode`.
3. Per `.git` found:
   - `git rev-parse --show-toplevel` to get canonical path
   - `git branch --show-current`
   - `git log -1 --format="%H|%s|%ci|%an"`
   - `git remote get-url origin` (or first remote)
   - `git status --porcelain` → count `M`, `A`, `D`, `??`
   - `git rev-list --count HEAD..@{u}` and `@{u}..HEAD` (if tracking branch exists)
   - `du -sb .` for size
4. Aggregate into `List[GitRepo]` and hand to reporter.

---

## Reporter Outputs

### Console Table (Rich)
Color-coded by status:
- 🟢 `CLEAN` — green
- 🔴 `DIRTY` (modified/untracked/deleted/staged) — red
- 🟡 `NO_REMOTE` — yellow
- 🔵 `AHEAD` / `BEHIND` / `DIVERGED` — blue/cyan/magenta

Columns:
```
Repository | Branch | Status | Changes | Last Commit | Remote | Size
```

### JSON
```json
{
  "scan_time": "2026-05-08T10:00:00",
  "root_path": "/home/vishnu-j-s/vishnu/source",
  "total_repos": 25,
  "dirty_repos": 9,
  "no_remote_repos": 1,
  "stale_repos": 4,
  "repositories": [ { ... }, ... ]
}
```

### Markdown
Sectioned by status: Dirty, Clean, No Remote, Stale. Includes summary badge line at top.

---

## Error Handling

| Scenario | Recovery |
|---|---|
| `git` command fails inside a repo | Mark repo as `errored`, log stderr, continue scanning |
| No `.git` in a directory | Skip (or list as `not_a_repo` if `--show-all`) |
| Permission denied on directory | Log warning, skip |
| Broken git index | Catch `subprocess.CalledProcessError`, flag repo, continue |
| Missing remote for ahead/behind check | Set `ahead=behind=0`, set status to `NO_REMOTE` if clean |

---

## Dependencies

- `rich` — tables, colors, progress spinner during scan
- Standard library only otherwise: `pathlib`, `subprocess`, `argparse`, `json`, `dataclasses`, `datetime`, `enum`, `shutil`

---

## Verification

```bash
cd /home/vishnu-j-s/vishnu/source/repoLocalOrganizer

# Install deps
pip install -r requirements.txt

# Basic scan
python repo_scanner.py
# Expected: Rich table with all 25 repos, 9 marked dirty

# Dirty only
python repo_scanner.py --dirty-only
# Expected: Only 9 dirty repos shown

# JSON export
python repo_scanner.py --json > /tmp/repo-report.json
jq '.total_repos' /tmp/repo-report.json
# Expected: 25

# Markdown export
python repo_scanner.py --md > /tmp/repo-report.md
head -5 /tmp/repo-report.md

# Pull all clean repos
python repo_scanner.py --pull-all
# Expected: Pulls only repos with status CLEAN and valid remote

# Stale check
python repo_scanner.py --stale-days 14 --summary
# Expected: Summary line showing repos with last commit >14 days old
```

---

## Future Extensions (Phase 2+)

| Feature | Description |
|---|---|
| `--suggest-commits` | AI-generated commit messages for dirty repos (optional, uses Claude API) |
| `--todo-scan` | Search for `TODO`, `FIXME`, `HACK` across all repos |
| `--dependency-check` | For `package.json` / `requirements.txt` repos, flag outdated deps |
| `--gitignore-audit` | Detect common untracked files that should be ignored (`.env`, `node_modules`, large binaries) |
| `--interactive` | TUI mode: arrow-key navigate repos, press Enter to `git diff`, `git log`, etc. |
| `--archive-suggestions` | List repos with no commits in 90+ days as candidates for archiving |

---

## Changelog

- **2026-05-08**: Pivot from AI auto-commit tool to manual status scanner. Simpler, safer, no API keys required.
