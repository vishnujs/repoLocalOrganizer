# AGENTS.md — repoLocalOrganizer

## Agent Role

This is a **workspace scanning and repository health tool**. Agents (Claude Code, scripts, cron jobs) may invoke it to get a snapshot of repository states before making changes or to produce periodic reports.

## When to Use This Tool

- **Before starting work**: Run `python repo_scanner.py --dirty-only` to see what repos already have uncommitted changes. This prevents context-switching surprises.
- **End-of-session cleanup**: Run `python repo_scanner.py` to review what changed today and decide what to commit manually.
- **Weekly reviews**: Run `python repo_scanner.py --stale-days 7 --md > weekly.md` to generate a report of inactive repos.
- **Before batch operations**: Run `python repo_scanner.py --summary` to confirm how many repos will be affected by a workspace-wide command.

## Safe Agent Behaviors

### ✅ DO
- Call `repo_scanner.py` in **read-only mode** (no flags that modify git state) when gathering context.
- Use `--json` output when another script or agent needs to parse the results.
- Use `--path` to scan specific subtrees instead of the entire workspace.
- Use `--pull-all` **only** when the user explicitly requests syncing all clean repos.
- Respect dirty repos: if a repo has uncommitted changes, an agent should **not** auto-pull or auto-switch branches without user confirmation.

### ❌ DO NOT
- Commit or push through `tracker.py` unless the user asks. `tracker.py --check` is read-only and always fine.
- Run `repo_scanner.py --pull-all` without warning the user which repos will be affected.
- Parse `git status` output manually in other scripts when this tool already exists — standardize on the JSON output.
- Assume all directories are git repos; always handle the `is_git: false` case in JSON output.
- Delete or move repositories based on `--stale-days` results without explicit user approval.

## Automation Hooks

### Pre-Task Hook (for Claude Code / other agents)
```bash
# Suggested: add to agent startup routine
python /home/vishnu-j-s/vishnu/source/repoLocalOrganizer/repo_scanner.py --summary
```
This prints a one-line summary so the agent (and user) immediately knows if there are pending changes.

### Weekly Report Cron
```bash
# Example crontab entry (runs every Monday 09:00)
0 9 * * 1 cd /home/vishnu-j-s/vishnu/source/repoLocalOrganizer && python repo_scanner.py --stale-days 7 --md > /home/vishnu-j-s/vishnu/source/weekly-repo-report.md
```

### Post-Commit Hook (optional)
If this tool is extended with a `--notify` flag in the future, it could integrate with desktop notifications or Slack webhooks when dirty repos exceed a threshold (e.g., >5 repos uncommitted).

## Integration with Other Agents

- **Claude Code**: Can load `SKILL.md` to understand this tool's CLI interface without re-reading source code.
- **Shell scripts**: Can pipe `--json` output to `jq` for filtering:
  ```bash
  python repo_scanner.py --json | jq '.repositories[] | select(.status == "DIRTY") | .name'
  ```
- **Makefiles / task runners**: Add a `make status` target that calls this scanner.

## Workspace Conventions

- The default scan root is `/home/vishnu-j-s/vishnu/source`.
- Maximum scan depth is **2** to avoid descending into nested dependency folders.
- Repos without remotes are flagged (`NO_REMOTE`) but not treated as errors — they may be local experiments.
- Binary / large file detection is heuristic-based (file size > 10 MB triggers a warning in extended reports).
