from __future__ import annotations

from pathlib import Path

from tmux_session_picker.config import AppConfig
from tmux_session_picker.models import SessionInfo


def _display_cwd(path: Path) -> str:
    return path.name or str(path)


def render_row(session: SessionInfo, config: AppConfig) -> str:
    parts = [session.name]

    if config.show_cwd:
        parts.append(_display_cwd(session.active_pane.cwd))

    if config.show_branch and session.primary_git is not None and session.primary_git.branch:
        parts.append(session.primary_git.branch)

    return "  ".join(parts)
