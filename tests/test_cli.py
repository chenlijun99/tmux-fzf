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
from tmux_session_picker.state_store import dump_state, load_state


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


def test_state_store_round_trips_sessions(tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    session = make_alpha_session()
    dump_state(state_file, [session])

    restored = load_state(state_file)

    assert restored == [session]


def test_build_preview_text_uses_requested_session_and_preview_options(
    tmp_path: Path,
) -> None:
    state_file = tmp_path / "state.json"
    dump_state(state_file, [make_alpha_session(), make_beta_session()])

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
    monkeypatch.setattr(cli, "load_state", lambda path: [make_alpha_session()])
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
    monkeypatch.setattr(cli, "load_state", lambda path: [make_alpha_session()])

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
    monkeypatch.setattr(cli, "load_state", lambda path: [make_alpha_session(), make_beta_session()])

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
    monkeypatch.setattr(cli, "load_state", lambda path: [make_alpha_session(), make_beta_session()])

    assert run(["focus", "--state-file", str(state_file), "--session-id", "$2"]) == 1
    assert "tmux command failed" in capsys.readouterr().err


def test_run_preview_renders_capture_mode_output(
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
        lambda server: AppConfig(
            session_preview_mode=SessionPreviewMode.CAPTURE,
            secondary_git_hints=True,
        ),
    )
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "load_state", lambda path: [make_beta_session()])
    monkeypatch.setattr(cli, "capture_pane_text", lambda tmux, pane_id: "pane line 1\npane line 2")

    assert run(["preview", "--state-file", str(state_file), "--session-id", "$2"]) == 0

    stdout = capsys.readouterr().out
    assert "Session: beta" in stdout
    assert "Captured pane:\npane line 1\npane line 2" in stdout


def test_run_preview_loads_state_once(monkeypatch, capsys, tmp_path: Path) -> None:
    state_file = tmp_path / "state.json"
    fake_tmux = FakeTmux()
    load_calls: list[Path] = []

    def fake_load_state(path: Path) -> list[SessionInfo]:
        load_calls.append(path)
        return [make_beta_session()]

    monkeypatch.setattr(cli.libtmux, "Server", lambda: object())
    monkeypatch.setattr(
        cli,
        "_load_config",
        lambda server: AppConfig(session_preview_mode=SessionPreviewMode.CAPTURE),
    )
    monkeypatch.setattr(cli, "TmuxServerFacade", lambda server: fake_tmux)
    monkeypatch.setattr(cli, "load_state", fake_load_state)
    monkeypatch.setattr(cli, "capture_pane_text", lambda tmux, pane_id: "captured")
    monkeypatch.setattr(cli, "render_preview", lambda session, include_secondary, capture_text: "preview text")

    assert run(["preview", "--state-file", str(state_file), "--session-id", "$2"]) == 0

    assert capsys.readouterr().out == "preview text\n"
    assert load_calls == [state_file]


def test_run_cancel_restores_history(monkeypatch) -> None:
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
    monkeypatch.setattr(cli, "render_row", lambda session, config: session.name)
    monkeypatch.setattr(cli, "dump_state", lambda path, sessions: None)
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
    monkeypatch.setattr(cli, "render_row", lambda session, config: session.name)
    monkeypatch.setattr(cli, "dump_state", lambda path, sessions: None)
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
    monkeypatch.setattr(cli, "render_row", lambda session, config: session.name)
    monkeypatch.setattr(cli, "dump_state", lambda path, sessions: None)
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
    monkeypatch.setattr(cli, "render_row", lambda session, config: session.name)
    monkeypatch.setattr(cli, "dump_state", lambda path, sessions: None)
    monkeypatch.setattr(cli, "build_fzf_command", lambda **kwargs: ["fzf"])
    monkeypatch.setattr(
        cli.subprocess,
        "run",
        lambda *args, **kwargs: SimpleNamespace(stdout="query\n$2\tbeta\n", returncode=0),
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
    monkeypatch.setattr(cli, "render_row", lambda session, config: session.name)
    monkeypatch.setattr(cli, "dump_state", lambda path, sessions: None)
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
