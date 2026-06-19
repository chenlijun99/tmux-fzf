from __future__ import annotations

from pathlib import Path
import subprocess

from tmux_session_picker.models import GitInfo, PaneInfo


def _git_lines(path: Path, *args: str) -> list[str]:
    completed = subprocess.run(
        ["git", "-C", str(path), *args],
        check=True,
        capture_output=True,
        text=True,
    )
    return [line.strip() for line in completed.stdout.splitlines()]


def probe_git_info(path: Path) -> GitInfo | None:
    try:
        lines = _git_lines(
            path,
            "rev-parse",
            "--show-toplevel",
            "--abbrev-ref",
            "HEAD",
        )
    except (subprocess.CalledProcessError, OSError):
        return None

    if len(lines) < 2 or not lines[0]:
        return None

    repo_root = Path(lines[0])
    branch = lines[1]
    if branch == "HEAD":
        branch = ""

    return GitInfo(
        repo_root=repo_root,
        repo_name=repo_root.name,
        branch=branch,
    )


def collect_secondary_git(panes: tuple[PaneInfo, ...], active_pane_id: str) -> tuple[GitInfo, ...]:
    active_repo_root = None
    for pane in panes:
        if pane.pane_id == active_pane_id and pane.git is not None:
            active_repo_root = pane.git.repo_root
            break

    unique: dict[tuple[str, str], GitInfo] = {}
    for pane in panes:
        if pane.pane_id == active_pane_id or pane.git is None:
            continue
        if active_repo_root is not None and pane.git.repo_root == active_repo_root:
            continue
        unique[(str(pane.git.repo_root), pane.git.branch)] = pane.git

    return tuple(unique.values())
