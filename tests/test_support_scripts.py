from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
import os
from pathlib import Path
import shlex
import stat
import subprocess
import sys


def _load_module(relative_path: str, module_name: str):
    path = Path(__file__).resolve().parents[1] / relative_path
    spec = spec_from_file_location(module_name, path)
    assert spec is not None
    assert spec.loader is not None
    module = module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_picker_cmd_quotes_paths_with_spaces() -> None:
    tmux_test_server = _load_module(
        "tests/support/tmux_test_server.py",
        "tmux_test_server_support",
    )

    command = tmux_test_server._picker_cmd(
        "/tmp/fake picker dir/fake picker backend.py",
        "focus-beta,cancel",
    )

    assert shlex.split(command) == [
        sys.executable,
        "/tmp/fake picker dir/fake picker backend.py",
        "--scenario",
        "focus-beta,cancel",
        "--executable",
        sys.executable,
    ]


def test_fake_picker_backend_uses_env_state_file(monkeypatch, tmp_path: Path) -> None:
    fake_picker_backend = _load_module(
        "tests/support/fake_picker_backend.py",
        "fake_picker_backend_support",
    )
    state_file = tmp_path / "dir with spaces" / "state.json"
    commands: list[list[str]] = []

    def fake_run(command: list[str], check: bool) -> None:
        assert check is True
        commands.append(command)

    monkeypatch.setenv("TMUX_SESSION_PICKER_STATE_FILE", str(state_file))
    monkeypatch.setattr(
        fake_picker_backend.sys,
        "argv",
        [
            "fake_picker_backend.py",
            "--scenario",
            "focus-beta,cancel",
            "--executable",
            sys.executable,
        ],
    )
    monkeypatch.setattr(
        fake_picker_backend.sys,
        "stdin",
        StringIO("$1\talpha  alpha\n$2\tbeta  beta\n"),
    )
    monkeypatch.setattr(fake_picker_backend.subprocess, "run", fake_run)

    assert fake_picker_backend.main() == 0
    assert commands == [
        [
            sys.executable,
            "-m",
            "tmux_session_picker.cli",
            "focus",
            "--state-file",
            str(state_file),
            "--session-id",
            "$2",
        ]
    ]


def test_tmux_plugin_entrypoint_is_shell_executable_and_minimal() -> None:
    launcher_path = Path(__file__).resolve().parents[1] / "tmux-session-picker.tmux"
    launcher = launcher_path.read_text()

    assert launcher.startswith("#!/usr/bin/env bash")
    assert 'CURRENT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"' in launcher
    assert 'tmux bind-key f run-shell "sh \\"$CURRENT_DIR/scripts/launch_popup.sh\\""' in launcher
    assert launcher_path.stat().st_mode & stat.S_IXUSR


def test_popup_launcher_contains_popup_and_executable_resolution_logic() -> None:
    launcher = (
        Path(__file__).resolve().parents[1] / "scripts" / "launch_popup.sh"
    ).read_text()

    assert 'tmux show-option -gvq @session-picker-popup-width' in launcher
    assert 'tmux show-option -gvq @session-picker-popup-height' in launcher
    assert 'tmux show-option -gvq @session-picker-executable' in launcher
    assert '$HOME/.local/bin/tmux-session-picker' in launcher
    assert 'tmux set-environment -g TMUX_SESSION_PICKER_EXECUTABLE "$SESSION_PICKER_EXECUTABLE"' in launcher
    assert 'tmux set-environment -g TMUX_SESSION_PICKER_PROJECT_SRC "$PROJECT_SRC"' in launcher
    assert 'PYTHONPATH="$TMUX_SESSION_PICKER_PROJECT_SRC${PYTHONPATH:+:$PYTHONPATH}"' in launcher
    assert 'tmux display-popup -E -w "$POPUP_WIDTH" -h "$POPUP_HEIGHT"' in launcher


def test_tmux_plugin_entrypoint_registers_binding_when_executed(tmp_path: Path) -> None:
    tmux_test_server = _load_module(
        "tests/support/tmux_test_server.py",
        "tmux_test_server_support",
    )
    launcher = Path(__file__).resolve().parents[1] / "tmux-session-picker.tmux"
    socket_name = f"tmux-session-picker-test-entrypoint-{tmp_path.name}"
    wrapper_dir = tmp_path / "bin"
    wrapper_dir.mkdir()
    wrapper = wrapper_dir / "tmux"
    wrapper.write_text(
        "#!/bin/sh\n"
        f"exec {shlex.quote(str(tmux_test_server.TMUX_BIN))} "
        f"-L {shlex.quote(socket_name)} -f /dev/null \"$@\"\n"
    )
    wrapper.chmod(0o755)

    subprocess.run(
        [
            str(tmux_test_server.TMUX_BIN),
            "-L",
            socket_name,
            "-f",
            "/dev/null",
            "new-session",
            "-d",
            "-s",
            "test",
        ],
        capture_output=True,
        text=True,
        check=True,
    )
    try:
        completed = subprocess.run(
            [str(launcher)],
            capture_output=True,
            text=True,
            check=False,
            env={
                **os.environ,
                "PATH": f"{wrapper_dir}:{os.environ.get('PATH', '')}",
                "TMUX": "",
            },
        )

        assert completed.returncode == 0, completed.stderr

    finally:
        subprocess.run(
            [
                str(tmux_test_server.TMUX_BIN),
                "-L",
                socket_name,
                "-f",
                "/dev/null",
                "kill-server",
            ],
            capture_output=True,
            text=True,
            check=False,
        )
