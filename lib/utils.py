"""Utility helpers for repo scanner."""

from __future__ import annotations

import shutil
from datetime import datetime, timezone
from pathlib import Path


def format_size(size_bytes: float) -> str:
    """Format bytes to human-readable string."""
    if size_bytes < 1024:
        return f"{size_bytes:.0f} B"
    if size_bytes < 1024 * 1024:
        return f"{size_bytes / 1024:.1f} KB"
    if size_bytes < 1024 * 1024 * 1024:
        return f"{size_bytes / (1024 * 1024):.1f} MB"
    return f"{size_bytes / (1024 * 1024 * 1024):.1f} GB"


def parse_git_date(date_str: str) -> datetime | None:
    """Parse git ISO date string to datetime."""
    if not date_str or date_str.strip() == "":
        return None
    try:
        # Git format: 2026-05-08 10:00:00 +0530
        dt = datetime.strptime(date_str.strip(), "%Y-%m-%d %H:%M:%S %z")
        return dt.astimezone(timezone.utc)
    except ValueError:
        try:
            dt = datetime.fromisoformat(date_str.strip())
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            return dt.astimezone(timezone.utc)
        except ValueError:
            return None


def relative_time(dt: datetime | None) -> str:
    """Return human-readable relative time."""
    if dt is None:
        return "unknown"
    now = datetime.now(timezone.utc)
    diff = now - dt
    days = diff.days
    hours = diff.seconds // 3600
    minutes = (diff.seconds % 3600) // 60

    if days > 365:
        return f"{days // 365}y ago"
    if days > 30:
        return f"{days // 30}mo ago"
    if days > 0:
        return f"{days}d ago"
    if hours > 0:
        return f"{hours}h ago"
    if minutes > 0:
        return f"{minutes}m ago"
    return "just now"


def get_dir_size(path: Path) -> float:
    """Return directory size in bytes."""
    total = 0
    try:
        for item in path.rglob("*"):
            if item.is_file():
                total += item.stat().st_size
    except (OSError, PermissionError):
        pass
    return float(total)


def get_dir_size_fast(path: Path) -> float:
    """Try du -sb first, fall back to manual walk."""
    du = shutil.which("du")
    if du:
        try:
            import subprocess
            result = subprocess.run(
                [du, "-sb", str(path)],
                capture_output=True,
                text=True,
                timeout=5,
            )
            if result.returncode == 0:
                return float(result.stdout.split()[0])
        except (Exception):
            pass
    return get_dir_size(path)


# Directories to skip when scanning for .git
SKIP_DIRS = {
    ".git",
    "node_modules",
    "venv",
    ".venv",
    "__pycache__",
    ".claude",
    ".idea",
    ".vscode",
    "target",
    "build",
    "dist",
    ".next",
    ".pytest_cache",
    ".mypy_cache",
    ".tox",
    ".eggs",
    ".gitmodules",
    "site-packages",
    "env",
    ".env",
}
