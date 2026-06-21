from dataclasses import replace
import json
from pathlib import Path
import os
import subprocess
import sys
from types import SimpleNamespace
from typing import NoReturn, get_type_hints

import pytest

from tmux_session_picker import cli
from tmux_session_picker.cli import TmuxServerFacade, build_preview_text, main, run
from tmux_session_picker.config import AppConfig, SessionPreviewMode
from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo
from tmux_session_picker.picker import build_fzf_command
from tmux_session_picker.provider_discovery import load_provider_manifest
from tmux_session_picker.provider_models import (
    PickerRuntimeState,
    PreviewFragment,
    PreviewSection,
    ProviderCapability,
    ProviderDefinition,
    ProviderManifest,
    ProviderManifestDiscovery,
    ProviderManifestLoadFailure,
    ProviderPreviewSection,
    ProviderRequest,
    ProviderResponse,
    ProviderRunStatus,
    SessionRuntimeState,
)
from tmux_session_picker.provider_runtime import (
    InMemoryManifestTrustStore,
    manifest_trust_store_path,
)
from tmux_session_picker.state_store import (
    dump_runtime_state,
    dump_state,
    load_runtime_state,
    load_state,
)


def make_alpha_session() -> SessionInfo:
    active_pane = PaneInfo(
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
    inactive_pane = PaneInfo(
        pane_id="%2",
        title="logs",
        cwd=Path("/tmp/work/project-alpha/logs"),
        is_active=False,
        git=None,
    )
    ops_pane = PaneInfo(
        pane_id="%3",
        title="ops",
        cwd=Path("/tmp/work/project-gamma"),
        is_active=False,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-gamma"),
            repo_name="project-gamma",
            branch="release",
        ),
    )
    return SessionInfo(
        session_id="$1",
        name="alpha",
        windows=(
            WindowInfo(
                window_id="@1",
                name="dev",
                panes=(active_pane, inactive_pane),
                is_active=True,
            ),
            WindowInfo(
                window_id="@2",
                name="ops",
                panes=(ops_pane,),
                is_active=False,
            ),
        ),
        active_window_id="@1",
        active_pane_id="%1",
        primary_git=active_pane.git,
        secondary_git=(ops_pane.git,),
    )


def make_beta_session() -> SessionInfo:
    active_pane = PaneInfo(
        pane_id="%4",
        title="shell",
        cwd=Path("/tmp/work/project-beta"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-beta"),
            repo_name="project-beta",
            branch="feature-x",
        ),
    )
    docs_pane = PaneInfo(
        pane_id="%5",
        title="docs",
        cwd=Path("/tmp/work/project-docs"),
        is_active=False,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-docs"),
            repo_name="project-docs",
            branch="docs-update",
        ),
    )
    return SessionInfo(
        session_id="$2",
        name="beta",
        windows=(
            WindowInfo(
                window_id="@3",
                name="shell",
                panes=(active_pane, docs_pane),
                is_active=True,
            ),
        ),
        active_window_id="@3",
        active_pane_id="%4",
        primary_git=active_pane.git,
        secondary_git=(docs_pane.git,),
    )


def make_runtime_state_for_preview(*, session: SessionInfo) -> PickerRuntimeState:
    return PickerRuntimeState(
        sessions=(
            SessionRuntimeState(
                session=session,
                row_items=(session.name, session.active_pane.cwd.name),
                eager_preview_sections=(
                    PreviewSection(
                        provider_id="builtin.session-name",
                        title="Session",
                        body=f"{session.name}\n\nActive window: {session.active_window_id}",
                    ),
                    PreviewSection(
                        provider_id="builtin.git",
                        title="Repo",
                        body=(
                            session.primary_git.repo_name
                            if session.primary_git is not None
                            else ""
                        ),
                    ),
                    PreviewSection(
                        provider_id="builtin.windows",
                        title="Windows",
                        body=(
                            f"\n* Window {session.windows[0].window_id} {session.windows[0].name}\n"
                            f"  * Pane {session.windows[0].panes[0].pane_id} {session.windows[0].panes[0].cwd}\n"
                            f"  - Pane {session.windows[0].panes[1].pane_id} {session.windows[0].panes[1].cwd}"
                        ),
                    ),
                    PreviewSection(
                        provider_id="builtin.git",
                        title="Other repos",
                        body=f"\n- {session.secondary_git[0].repo_name}: {session.secondary_git[0].branch}",
                    ),
                ),
            ),
        )
    )


def test_state_store_round_trips_sessions(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    session = make_alpha_session()
    dump_state(state_file, [session])

    restored = load_state(state_file)

    assert restored == [session]


def test_state_store_round_trips_runtime_state_with_provider_fragments(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    preview_provider = ProviderDefinition(
        provider_id="demo.preview",
        title="Demo preview",
        capabilities=frozenset({ProviderCapability.PREVIEW}),
        command=("demo-provider", "preview"),
    )
    runtime_state = PickerRuntimeState(
        sessions=(
            SessionRuntimeState(
                session=make_alpha_session(),
                row_items=("alpha", "project-alpha", "main"),
                eager_preview_sections=(
                    PreviewSection(
                        provider_id="builtin.session-overview",
                        title="Session",
                        body="alpha",
                    ),
                ),
                preview_fragments={
                    "builtin.capture": PreviewFragment(
                        provider_id="builtin.capture",
                        status=ProviderRunStatus.READY,
                        sections=(
                            PreviewSection(
                                provider_id="builtin.capture",
                                title="Captured pane",
                                body="line one",
                            ),
                        ),
                    ),
                },
                preview_provider_definitions=(preview_provider,),
            ),
        ),
        manifest_health=("trusted manifest",),
    )

    dump_runtime_state(state_file, runtime_state)

    assert load_runtime_state(state_file) == runtime_state


@pytest.mark.parametrize(
    ("payload", "message"),
    [
        ({"version": 999, "sessions": []}, "Unsupported runtime state version: 999"),
        ({"version": 2}, "Runtime state dict root must contain a valid sessions list"),
        (
            {"version": 2, "sessions": {}},
            "Runtime state dict root must contain a valid sessions list",
        ),
    ],
)
def test_load_runtime_state_rejects_invalid_runtime_state_dict_roots(
    tmp_path: Path,
    payload: object,
    message: str,
) -> None:
    state_file = tmp_path / "state.json"
    state_file.write_text(json.dumps(payload))

    with pytest.raises(ValueError, match=message):
        load_runtime_state(state_file)


def test_session_runtime_state_preview_fragments_are_immutable() -> None:
    runtime_state = SessionRuntimeState(
        session=make_alpha_session(),
        preview_fragments={
            "builtin.capture": PreviewFragment(
                provider_id="builtin.capture",
                status=ProviderRunStatus.READY,
            ),
        },
    )

    assert runtime_state.preview_fragments == {
        "builtin.capture": PreviewFragment(
            provider_id="builtin.capture",
            status=ProviderRunStatus.READY,
        ),
    }
    with pytest.raises(TypeError):
        runtime_state.preview_fragments["builtin.capture"] = PreviewFragment(
            provider_id="builtin.capture",
            status=ProviderRunStatus.FAILED,
        )


def test_load_state_reads_sessions_from_runtime_state_dump(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    sessions = [make_alpha_session(), make_beta_session()]
    runtime_state = PickerRuntimeState(
        sessions=tuple(SessionRuntimeState(session=session) for session in sessions)
    )

    dump_runtime_state(state_file, runtime_state)

    assert load_state(state_file) == sessions


def test_build_preview_text_uses_requested_session_and_preview_options(
    tmp_path: Path,
    monkeypatch,
) -> None:
    state_file = tmp_path / "state.json"
    dump_runtime_state(state_file, make_runtime_state_for_preview(session=make_beta_session()))
    capture_requests: list[ProviderRequest] = []

    def fake_run_provider_command(definition, request: ProviderRequest) -> ProviderResponse:
        capture_requests.append(request)
        return ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Captured pane",
                    body="\npane line 1\npane line 2",
                ),
            )
        )

    monkeypatch.setattr(cli, "run_provider_command", fake_run_provider_command)

    preview = build_preview_text(
        state_file=state_file,
        session_id="$2",
        include_secondary_git_hints=True,
        capture_text="pane line 1\npane line 2",
    )

    assert "Session: beta" in preview
    assert "Session: alpha" not in preview
    assert "Repo: project-beta" in preview
    assert "Other repos:" in preview
    assert "- project-docs: docs-update" in preview
    assert "Captured pane:\npane line 1\npane line 2" in preview
    assert capture_requests == [
        ProviderRequest(
            session=make_beta_session(),
            include_secondary_git_hints=True,
            captured_text="pane line 1\npane line 2",
        )
    ]


def test_build_preview_text_executes_stored_preview_provider_definitions(
    tmp_path: Path,
    monkeypatch,
) -> None:
    state_file = tmp_path / "state.json"
    lazy_builtin_provider = ProviderDefinition(
        provider_id="builtin.extra",
        title="Builtin extra",
        capabilities=frozenset({ProviderCapability.PREVIEW}),
        command=("tmux-session-picker", "provider", "extra"),
        is_builtin=True,
    )
    lazy_manifest_provider = ProviderDefinition(
        provider_id="demo.workspace",
        title="Workspace tag",
        capabilities=frozenset({ProviderCapability.PREVIEW}),
        command=("demo-provider", "workspace"),
    )
    base_state = make_runtime_state_for_preview(session=make_beta_session())
    runtime_state = PickerRuntimeState(
        sessions=(
            replace(
                base_state.sessions[0],
                preview_provider_definitions=(
                    lazy_builtin_provider,
                    lazy_manifest_provider,
                ),
            ),
        ),
    )
    dump_runtime_state(state_file, runtime_state)
    provider_requests: list[tuple[str, ProviderRequest]] = []
    responses = {
        "builtin.extra": ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Builtin extra",
                    body="builtin line",
                ),
            ),
        ),
        "demo.workspace": ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Workspace",
                    body="workspace line",
                ),
            ),
        ),
        "builtin.capture": ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Captured pane",
                    body="\npane line 1\npane line 2",
                ),
            ),
        ),
    }

    def fake_run_provider_command(definition, request: ProviderRequest) -> ProviderResponse:
        provider_requests.append((definition.provider_id, request))
        return responses[definition.provider_id]

    monkeypatch.setattr(cli, "run_provider_command", fake_run_provider_command)

    preview = build_preview_text(
        state_file=state_file,
        session_id="$2",
        include_secondary_git_hints=True,
        capture_text="pane line 1\npane line 2",
    )

    assert "Session: beta" in preview
    assert "Builtin extra: builtin line" in preview
    assert "Workspace: workspace line" in preview
    assert "Captured pane:\npane line 1\npane line 2" in preview
    assert preview.index("Other repos:") < preview.index("Builtin extra: builtin line")
    assert preview.index("Builtin extra: builtin line") < preview.index(
        "Workspace: workspace line"
    )
    assert preview.index("Workspace: workspace line") < preview.index("Captured pane:")
    assert provider_requests == [
        (
            "builtin.extra",
            ProviderRequest(
                session=make_beta_session(),
                include_secondary_git_hints=True,
            ),
        ),
        (
            "demo.workspace",
            ProviderRequest(
                session=make_beta_session(),
                include_secondary_git_hints=True,
            ),
        ),
        (
            "builtin.capture",
            ProviderRequest(
                session=make_beta_session(),
                include_secondary_git_hints=True,
                captured_text="pane line 1\npane line 2",
            ),
        ),
    ]


def test_build_preview_text_returns_empty_for_blank_or_unknown_session_id(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    dump_state(state_file, [make_alpha_session()])

    assert (
        build_preview_text(
            state_file=state_file,
            session_id="",
            include_secondary_git_hints=False,
            capture_text=None,
        )
        == ""
    )
    assert (
        build_preview_text(
            state_file=state_file,
            session_id="$missing",
            include_secondary_git_hints=False,
            capture_text=None,
        )
        == ""
    )


@pytest.mark.parametrize(
    ("provider_name", "request_model", "expected_response"),
    [
        (
            "session-name",
            ProviderRequest(session=make_beta_session()),
            ProviderResponse(
                row_items=("beta",),
                preview_sections=(
                    ProviderPreviewSection(
                        title="Session",
                        body="beta\n\nActive window: @3",
                    ),
                ),
            ),
        ),
        (
            "git",
            ProviderRequest(
                session=make_beta_session(),
                include_secondary_git_hints=True,
            ),
            ProviderResponse(
                row_items=("feature-x",),
                preview_sections=(
                    ProviderPreviewSection(
                        title="Repo",
                        body="project-beta\nBranch: feature-x",
                    ),
                    ProviderPreviewSection(
                        title="Other repos",
                        body="\n- project-docs: docs-update",
                    ),
                ),
            ),
        ),
        (
            "windows",
            ProviderRequest(session=make_beta_session()),
            ProviderResponse(
                preview_sections=(
                    ProviderPreviewSection(
                        title="Windows",
                        body=(
                            "\n* Window @3 shell\n"
                            "  * Pane %4 /tmp/work/project-beta\n"
                            "  - Pane %5 /tmp/work/project-docs"
                        ),
                    ),
                ),
            ),
        ),
        (
            "capture",
            ProviderRequest(
                session=make_beta_session(),
                captured_text="pane line 1\npane line 2",
            ),
            ProviderResponse(
                preview_sections=(
                    ProviderPreviewSection(
                        title="Captured pane",
                        body="\npane line 1\npane line 2",
                    ),
                ),
            ),
        ),
    ],
)
def test_run_provider_builtin_subcommands_emit_json(
    provider_name: str,
    request_model: ProviderRequest,
    expected_response: ProviderResponse,
    capsys,
    tmp_path: Path,
) -> None:
    request_file = tmp_path / f"{provider_name}.json"
    request_file.write_text(request_model.to_json())

    assert run(["provider", provider_name, "--request-file", str(request_file)]) == 0

    assert ProviderResponse.from_json(capsys.readouterr().out) == expected_response


def test_build_fzf_command_wires_preview_and_focus_subcommands(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    config = AppConfig(
        picker_cmd="fzf",
        session_preview_mode=SessionPreviewMode.LIVE,
        secondary_git_hints=False,
    )

    command = build_fzf_command(
        config=config,
        state_file=state_file,
        executable="tmux-session-picker",
    )

    joined = " ".join(command)
    assert "--preview" in joined
    assert "tmux-session-picker preview" in joined
    assert "tmux-session-picker focus" in joined


def test_build_fzf_command_can_position_initial_cursor(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    config = AppConfig(
        picker_cmd="fzf",
        session_preview_mode=SessionPreviewMode.LIVE,
    )

    command = build_fzf_command(
        config=config,
        state_file=state_file,
        executable="tmux-session-picker",
        initial_cursor_position=3,
    )

    assert command.count("--bind") == 2
    assert "load:pos(3)" in command


class FakeTmux:
    def __init__(self) -> None:
        self.switched: list[str] = []
        self.display_values = {
            "#{client_session}": "$1",
            "#{client_last_session}": "$9",
        }

    def display(self, variable: str) -> str:
        return self.display_values[variable]

    def switch_client(self, target_session: str) -> None:
        self.switched.append(target_session)


class FakeCommandResult:
    def __init__(
        self,
        *,
        stdout: list[str] | None = None,
        stderr: list[str] | None = None,
        returncode: int = 0,
    ) -> None:
        self.stdout = stdout or []
        self.stderr = stderr or []
        self.returncode = returncode


class FakeServer:
    def __init__(self, result: FakeCommandResult) -> None:
        self.result = result
        self.calls: list[tuple[str, ...]] = []

    def cmd(self, *args: str) -> FakeCommandResult:
        self.calls.append(tuple(args))
        return self.result


def test_run_preview_returns_empty_for_blank_or_invalid_id(
    monkeypatch,
    capsys,
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    fake_tmux = FakeTmux()

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: AppConfig(session_preview_mode=SessionPreviewMode.CAPTURE),
    )
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(
        cli,
        "load_runtime_state",
        lambda path: PickerRuntimeState(
            sessions=(SessionRuntimeState(session=make_alpha_session()),)
        ),
    )
    monkeypatch.setattr(
        cli,
        "capture_pane_text",
        lambda tmux, pane_id: (_ for _ in ()).throw(AssertionError("unexpected capture")),
    )

    assert run(["preview", "--state-file", str(state_file), "--session-id", ""]) == 0
    assert capsys.readouterr().out == "\n"

    assert run(["preview", "--state-file", str(state_file), "--session-id", "$missing"]) == 0
    assert capsys.readouterr().out == "\n"


def test_run_focus_ignores_blank_or_invalid_id(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    fake_tmux = FakeTmux()

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: AppConfig(session_preview_mode=SessionPreviewMode.LIVE),
    )
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(
        cli,
        "load_runtime_state",
        lambda path: PickerRuntimeState(
            sessions=(SessionRuntimeState(session=make_alpha_session()),)
        ),
    )

    assert run(["focus", "--state-file", str(state_file), "--session-id", ""]) == 0
    assert run(["focus", "--state-file", str(state_file), "--session-id", "$missing"]) == 0
    assert fake_tmux.switched == []


def test_run_focus_switches_using_session_name(monkeypatch, tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    fake_tmux = FakeTmux()

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: AppConfig(session_preview_mode=SessionPreviewMode.LIVE),
    )
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(
        cli,
        "load_runtime_state",
        lambda path: PickerRuntimeState(
            sessions=(
                SessionRuntimeState(session=make_alpha_session()),
                SessionRuntimeState(session=make_beta_session()),
            )
        ),
    )

    assert run(["focus", "--state-file", str(state_file), "--session-id", "$2"]) == 0
    assert fake_tmux.switched == ["beta"]


def test_tmux_server_facade_raises_on_tmux_command_failure(monkeypatch) -> None:
    server = FakeServer(
        FakeCommandResult(stderr=["no such session"], returncode=1),
    )
    monkeypatch.setattr(cli, "_target_client", lambda tmux_server: "client-1")
    facade = TmuxServerFacade(server)

    with pytest.raises(RuntimeError, match="no such session"):
        facade.switch_client("beta")


def test_target_client_wraps_libtmux_exceptions() -> None:
    class RaisingServer:
        def cmd(self, *args: str) -> FakeCommandResult:
            raise cli.libtmux_exc.LibTmuxException("boom")

    with pytest.raises(cli.TmuxCommandError, match="display-message -p"):
        cli._target_client(RaisingServer())


def test_tmux_option_wraps_libtmux_exceptions() -> None:
    class RaisingServer:
        def cmd(self, *args: str) -> FakeCommandResult:
            raise cli.libtmux_exc.LibTmuxException("boom")

    with pytest.raises(cli.TmuxCommandError, match="show-option -gvq @session-picker-preview"):
        cli._tmux_option(RaisingServer(), "@session-picker-preview")


def test_run_returns_non_zero_when_focus_switch_fails(
    monkeypatch,
    capsys,
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: AppConfig(session_preview_mode=SessionPreviewMode.LIVE),
    )
    monkeypatch.setattr(
        cli,
        "TmuxServerFacade",
        lambda server: SimpleNamespace(
            switch_client=lambda target: (_ for _ in ()).throw(
                cli.TmuxCommandError("tmux command failed: no such session"),
            ),
        ),
    )
    monkeypatch.setattr(
        cli,
        "load_runtime_state",
        lambda path: PickerRuntimeState(
            sessions=(
                SessionRuntimeState(session=make_alpha_session()),
                SessionRuntimeState(session=make_beta_session()),
            )
        ),
    )

    assert run(["focus", "--state-file", str(state_file), "--session-id", "$2"]) == 1
    assert "tmux command failed" in capsys.readouterr().err


def test_run_preview_renders_capture_mode_output(
    monkeypatch,
    capsys,
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    fake_tmux = FakeTmux()
    capture_requests: list[ProviderRequest] = []

    def fake_run_provider_command(definition, request: ProviderRequest) -> ProviderResponse:
        capture_requests.append(request)
        return ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Captured pane",
                    body="\npane line 1\npane line 2",
                ),
            )
        )

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: AppConfig(
            session_preview_mode=SessionPreviewMode.CAPTURE,
            secondary_git_hints=True,
        ),
    )
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(
        cli,
        "load_runtime_state",
        lambda path: make_runtime_state_for_preview(session=make_beta_session()),
    )
    monkeypatch.setattr(cli, "capture_pane_text", lambda tmux, pane_id: "pane line 1\npane line 2")
    monkeypatch.setattr(cli, "run_provider_command", fake_run_provider_command)

    assert run(["preview", "--state-file", str(state_file), "--session-id", "$2"]) == 0

    stdout = capsys.readouterr().out
    assert "Session: beta" in stdout
    assert "Captured pane:\npane line 1\npane line 2" in stdout
    assert capture_requests == [
        ProviderRequest(
            session=make_beta_session(),
            include_secondary_git_hints=False,
            captured_text="pane line 1\npane line 2",
        )
    ]


def test_run_preview_loads_state_once(monkeypatch, capsys, tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    fake_tmux = FakeTmux()
    load_calls: list[Path] = []

    def fake_load_runtime_state(path: Path) -> PickerRuntimeState:
        load_calls.append(path)
        return make_runtime_state_for_preview(session=make_beta_session())

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: AppConfig(session_preview_mode=SessionPreviewMode.CAPTURE),
    )
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "load_runtime_state", fake_load_runtime_state)
    monkeypatch.setattr(cli, "capture_pane_text", lambda tmux, pane_id: "captured")
    monkeypatch.setattr(
        cli,
        "run_provider_command",
        lambda definition, request: ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(title="Captured pane", body="\ncaptured"),
            )
        ),
    )
    monkeypatch.setattr(
        cli,
        "render_preview",
        lambda session_runtime, capture_response=None, **kwargs: "preview text",
    )

    assert run(["preview", "--state-file", str(state_file), "--session-id", "$2"]) == 0

    assert capsys.readouterr().out == "preview text\n"
    assert load_calls == [state_file]


def test_run_cancel_restores_history(monkeypatch) -> None:
    fake_tmux = FakeTmux()
    restored: list[tuple[object, object]] = []
    confirmed: list[str] = []
    dumped_runtime_states: list[PickerRuntimeState] = []

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(cli, "_load_config", lambda server: AppConfig())
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "build_all_session_info", lambda server: [make_alpha_session()])
    monkeypatch.setattr(
        cli,
        "attach_git_metadata",
        lambda session, include_secondary_git_hints: session,
    )
    monkeypatch.setattr(
        cli,
        "build_session_runtime_state",
        lambda session, config, registry: SessionRuntimeState(
            session=session,
            row_items=("runtime-alpha",),
        ),
    )
    monkeypatch.setattr(cli, "render_row", lambda session_runtime: " ".join(session_runtime.row_items))
    monkeypatch.setattr(
        cli,
        "dump_runtime_state",
        lambda path, runtime_state: dumped_runtime_states.append(runtime_state),
    )
    monkeypatch.setattr(cli, "build_fzf_command", lambda **kwargs: ["fzf"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="\n", stderr="", returncode=130),
    )
    monkeypatch.setattr(cli, "restore_original_history", lambda tmux, state: restored.append((tmux, state)))
    monkeypatch.setattr(
        cli,
        "confirm_session_switch",
        lambda tmux, state, target: confirmed.append(target),
    )

    assert run([]) == 0
    assert len(restored) == 1
    assert restored[0][0] is fake_tmux
    assert restored[0][1].original_session == "$1"
    assert restored[0][1].original_last_session == "$9"
    assert confirmed == []
    assert dumped_runtime_states == [
        PickerRuntimeState(
            sessions=(SessionRuntimeState(session=make_alpha_session(), row_items=("runtime-alpha",)),)
        )
    ]


def test_run_picker_failure_returns_non_zero_and_restores_history(
    monkeypatch,
    capsys,
) -> None:
    fake_tmux = FakeTmux()
    restored: list[tuple[object, object]] = []
    confirmed: list[str] = []

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(cli, "_load_config", lambda server: AppConfig())
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "build_all_session_info", lambda server: [make_alpha_session()])
    monkeypatch.setattr(
        cli,
        "attach_git_metadata",
        lambda session, include_secondary_git_hints: session,
    )
    monkeypatch.setattr(
        cli,
        "build_session_runtime_state",
        lambda session, config, registry: SessionRuntimeState(
            session=session,
            row_items=(session.name,),
        ),
    )
    monkeypatch.setattr(cli, "render_row", lambda session_runtime: " ".join(session_runtime.row_items))
    monkeypatch.setattr(cli, "dump_runtime_state", lambda path, runtime_state: None)
    monkeypatch.setattr(cli, "build_fzf_command", lambda **kwargs: ["fzf"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="", stderr="", returncode=2),
    )
    monkeypatch.setattr(cli, "restore_original_history", lambda tmux, state: restored.append((tmux, state)))
    monkeypatch.setattr(
        cli,
        "confirm_session_switch",
        lambda tmux, state, target: confirmed.append(target),
    )

    assert run([]) == 2

    assert len(restored) == 1
    assert confirmed == []
    assert "picker failed" in capsys.readouterr().err.lower()


def test_run_missing_picker_executable_returns_non_zero(
    monkeypatch,
    capsys,
) -> None:
    fake_tmux = FakeTmux()
    restored: list[tuple[object, object]] = []

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(cli, "_load_config", lambda server: AppConfig())
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "build_all_session_info", lambda server: [make_alpha_session()])
    monkeypatch.setattr(
        cli,
        "attach_git_metadata",
        lambda session, include_secondary_git_hints: session,
    )
    monkeypatch.setattr(
        cli,
        "build_session_runtime_state",
        lambda session, config, registry: SessionRuntimeState(
            session=session,
            row_items=(session.name,),
        ),
    )
    monkeypatch.setattr(cli, "render_row", lambda session_runtime: " ".join(session_runtime.row_items))
    monkeypatch.setattr(cli, "dump_runtime_state", lambda path, runtime_state: None)
    monkeypatch.setattr(cli, "build_fzf_command", lambda **kwargs: ["missing-fzf"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("missing-fzf")),
    )
    monkeypatch.setattr(cli, "restore_original_history", lambda tmux, state: restored.append((tmux, state)))

    assert run([]) == 1

    assert len(restored) == 1
    assert "missing-fzf" in capsys.readouterr().err


def test_run_returns_non_zero_for_invalid_tmux_options(
    monkeypatch,
    capsys,
) -> None:
    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: (_ for _ in ()).throw(
            ValueError("Invalid session preview mode: 'hover'"),
        ),
    )

    assert run([]) == 1
    assert "Invalid session preview mode" in capsys.readouterr().err


def test_run_selection_confirms_switch(monkeypatch) -> None:
    fake_tmux = FakeTmux()
    restored: list[tuple[object, object]] = []
    confirmations: list[tuple[object, object, str]] = []

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(cli, "_load_config", lambda server: AppConfig())
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(
        cli,
        "build_all_session_info",
        lambda server: [make_alpha_session(), make_beta_session()],
    )
    monkeypatch.setattr(
        cli,
        "attach_git_metadata",
        lambda session, include_secondary_git_hints: session,
    )
    monkeypatch.setattr(
        cli,
        "build_session_runtime_state",
        lambda session, config, registry: SessionRuntimeState(
            session=session,
            row_items=(f"row-{session.name}",),
        ),
    )
    monkeypatch.setattr(cli, "render_row", lambda session_runtime: " ".join(session_runtime.row_items))
    monkeypatch.setattr(cli, "dump_runtime_state", lambda path, runtime_state: None)
    monkeypatch.setattr(cli, "build_fzf_command", lambda **kwargs: ["fzf"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="query\n$2\trow-beta\n", returncode=0),
    )
    monkeypatch.setattr(cli, "restore_original_history", lambda tmux, state: restored.append((tmux, state)))
    monkeypatch.setattr(
        cli,
        "confirm_session_switch",
        lambda tmux, state, target: confirmations.append((tmux, state, target)),
    )

    assert run([]) == 0
    assert restored == []
    assert len(confirmations) == 1
    assert confirmations[0][0] is fake_tmux
    assert confirmations[0][1].original_session == "$1"
    assert confirmations[0][1].original_last_session == "$9"
    assert confirmations[0][2] == "beta"


def test_run_builds_runtime_state_from_builtin_provider_responses(monkeypatch) -> None:
    session = make_alpha_session()

    class FakeRegistry:
        def get(self, provider_id: str):
            return SimpleNamespace(provider_id=provider_id)

    responses = {
        "builtin.session-name": ProviderResponse(
            row_items=("alpha",),
            preview_sections=(
                ProviderPreviewSection(
                    title="Session",
                    body="alpha\n\nActive window: @1",
                ),
            ),
        ),
        "builtin.cwd": ProviderResponse(row_items=("project-alpha",)),
        "builtin.git": ProviderResponse(
            row_items=("main",),
            preview_sections=(
                ProviderPreviewSection(
                    title="Repo",
                    body="project-alpha\nBranch: main",
                ),
                ProviderPreviewSection(
                    title="Other repos",
                    body="\n- project-gamma: release",
                ),
            ),
        ),
        "builtin.windows": ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Windows",
                    body="\n* Window @1 dev",
                ),
            )
        ),
    }

    monkeypatch.setattr(cli, "default_provider_registry", lambda: FakeRegistry())
    monkeypatch.setattr(
        cli,
        "run_provider_command",
        lambda definition, request: responses[definition.provider_id],
    )

    runtime_state = cli.build_session_runtime_state(
        session,
        AppConfig(show_cwd=True, show_branch=True, secondary_git_hints=True),
        cli.default_provider_registry(),
    )

    assert runtime_state.row_items == ("alpha", "project-alpha", "main")
    assert runtime_state.eager_preview_sections == (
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
            provider_id="builtin.git",
            title="Other repos",
            body="\n- project-gamma: release",
        ),
        PreviewSection(
            provider_id="builtin.windows",
            title="Windows",
            body="\n* Window @1 dev",
        ),
    )


def test_run_discovers_trusted_manifest_row_providers_and_stores_preview_plan(
    monkeypatch,
) -> None:
    fake_tmux = FakeTmux()
    dumped_runtime_states: list[PickerRuntimeState] = []
    trusted_provider = ProviderDefinition(
        provider_id="demo.workspace",
        title="Workspace tag",
        capabilities=frozenset(
            {
                ProviderCapability.ROW,
                ProviderCapability.PREVIEW,
            }
        ),
        command=("demo-provider", "workspace"),
    )
    trusted_manifest = ProviderManifest(
        manifest_path=Path("/tmp/work/.tmux-session-picker.json"),
        canonical_path=Path("/tmp/work/.tmux-session-picker.json"),
        digest="trusted-digest",
        providers=(trusted_provider,),
    )

    responses = {
        "builtin.session-name": ProviderResponse(
            row_items=("alpha",),
            preview_sections=(
                ProviderPreviewSection(
                    title="Session",
                    body="alpha\n\nActive window: @1",
                ),
            ),
        ),
        "builtin.cwd": ProviderResponse(row_items=("project-alpha",)),
        "builtin.git": ProviderResponse(
            row_items=("main",),
            preview_sections=(
                ProviderPreviewSection(
                    title="Repo",
                    body="project-alpha\nBranch: main",
                ),
            ),
        ),
        "builtin.windows": ProviderResponse(
            preview_sections=(
                ProviderPreviewSection(
                    title="Windows",
                    body="\n* Window @1 dev",
                ),
            ),
        ),
        "demo.workspace": ProviderResponse(row_items=("workspace-tag",)),
    }

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(cli, "_load_config", lambda server: AppConfig())
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "build_all_session_info", lambda server: [make_alpha_session()])
    monkeypatch.setattr(
        cli,
        "attach_git_metadata",
        lambda session, include_secondary_git_hints: session,
    )
    monkeypatch.setattr(
        cli,
        "discover_provider_manifests",
        lambda pane_cwds: ProviderManifestDiscovery(manifests=(trusted_manifest,)),
    )
    monkeypatch.setattr(
        cli,
        "_load_manifest_trust_store",
        lambda: cli.InMemoryManifestTrustStore((trusted_manifest.trust_key,)),
    )
    monkeypatch.setattr(
        cli,
        "run_provider_command",
        lambda definition, request: responses[definition.provider_id],
    )
    monkeypatch.setattr(cli, "render_row", lambda session_runtime: " ".join(session_runtime.row_items))
    monkeypatch.setattr(
        cli,
        "dump_runtime_state",
        lambda path, runtime_state: dumped_runtime_states.append(runtime_state),
    )
    monkeypatch.setattr(cli, "build_fzf_command", lambda **kwargs: ["fzf"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="\n", stderr="", returncode=130),
    )
    monkeypatch.setattr(cli, "restore_original_history", lambda tmux, state: None)
    monkeypatch.setattr(cli, "confirm_session_switch", lambda tmux, state, target: None)

    assert run([]) == 0

    assert dumped_runtime_states == [
        PickerRuntimeState(
            sessions=(
                SessionRuntimeState(
                    session=make_alpha_session(),
                    row_items=("alpha", "project-alpha", "main", "workspace-tag"),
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
                            body="\n* Window @1 dev",
                        ),
                    ),
                    preview_provider_definitions=(trusted_provider,),
                ),
            ),
        )
    ]


def test_run_records_manifest_health_for_invalid_and_untrusted_manifests(
    monkeypatch,
) -> None:
    fake_tmux = FakeTmux()
    dumped_runtime_states: list[PickerRuntimeState] = []
    untrusted_manifest = ProviderManifest(
        manifest_path=Path("/tmp/work/project/.tmux-session-picker.json"),
        canonical_path=Path("/tmp/work/project/.tmux-session-picker.json"),
        digest="rejected-digest",
        providers=(
            ProviderDefinition(
                provider_id="demo.untrusted",
                title="Rejected provider",
                capabilities=frozenset({ProviderCapability.PREVIEW}),
                command=("demo-provider", "rejected"),
            ),
        ),
    )
    invalid_failure = ProviderManifestLoadFailure(
        manifest_path=Path("/tmp/work/project/nested/.tmux-session-picker.json"),
        canonical_path=Path("/tmp/work/project/nested/.tmux-session-picker.json"),
        message="Manifest is not valid JSON",
    )

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(cli, "_load_config", lambda server: AppConfig())
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "build_all_session_info", lambda server: [make_alpha_session()])
    monkeypatch.setattr(
        cli,
        "attach_git_metadata",
        lambda session, include_secondary_git_hints: session,
    )
    monkeypatch.setattr(
        cli,
        "discover_provider_manifests",
        lambda pane_cwds: ProviderManifestDiscovery(
            manifests=(untrusted_manifest,),
            failures=(invalid_failure,),
        ),
    )
    monkeypatch.setattr(
        cli,
        "_load_manifest_trust_store",
        lambda: cli.InMemoryManifestTrustStore(),
    )
    monkeypatch.setattr(
        cli,
        "build_session_runtime_state",
        lambda session, config, registry: SessionRuntimeState(
            session=session,
            row_items=(session.name,),
        ),
    )
    monkeypatch.setattr(cli, "render_row", lambda session_runtime: " ".join(session_runtime.row_items))
    monkeypatch.setattr(
        cli,
        "dump_runtime_state",
        lambda path, runtime_state: dumped_runtime_states.append(runtime_state),
    )
    monkeypatch.setattr(cli, "build_fzf_command", lambda **kwargs: ["fzf"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="\n", stderr="", returncode=130),
    )
    monkeypatch.setattr(cli, "restore_original_history", lambda tmux, state: None)
    monkeypatch.setattr(cli, "confirm_session_switch", lambda tmux, state, target: None)

    assert run([]) == 0

    assert len(dumped_runtime_states) == 1
    assert dumped_runtime_states[0].manifest_health == (
        "invalid manifest: /tmp/work/project/nested/.tmux-session-picker.json: Manifest is not valid JSON",
        "untrusted manifest: /tmp/work/project/.tmux-session-picker.json",
    )


def test_run_trust_manifest_writes_expected_trust_key(
    tmp_path: Path,
    monkeypatch,
) -> None:
    manifest_path = tmp_path / ".tmux-session-picker.json"
    manifest_path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.preview",
                        "title": "Demo preview",
                        "capabilities": ["preview"],
                        "command": ["demo-provider", "preview"],
                    }
                ]
            }
        )
    )
    manifest = load_provider_manifest(manifest_path)
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "state"))
    monkeypatch.delenv(cli.MANIFEST_TRUST_STORE_ENV, raising=False)

    assert run(["trust-manifest", str(manifest_path)]) == 0

    trust_store_path = manifest_trust_store_path()
    assert trust_store_path == tmp_path / "state" / "tmux-session-picker" / "trusted-manifests.json"
    assert InMemoryManifestTrustStore.load(trust_store_path).trusted_keys == frozenset(
        {manifest.trust_key}
    )


def test_run_positions_initial_cursor_on_current_session(monkeypatch) -> None:
    fake_tmux = FakeTmux()

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(cli, "_load_config", lambda server: AppConfig())
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(
        cli,
        "build_all_session_info",
        lambda server: [make_alpha_session(), make_beta_session()],
    )
    monkeypatch.setattr(
        cli,
        "attach_git_metadata",
        lambda session, include_secondary_git_hints: session,
    )
    monkeypatch.setattr(
        cli,
        "build_session_runtime_state",
        lambda session, config, registry: SessionRuntimeState(
            session=session,
            row_items=(session.name,),
        ),
    )
    monkeypatch.setattr(cli, "render_row", lambda session_runtime: " ".join(session_runtime.row_items))
    monkeypatch.setattr(cli, "dump_runtime_state", lambda path, runtime_state: None)
    build_kwargs: dict[str, object] = {}

    def fake_build_fzf_command(**kwargs):
        build_kwargs.update(kwargs)
        return ["fzf"]

    monkeypatch.setattr(cli, "build_fzf_command", fake_build_fzf_command)
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="\n", returncode=130),
    )
    monkeypatch.setattr(cli, "restore_original_history", lambda tmux, state: None)
    monkeypatch.setattr(fake_tmux, "display_values", {"#{client_session}": "beta", "#{client_last_session}": "alpha"})

    assert run([]) == 0
    assert build_kwargs["initial_cursor_position"] == 2


def test_main_is_annotated_as_no_return() -> None:
    assert get_type_hints(main)["return"] is NoReturn


def test_python_m_cli_runs_module_entrypoint() -> None:
    repo_root = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    existing_pythonpath = env.get("PYTHONPATH")
    src_dir = repo_root / "src"
    env["PYTHONPATH"] = (
        str(src_dir)
        if not existing_pythonpath
        else f"{src_dir}{os.pathsep}{existing_pythonpath}"
    )

    completed = subprocess.run(
        [sys.executable, "-m", "tmux_session_picker.cli", "--help"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )

    assert completed.returncode == 0
    assert "preview" in completed.stdout
    assert "focus" in completed.stdout
