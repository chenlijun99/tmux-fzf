from __future__ import annotations

from argparse import ArgumentParser
from dataclasses import replace
from pathlib import Path
import os
import subprocess
import sys
import tempfile
from typing import NoReturn

import libtmux
from libtmux import exc as libtmux_exc

from tmux_session_picker.config import AppConfig, SessionPreviewMode, parse_options
from tmux_session_picker.picker import build_fzf_command, parse_selected_session_id
from tmux_session_picker.render_preview import render_preview
from tmux_session_picker.render_rows import render_row
from tmux_session_picker.session_preview import (
    HistoryRestoreError,
    PreviewState,
    capture_pane_text,
    confirm_session_switch,
    restore_original_history,
)
from tmux_session_picker.state_store import dump_state, load_state
from tmux_session_picker.tmux_state import attach_git_metadata, build_all_session_info

PICKER_CANCEL_EXIT_CODE = 130


class TmuxCommandError(RuntimeError):
    """Raised when a tmux command fails."""


def _checked_server_cmd(server: libtmux.Server, *command: str) -> libtmux.common.tmux_cmd:
    try:
        result = server.cmd(*command)
    except libtmux_exc.TmuxCommandNotFound as exc:
        raise TmuxCommandError("tmux command not found") from exc
    except libtmux_exc.LibTmuxException as exc:
        raise TmuxCommandError(
            f"tmux command failed: {' '.join(command)}: {exc}",
        ) from exc

    if result.returncode != 0:
        detail = result.stderr[0] if result.stderr else "unknown tmux error"
        raise TmuxCommandError(
            f"tmux command failed: {' '.join(command)}: {detail}",
        )
    return result


class TmuxServerFacade:
    def __init__(self, server: libtmux.Server) -> None:
        self._server = server
        self._target_client = _target_client(server)

    def _run(self, *command: str) -> libtmux.common.tmux_cmd:
        return _checked_server_cmd(self._server, *command)

    def display(self, variable: str) -> str:
        command = ["display-message", "-p"]
        if self._target_client:
            command.extend(["-c", self._target_client])
        command.append(variable)
        return "".join(self._run(*command).stdout).strip()

    def switch_client(self, target_session: str) -> None:
        command = ["switch-client"]
        if self._target_client:
            command.extend(["-c", self._target_client])
        command.extend(["-t", target_session])
        self._run(*command)

    def capture_pane(self, pane_id: str) -> str:
        return "".join(self._run("capture-pane", "-p", "-t", pane_id).stdout)


def _server_from_env() -> libtmux.Server:
    try:
        socket_name = os.environ.get("TMUX_SESSION_PICKER_SOCKET_NAME")
        if socket_name:
            return libtmux.Server(socket_name=socket_name)
        return libtmux.Server()
    except libtmux_exc.TmuxCommandNotFound as exc:
        raise TmuxCommandError("tmux command not found") from exc
    except libtmux_exc.LibTmuxException as exc:
        raise TmuxCommandError(f"failed to connect to tmux: {exc}") from exc


def _target_client(server: libtmux.Server) -> str | None:
    override = os.environ.get("TMUX_SESSION_PICKER_TARGET_CLIENT")
    if override:
        return override
    result = _checked_server_cmd(server, "display-message", "-p", "#{client_name}")
    output = "".join(result.stdout).strip()
    return output or None


def _tmux_option(server: libtmux.Server, name: str) -> str | None:
    result = _checked_server_cmd(server, "show-option", "-gvq", name)
    output = "".join(result.stdout).strip()
    return output or None


def _load_config(server: libtmux.Server) -> AppConfig:
    return parse_options(
        {
            "@session-picker-picker-cmd": _tmux_option(
                server,
                "@session-picker-picker-cmd",
            ),
            "@session-picker-popup-width": _tmux_option(
                server,
                "@session-picker-popup-width",
            ),
            "@session-picker-popup-height": _tmux_option(
                server,
                "@session-picker-popup-height",
            ),
            "@session-picker-preview": _tmux_option(server, "@session-picker-preview"),
            "@session-picker-session-preview-mode": _tmux_option(
                server,
                "@session-picker-session-preview-mode",
            ),
            "@session-picker-secondary-git-hints": _tmux_option(
                server,
                "@session-picker-secondary-git-hints",
            ),
            "@session-picker-show-cwd": _tmux_option(server, "@session-picker-show-cwd"),
            "@session-picker-show-branch": _tmux_option(
                server,
                "@session-picker-show-branch",
            ),
        }
    )


def build_preview_text(
    *,
    state_file: Path,
    session_id: str,
    include_secondary_git_hints: bool,
    capture_text: str | None,
) -> str:
    if not session_id:
        return ""
    sessions = {session.session_id: session for session in load_state(state_file)}
    if session_id not in sessions:
        return ""
    return render_preview(
        sessions[session_id],
        include_secondary_git_hints,
        capture_text,
    )


def _initial_cursor_position(
    sessions: list,
    current_session_name: str,
) -> int | None:
    for index, session in enumerate(sessions, start=1):
        if session.name == current_session_name:
            return index
    return None


def run(argv: list[str] | None = None) -> int:
    parser = ArgumentParser()
    subparsers = parser.add_subparsers(dest="command", required=False)

    preview_parser = subparsers.add_parser("preview")
    preview_parser.add_argument("--state-file", type=Path, required=True)
    preview_parser.add_argument("--session-id", required=True)
    preview_parser.add_argument(
        "--secondary-git-hints",
        choices=("on", "off"),
        default="off",
    )

    focus_parser = subparsers.add_parser("focus")
    focus_parser.add_argument("--state-file", type=Path, required=True)
    focus_parser.add_argument("--session-id", required=True)

    args = parser.parse_args(argv)
    try:
        server = _server_from_env()
        config = _load_config(server)
        picker_cmd = os.environ.get("TMUX_SESSION_PICKER_PICKER_CMD")
        if picker_cmd:
            config = replace(config, picker_cmd=picker_cmd)
        tmux = TmuxServerFacade(server)

        if args.command == "preview":
            sessions = {session.session_id: session for session in load_state(args.state_file)}
            if not args.session_id or args.session_id not in sessions:
                print("")
                return 0
            capture_text = None
            if config.session_preview_mode is SessionPreviewMode.CAPTURE:
                capture_text = capture_pane_text(tmux, sessions[args.session_id].active_pane_id)
            print(
                render_preview(
                    sessions[args.session_id],
                    args.secondary_git_hints == "on",
                    capture_text,
                )
            )
            return 0

        if args.command == "focus":
            sessions = {session.session_id: session for session in load_state(args.state_file)}
            if config.session_preview_mode is SessionPreviewMode.LIVE and args.session_id in sessions:
                tmux.switch_client(sessions[args.session_id].name)
            return 0

        sessions = [
            attach_git_metadata(
                session,
                include_secondary_git_hints=config.secondary_git_hints,
            )
            for session in build_all_session_info(server)
        ]
        current_session_name = tmux.display("#{client_session}")
        session_names_by_id = {session.session_id: session.name for session in sessions}
        rows = [f"{session.session_id}\t{render_row(session, config)}" for session in sessions]
        state = PreviewState(
            original_session=current_session_name,
            original_last_session=tmux.display("#{client_last_session}"),
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            state_file = Path(tmp_dir) / "sessions.json"
            dump_state(state_file, sessions)
            command = build_fzf_command(
                config=config,
                state_file=state_file,
                executable="tmux-session-picker",
                initial_cursor_position=_initial_cursor_position(
                    sessions,
                    current_session_name,
                ),
            )
            try:
                result = subprocess.run(
                    command,
                    input="\n".join(rows),
                    text=True,
                    capture_output=True,
                    check=False,
                    env={
                        **os.environ,
                        "TMUX_SESSION_PICKER_STATE_FILE": str(state_file),
                    },
                )
            except FileNotFoundError:
                restore_original_history(tmux, state)
                print(f"picker command not found: {command[0]}", file=sys.stderr)
                return 1

        if result.returncode == PICKER_CANCEL_EXIT_CODE:
            restore_original_history(tmux, state)
            return 0
        if result.returncode != 0:
            restore_original_history(tmux, state)
            print(f"picker failed with exit code {result.returncode}", file=sys.stderr)
            return result.returncode

        selected_session_id = parse_selected_session_id(result.stdout)
        if selected_session_id is None:
            restore_original_history(tmux, state)
            return 0

        confirm_session_switch(
            tmux,
            state,
            session_names_by_id.get(selected_session_id, selected_session_id),
        )
        return 0
    except (HistoryRestoreError, TmuxCommandError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> NoReturn:
    raise SystemExit(run(argv))


if __name__ == "__main__":
    main()
