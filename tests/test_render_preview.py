from pathlib import Path

from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo
from tmux_session_picker.render_preview import render_preview


def make_session() -> SessionInfo:
    active = PaneInfo(
        pane_id="%1",
        title="editor",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-alpha"),
            repo_name="project-alpha",
            branch="main",
        ),
    )
    second = PaneInfo(
        pane_id="%2",
        title="server",
        cwd=Path("/tmp/work/project-beta"),
        is_active=False,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-beta"),
            repo_name="project-beta",
            branch="feature-x",
        ),
    )
    return SessionInfo(
        session_id="$1",
        name="alpha",
        windows=(
            WindowInfo(
                window_id="@1",
                name="dev",
                panes=(active, second),
                is_active=True,
            ),
        ),
        active_window_id="@1",
        active_pane_id="%1",
        primary_git=active.git,
        secondary_git=(second.git,),
    )


def test_render_preview_lists_windows_and_secondary_git_hints() -> None:
    preview = render_preview(make_session(), True, None)

    assert preview == "\n".join(
        [
            "Session: alpha",
            "",
            "Active window: @1",
            "Repo: project-alpha",
            "Branch: main",
            "",
            "Windows:",
            "* Window @1 dev",
            "  * Pane %1 /tmp/work/project-alpha",
            "  - Pane %2 /tmp/work/project-beta",
            "",
            "Other repos:",
            "- project-beta: feature-x",
        ]
    )


def test_render_preview_appends_capture_when_present() -> None:
    preview = render_preview(make_session(), False, "line one\nline two")

    assert preview == "\n".join(
        [
            "Session: alpha",
            "",
            "Active window: @1",
            "Repo: project-alpha",
            "Branch: main",
            "",
            "Windows:",
            "* Window @1 dev",
            "  * Pane %1 /tmp/work/project-alpha",
            "  - Pane %2 /tmp/work/project-beta",
            "",
            "Captured pane:",
            "line one",
            "line two",
        ]
    )


def test_render_preview_includes_empty_capture_section_when_capture_is_requested() -> None:
    preview = render_preview(make_session(), False, "")

    assert preview == "\n".join(
        [
            "Session: alpha",
            "",
            "Active window: @1",
            "Repo: project-alpha",
            "Branch: main",
            "",
            "Windows:",
            "* Window @1 dev",
            "  * Pane %1 /tmp/work/project-alpha",
            "  - Pane %2 /tmp/work/project-beta",
            "",
            "Captured pane:",
            "",
        ]
    )


def test_render_preview_omits_empty_branch_fields() -> None:
    active = PaneInfo(
        pane_id="%1",
        title="editor",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-alpha"),
            repo_name="project-alpha",
            branch="",
        ),
    )
    second = PaneInfo(
        pane_id="%2",
        title="server",
        cwd=Path("/tmp/work/project-beta"),
        is_active=False,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-beta"),
            repo_name="project-beta",
            branch="",
        ),
    )
    session = SessionInfo(
        session_id="$1",
        name="alpha",
        windows=(
            WindowInfo(
                window_id="@1",
                name="dev",
                panes=(active, second),
                is_active=True,
            ),
        ),
        active_window_id="@1",
        active_pane_id="%1",
        primary_git=active.git,
        secondary_git=(second.git,),
    )

    preview = render_preview(session, True, None)

    assert "Branch:" not in preview
    assert "- project-beta\n" in f"{preview}\n"
    assert "- project-beta: " not in preview
