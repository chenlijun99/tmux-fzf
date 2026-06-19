from pathlib import Path

import pytest

from tmux_session_picker.config import AppConfig
from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo
from tmux_session_picker.render_rows import render_row


def test_render_row_includes_session_name_cwd_and_branch() -> None:
    active_pane = PaneInfo(
        pane_id="%1",
        title="shell",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-alpha"),
            repo_name="project-alpha",
            branch="main",
        ),
    )
    session = SessionInfo(
        session_id="$1",
        name="alpha",
        windows=(
            WindowInfo(
                window_id="@1",
                name="editor",
                panes=(active_pane,),
                is_active=True,
            ),
        ),
        active_window_id="@1",
        active_pane_id="%1",
        primary_git=active_pane.git,
        secondary_git=(),
    )

    assert render_row(session, AppConfig()) == "alpha  project-alpha  main"


def test_render_row_hides_optional_fields_when_disabled() -> None:
    active_pane = PaneInfo(
        pane_id="%2",
        title="shell",
        cwd=Path("/tmp/no-git"),
        is_active=True,
        git=None,
    )
    session = SessionInfo(
        session_id="$2",
        name="beta",
        windows=(
            WindowInfo(
                window_id="@2",
                name="shell",
                panes=(active_pane,),
                is_active=True,
            ),
        ),
        active_window_id="@2",
        active_pane_id="%2",
        primary_git=None,
        secondary_git=(),
    )

    assert render_row(session, AppConfig(show_cwd=False, show_branch=False)) == "beta"


def test_session_active_pane_finds_active_pane_across_windows() -> None:
    first_window_active_pane = PaneInfo(
        pane_id="%10",
        title="shell",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=False,
        git=None,
    )
    second_window_inactive_pane = PaneInfo(
        pane_id="%11",
        title="logs",
        cwd=Path("/tmp/work/project-beta"),
        is_active=False,
        git=None,
    )
    second_window_active_pane = PaneInfo(
        pane_id="%12",
        title="editor",
        cwd=Path("/tmp/work/project-gamma"),
        is_active=True,
        git=None,
    )
    session = SessionInfo(
        session_id="$10",
        name="gamma",
        windows=(
            WindowInfo(
                window_id="@10",
                name="shell",
                panes=(first_window_active_pane,),
                is_active=False,
            ),
            WindowInfo(
                window_id="@11",
                name="editor",
                panes=(second_window_inactive_pane, second_window_active_pane),
                is_active=True,
            ),
        ),
        active_window_id="@11",
        active_pane_id="%12",
        primary_git=None,
        secondary_git=(),
    )

    assert session.active_pane == second_window_active_pane


def test_session_active_pane_raises_lookup_error_when_missing() -> None:
    only_pane = PaneInfo(
        pane_id="%20",
        title="shell",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=None,
    )
    session = SessionInfo(
        session_id="$20",
        name="delta",
        windows=(
            WindowInfo(
                window_id="@20",
                name="shell",
                panes=(only_pane,),
                is_active=True,
            ),
        ),
        active_window_id="@20",
        active_pane_id="%missing",
        primary_git=None,
        secondary_git=(),
    )

    with pytest.raises(LookupError, match="active pane %missing not found"):
        _ = session.active_pane


def test_render_row_can_hide_only_cwd() -> None:
    active_pane = PaneInfo(
        pane_id="%30",
        title="shell",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-alpha"),
            repo_name="project-alpha",
            branch="main",
        ),
    )
    session = SessionInfo(
        session_id="$30",
        name="alpha",
        windows=(
            WindowInfo(
                window_id="@30",
                name="editor",
                panes=(active_pane,),
                is_active=True,
            ),
        ),
        active_window_id="@30",
        active_pane_id="%30",
        primary_git=active_pane.git,
        secondary_git=(),
    )

    assert render_row(session, AppConfig(show_cwd=False, show_branch=True)) == "alpha  main"


def test_render_row_can_hide_only_branch() -> None:
    active_pane = PaneInfo(
        pane_id="%31",
        title="shell",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-alpha"),
            repo_name="project-alpha",
            branch="main",
        ),
    )
    session = SessionInfo(
        session_id="$31",
        name="alpha",
        windows=(
            WindowInfo(
                window_id="@31",
                name="editor",
                panes=(active_pane,),
                is_active=True,
            ),
        ),
        active_window_id="@31",
        active_pane_id="%31",
        primary_git=active_pane.git,
        secondary_git=(),
    )

    assert render_row(session, AppConfig(show_cwd=True, show_branch=False)) == "alpha  project-alpha"


def test_render_row_omits_empty_branch() -> None:
    active_pane = PaneInfo(
        pane_id="%32",
        title="shell",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-alpha"),
            repo_name="project-alpha",
            branch="",
        ),
    )
    session = SessionInfo(
        session_id="$32",
        name="alpha",
        windows=(
            WindowInfo(
                window_id="@32",
                name="editor",
                panes=(active_pane,),
                is_active=True,
            ),
        ),
        active_window_id="@32",
        active_pane_id="%32",
        primary_git=active_pane.git,
        secondary_git=(),
    )

    assert render_row(session, AppConfig(show_cwd=True, show_branch=True)) == "alpha  project-alpha"
