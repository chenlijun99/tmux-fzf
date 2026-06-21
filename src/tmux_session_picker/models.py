from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class GitInfo:
    repo_root: Path
    repo_name: str
    branch: str


@dataclass(frozen=True)
class PaneInfo:
    pane_id: str
    title: str
    cwd: Path
    is_active: bool
    git: GitInfo | None


@dataclass(frozen=True)
class WindowInfo:
    window_id: str
    name: str
    panes: tuple[PaneInfo, ...]
    is_active: bool


@dataclass(frozen=True)
class SessionInfo:
    session_id: str
    name: str
    windows: tuple[WindowInfo, ...]
    active_window_id: str
    active_pane_id: str
    primary_git: GitInfo | None
    secondary_git: tuple[GitInfo, ...]

    @property
    def panes(self) -> tuple[PaneInfo, ...]:
        return tuple(pane for window in self.windows for pane in window.panes)

    @property
    def active_pane(self) -> PaneInfo:
        for pane in self.panes:
            if pane.pane_id == self.active_pane_id:
                return pane
        raise LookupError(f"active pane {self.active_pane_id} not found")
