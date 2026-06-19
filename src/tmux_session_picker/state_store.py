from __future__ import annotations

import json
from pathlib import Path

from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo


def dump_state(path: Path, sessions: list[SessionInfo]) -> None:
    data = []
    for session in sessions:
        data.append(
            {
                "session_id": session.session_id,
                "name": session.name,
                "active_window_id": session.active_window_id,
                "active_pane_id": session.active_pane_id,
                "primary_git": None
                if session.primary_git is None
                else {
                    "repo_root": str(session.primary_git.repo_root),
                    "repo_name": session.primary_git.repo_name,
                    "branch": session.primary_git.branch,
                },
                "secondary_git": [
                    {
                        "repo_root": str(item.repo_root),
                        "repo_name": item.repo_name,
                        "branch": item.branch,
                    }
                    for item in session.secondary_git
                ],
                "windows": [
                    {
                        "window_id": window.window_id,
                        "name": window.name,
                        "is_active": window.is_active,
                        "panes": [
                            {
                                "pane_id": pane.pane_id,
                                "title": pane.title,
                                "cwd": str(pane.cwd),
                                "is_active": pane.is_active,
                                "git": None
                                if pane.git is None
                                else {
                                    "repo_root": str(pane.git.repo_root),
                                    "repo_name": pane.git.repo_name,
                                    "branch": pane.git.branch,
                                },
                            }
                            for pane in window.panes
                        ],
                    }
                    for window in session.windows
                ],
            }
        )

    path.write_text(json.dumps(data))


def _git_info(data: dict[str, str] | None) -> GitInfo | None:
    if data is None:
        return None
    return GitInfo(
        repo_root=Path(data["repo_root"]),
        repo_name=data["repo_name"],
        branch=data["branch"],
    )


def load_state(path: Path) -> list[SessionInfo]:
    data = json.loads(path.read_text())
    sessions: list[SessionInfo] = []
    for session_data in data:
        windows = []
        for window_data in session_data["windows"]:
            panes = tuple(
                PaneInfo(
                    pane_id=pane_data["pane_id"],
                    title=pane_data["title"],
                    cwd=Path(pane_data["cwd"]),
                    is_active=pane_data["is_active"],
                    git=_git_info(pane_data["git"]),
                )
                for pane_data in window_data["panes"]
            )
            windows.append(
                WindowInfo(
                    window_id=window_data["window_id"],
                    name=window_data["name"],
                    panes=panes,
                    is_active=window_data["is_active"],
                )
            )

        sessions.append(
            SessionInfo(
                session_id=session_data["session_id"],
                name=session_data["name"],
                windows=tuple(windows),
                active_window_id=session_data["active_window_id"],
                active_pane_id=session_data["active_pane_id"],
                primary_git=_git_info(session_data["primary_git"]),
                secondary_git=tuple(
                    _git_info(item)
                    for item in session_data["secondary_git"]
                    if item is not None
                ),
            )
        )

    return sessions
