from pathlib import Path

from tmux_session_picker.models import PaneInfo, SessionInfo, WindowInfo
from tmux_session_picker.provider_models import SessionRuntimeState
from tmux_session_picker.render_rows import render_row


def make_runtime_state(*, row_items: tuple[str, ...]) -> SessionRuntimeState:
    active_pane = PaneInfo(
        pane_id="%1",
        title="shell",
        cwd=Path("/tmp/work/project-alpha"),
        is_active=True,
        git=None,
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
        primary_git=None,
        secondary_git=(),
    )
    return SessionRuntimeState(session=session, row_items=row_items)


def test_render_row_joins_runtime_row_items() -> None:
    runtime_state = make_runtime_state(
        row_items=("alpha", "project-alpha", "main"),
    )

    assert render_row(runtime_state) == "alpha  project-alpha  main"


def test_render_row_omits_empty_runtime_row_items() -> None:
    runtime_state = make_runtime_state(
        row_items=("alpha", "project-alpha", ""),
    )

    assert render_row(runtime_state) == "alpha  project-alpha"


def test_render_row_reads_runtime_state_instead_of_session_fields() -> None:
    runtime_state = make_runtime_state(
        row_items=("runtime-name", "runtime-hint"),
    )

    assert render_row(runtime_state) == "runtime-name  runtime-hint"
