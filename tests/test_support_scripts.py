from __future__ import annotations

from importlib.util import module_from_spec, spec_from_file_location
from io import StringIO
from pathlib import Path
import shlex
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


def test_tmux_launcher_uses_installed_executable_and_supplies_popup_defaults() -> None:
    launcher = (Path(__file__).resolve().parents[1] / "tmux-session-picker.tmux").read_text()

    assert 'bind-key f run-shell' in launcher
    assert 'tmux show-option -gvq @session-picker-popup-width' in launcher
    assert 'tmux show-option -gvq @session-picker-popup-height' in launcher
    assert 'SESSION_PICKER_EXECUTABLE=\\"#{@session-picker-executable}\\"' in launcher
    assert 'elif [ -x \\"$HOME/.local/bin/tmux-session-picker\\" ]; then' in launcher
    assert 'tmux-session-picker executable not found' in launcher
    assert 'tmux display-popup -E -w \\"\\$POPUP_WIDTH\\" -h \\"\\$POPUP_HEIGHT\\"' in launcher


def test_tmux_launcher_can_be_sourced_by_tmux() -> None:
    tmux_test_server = _load_module(
        "tests/support/tmux_test_server.py",
        "tmux_test_server_support",
    )
    launcher = Path(__file__).resolve().parents[1] / "tmux-session-picker.tmux"

    completed = subprocess.run(
        [
            str(tmux_test_server.TMUX_BIN),
            "-L",
            "tmux-session-picker-test-source",
            "-f",
            "/dev/null",
            "start-server",
            ";",
            "source-file",
            str(launcher),
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
