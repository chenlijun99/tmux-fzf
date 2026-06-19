from __future__ import annotations

from pathlib import Path
from typing import Iterable, Protocol

from tmux_session_picker.git_status import collect_secondary_git, probe_git_info
from tmux_session_picker.models import PaneInfo, SessionInfo, WindowInfo


class PaneLike(Protocol):
    pane_id: str
    pane_title: str
    current_path: str | Path


class WindowLike(Protocol):
    window_id: str
    window_name: str
    panes: Iterable[PaneLike]
    active_pane: PaneLike


class SessionLike(Protocol):
    session_id: str
    session_name: str
    windows: Iterable[WindowLike]
    active_window: WindowLike


class ServerLike(Protocol):
    sessions: Iterable[SessionLike]


SESSION_FORMAT = "#{session_id}\t#{session_name}"
WINDOW_FORMAT = "#{session_id}\t#{window_id}\t#{window_name}\t#{window_active}"
PANE_FORMAT = "#{session_id}\t#{window_id}\t#{pane_id}\t#{pane_title}\t#{pane_active}\t#{pane_current_path}"


def _pane_cwd(pane: PaneLike) -> Path:
    current_path = getattr(pane, "current_path", None)
    if current_path is None:
        current_path = getattr(pane, "pane_current_path")
    return Path(current_path)


def build_session_info(session: SessionLike) -> SessionInfo:
    active_window = session.active_window
    windows: list[WindowInfo] = []

    for window in session.windows:
        panes: list[PaneInfo] = []
        for pane in window.panes:
            panes.append(
                PaneInfo(
                    pane_id=pane.pane_id,
                    title=getattr(pane, "pane_title", ""),
                    cwd=_pane_cwd(pane),
                    is_active=pane.pane_id == window.active_pane.pane_id,
                    git=None,
                )
            )

        windows.append(
            WindowInfo(
                window_id=window.window_id,
                name=window.window_name,
                panes=tuple(panes),
                is_active=window.window_id == active_window.window_id,
            )
        )

    return SessionInfo(
        session_id=session.session_id,
        name=session.session_name,
        windows=tuple(windows),
        active_window_id=active_window.window_id,
        active_pane_id=active_window.active_pane.pane_id,
        primary_git=None,
        secondary_git=(),
    )


def build_all_session_info(server: ServerLike) -> tuple[SessionInfo, ...]:
    if hasattr(server, "cmd"):
        return _build_all_session_info_from_tmux(server)
    return tuple(build_session_info(session) for session in server.sessions)


def _cmd_stdout_lines(server: object, *args: str) -> list[str]:
    result = server.cmd(*args)
    return [line for line in result.stdout if line]


def _build_all_session_info_from_tmux(server: object) -> tuple[SessionInfo, ...]:
    sessions_by_id: dict[str, str] = {}
    session_order: list[str] = []
    for line in _cmd_stdout_lines(server, "list-sessions", "-F", SESSION_FORMAT):
        session_id, session_name = line.split("\t", 1)
        sessions_by_id[session_id] = session_name
        session_order.append(session_id)

    windows_by_session: dict[str, list[tuple[str, str, bool]]] = {session_id: [] for session_id in session_order}
    active_window_ids: dict[str, str] = {}
    for line in _cmd_stdout_lines(server, "list-windows", "-a", "-F", WINDOW_FORMAT):
        session_id, window_id, window_name, is_active = line.split("\t", 3)
        windows_by_session.setdefault(session_id, []).append((window_id, window_name, is_active == "1"))
        if is_active == "1":
            active_window_ids[session_id] = window_id

    panes_by_window: dict[tuple[str, str], list[PaneInfo]] = {}
    active_pane_ids: dict[tuple[str, str], str] = {}
    for line in _cmd_stdout_lines(server, "list-panes", "-a", "-F", PANE_FORMAT):
        session_id, window_id, pane_id, title, is_active, cwd = line.split("\t", 5)
        panes_by_window.setdefault((session_id, window_id), []).append(
            PaneInfo(
                pane_id=pane_id,
                title=title,
                cwd=Path(cwd),
                is_active=is_active == "1",
                git=None,
            )
        )
        if is_active == "1":
            active_pane_ids[(session_id, window_id)] = pane_id

    sessions: list[SessionInfo] = []
    for session_id in session_order:
        windows: list[WindowInfo] = []
        for window_id, window_name, is_active in windows_by_session.get(session_id, []):
            windows.append(
                WindowInfo(
                    window_id=window_id,
                    name=window_name,
                    panes=tuple(panes_by_window.get((session_id, window_id), [])),
                    is_active=is_active,
                )
            )

        active_window_id = active_window_ids[session_id]
        active_pane_id = active_pane_ids[(session_id, active_window_id)]
        sessions.append(
            SessionInfo(
                session_id=session_id,
                name=sessions_by_id[session_id],
                windows=tuple(windows),
                active_window_id=active_window_id,
                active_pane_id=active_pane_id,
                primary_git=None,
                secondary_git=(),
            )
        )

    return tuple(sessions)


def attach_git_metadata(
    session: SessionInfo,
    *,
    include_secondary_git_hints: bool,
) -> SessionInfo:
    windows: list[WindowInfo] = []
    for window in session.windows:
        panes: list[PaneInfo] = []
        for pane in window.panes:
            git = None
            if pane.pane_id == session.active_pane_id or include_secondary_git_hints:
                git = probe_git_info(pane.cwd)
            panes.append(
                PaneInfo(
                    pane_id=pane.pane_id,
                    title=pane.title,
                    cwd=pane.cwd,
                    is_active=pane.is_active,
                    git=git,
                )
            )
        windows.append(
            WindowInfo(
                window_id=window.window_id,
                name=window.name,
                panes=tuple(panes),
                is_active=window.is_active,
            )
        )

    enriched = SessionInfo(
        session_id=session.session_id,
        name=session.name,
        windows=tuple(windows),
        active_window_id=session.active_window_id,
        active_pane_id=session.active_pane_id,
        primary_git=None,
        secondary_git=(),
    )

    primary_git = enriched.active_pane.git
    secondary_git = ()
    if include_secondary_git_hints:
        panes = tuple(pane for window in enriched.windows for pane in window.panes)
        secondary_git = collect_secondary_git(
            panes,
            active_pane_id=enriched.active_pane_id,
        )

    return SessionInfo(
        session_id=enriched.session_id,
        name=enriched.name,
        windows=enriched.windows,
        active_window_id=enriched.active_window_id,
        active_pane_id=enriched.active_pane_id,
        primary_git=primary_git,
        secondary_git=secondary_git,
    )
