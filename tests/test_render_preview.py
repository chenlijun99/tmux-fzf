from pathlib import Path

from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo
from tmux_session_picker.provider_models import (
    PreviewSection,
    ProviderPreviewSection,
    ProviderResponse,
    SessionRuntimeState,
)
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


def make_runtime_state() -> SessionRuntimeState:
    return SessionRuntimeState(
        session=make_session(),
        eager_preview_sections=(
            PreviewSection(
                provider_id="builtin.session-name",
                title="Session",
                body="alpha\n\nActive window: @1",
            ),
            PreviewSection(
                provider_id="builtin.git",
                title="Repo",
                body="project-alpha\nBranch: main",
            ),
            PreviewSection(
                provider_id="builtin.windows",
                title="Windows",
                body="\n* Window @1 dev\n  * Pane %1 /tmp/work/project-alpha\n  - Pane %2 /tmp/work/project-beta",
            ),
            PreviewSection(
                provider_id="builtin.git",
                title="Other repos",
                body="\n- project-beta: feature-x",
            ),
        ),
    )


def test_render_preview_reads_eager_preview_sections_from_runtime_state() -> None:
    preview = render_preview(make_runtime_state())

    assert preview == "\n".join(
        [
            "Session: alpha",
            "",
            "Active window: @1",
            "",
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


def test_render_preview_appends_capture_provider_sections_when_present() -> None:
    preview = render_preview(
        make_runtime_state(),
        ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Captured pane",
                    body="\nline one\nline two",
                ),
            )
        ),
    )

    assert preview == "\n".join(
        [
            "Session: alpha",
            "",
            "Active window: @1",
            "",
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
            "",
            "Captured pane:",
            "line one",
            "line two",
        ]
    )


def test_render_preview_appends_lazy_sections_before_capture_output() -> None:
    preview = render_preview(
        make_runtime_state(),
        lazy_preview_sections=(
            PreviewSection(
                provider_id="builtin.extra",
                title="Builtin extra",
                body="builtin line",
            ),
            PreviewSection(
                provider_id="demo.workspace",
                title="Workspace",
                body="workspace line",
            ),
        ),
        capture_response=ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Captured pane",
                    body="\nline one\nline two",
                ),
            )
        ),
    )

    assert preview == "\n".join(
        [
            "Session: alpha",
            "",
            "Active window: @1",
            "",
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
            "",
            "Builtin extra: builtin line",
            "",
            "Workspace: workspace line",
            "",
            "Captured pane:",
            "line one",
            "line two",
        ]
    )


def test_render_preview_includes_empty_capture_section_when_requested() -> None:
    preview = render_preview(
        make_runtime_state(),
        ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Captured pane",
                    body="\n",
                ),
            )
        ),
    )

    assert preview == "\n".join(
        [
            "Session: alpha",
            "",
            "Active window: @1",
            "",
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
            "",
            "Captured pane:",
            "",
        ]
    )


def test_render_preview_omits_empty_branch_fields_from_provider_sections() -> None:
    runtime_state = SessionRuntimeState(
        session=make_session(),
        eager_preview_sections=(
            PreviewSection(
                provider_id="builtin.session-name",
                title="Session",
                body="alpha\n\nActive window: @1",
            ),
            PreviewSection(
                provider_id="builtin.git",
                title="Repo",
                body="project-alpha",
            ),
            PreviewSection(
                provider_id="builtin.windows",
                title="Windows",
                body="\n* Window @1 dev\n  * Pane %1 /tmp/work/project-alpha\n  - Pane %2 /tmp/work/project-beta",
            ),
            PreviewSection(
                provider_id="builtin.git",
                title="Other repos",
                body="\n- project-beta",
            ),
        ),
    )

    preview = render_preview(runtime_state)

    assert "Branch:" not in preview
    assert "- project-beta\n" in f"{preview}\n"
    assert "- project-beta: " not in preview


def test_render_preview_reads_runtime_state_instead_of_session_metadata() -> None:
    runtime_state = SessionRuntimeState(
        session=make_session(),
        eager_preview_sections=(
            PreviewSection(
                provider_id="builtin.session-name",
                title="Session",
                body="runtime-alpha\n\nActive window: @99",
            ),
        ),
    )

    assert render_preview(runtime_state) == "Session: runtime-alpha\n\nActive window: @99"
