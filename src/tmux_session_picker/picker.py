from __future__ import annotations

from pathlib import Path
import shlex

from tmux_session_picker.config import AppConfig, SessionPreviewMode


def parse_selected_session_id(output: str) -> str | None:
    for line in reversed(output.splitlines()):
        if not line.strip() or "\t" not in line:
            continue
        session_id = line.split("\t", 1)[0].strip()
        if session_id:
            return session_id
    return None


def build_fzf_command(
    *,
    config: AppConfig,
    state_file: Path,
    executable: str,
    initial_cursor_position: int | None = None,
) -> list[str]:
    preview_cmd = (
        f"{shlex.quote(executable)} preview --state-file {shlex.quote(str(state_file))} "
        f"--session-id {{1}} --secondary-git-hints {'on' if config.secondary_git_hints else 'off'}"
    )
    command = [
        *shlex.split(config.picker_cmd),
        "--delimiter",
        "\t",
        "--with-nth",
        "2..",
        "--layout=reverse",
    ]

    if config.preview_enabled:
        command.extend(["--preview", preview_cmd])

    if initial_cursor_position is not None and initial_cursor_position > 0:
        command.extend(["--bind", f"load:pos({initial_cursor_position})"])

    if config.session_preview_mode is SessionPreviewMode.LIVE:
        focus_cmd = (
            f"{shlex.quote(executable)} focus --state-file {shlex.quote(str(state_file))} "
            "--session-id {1}"
        )
        command.extend(["--bind", f"focus:execute-silent({focus_cmd})"])

    return command
