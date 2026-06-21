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
from tmux_session_picker.models import SessionInfo
from tmux_session_picker.picker import build_fzf_command, parse_selected_session_id
from tmux_session_picker.provider_discovery import (
    discover_provider_manifests,
    load_provider_manifest,
)
from tmux_session_picker.provider_handlers import (
    builtin_provider_subcommands,
    handle_builtin_provider,
)
from tmux_session_picker.provider_models import (
    PickerRuntimeState,
    PreviewSection,
    ProviderCapability,
    ProviderRequest,
    ProviderResponse,
    SessionRuntimeState,
)
from tmux_session_picker.provider_registry import ProviderRegistry, default_provider_registry
from tmux_session_picker.provider_runtime import (
    InMemoryManifestTrustStore,
    MANIFEST_TRUST_STORE_ENV,
    ProviderExecutionError,
    filter_trusted_manifests,
    manifest_provider_definitions,
    manifest_trust_store_path,
    run_provider_command,
)
from tmux_session_picker.render_preview import render_preview
from tmux_session_picker.render_rows import render_row
from tmux_session_picker.session_preview import (
    HistoryRestoreError,
    PreviewState,
    capture_pane_text,
    confirm_session_switch,
    restore_original_history,
)
from tmux_session_picker.state_store import dump_runtime_state, load_runtime_state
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
    runtime_state: PickerRuntimeState | None = None,
) -> str:
    if not session_id:
        return ""
    if runtime_state is None:
        runtime_state = load_runtime_state(state_file)
    sessions = {
        session_runtime.session_id: session_runtime
        for session_runtime in runtime_state.sessions
    }
    if session_id not in sessions:
        return ""
    session_runtime = sessions[session_id]
    request = ProviderRequest(
        session=session_runtime.session,
        include_secondary_git_hints=include_secondary_git_hints,
    )
    lazy_preview_sections = tuple(
        section
        for definition in session_runtime.preview_provider_definitions
        for section in _preview_sections(
            definition.provider_id,
            run_provider_command(definition, request),
        )
    )
    capture_response = None
    if capture_text is not None:
        registry = default_provider_registry()
        capture_response = run_provider_command(
            registry.get("builtin.capture"),
            ProviderRequest(
                session=session_runtime.session,
                include_secondary_git_hints=include_secondary_git_hints,
                captured_text=capture_text,
            ),
        )
    return render_preview(
        session_runtime,
        capture_response,
        lazy_preview_sections=lazy_preview_sections,
    )


def _initial_cursor_position(
    sessions: list[SessionInfo],
    current_session_name: str,
) -> int | None:
    for index, session in enumerate(sessions, start=1):
        if session.name == current_session_name:
            return index
    return None


def _run_provider_subcommand(provider_name: str, request_file: Path) -> int:
    request = ProviderRequest.from_path(request_file)
    response = handle_builtin_provider(provider_name, request)
    print(response.to_json())
    return 0


def _preview_sections(
    provider_id: str,
    response: ProviderResponse,
) -> tuple[PreviewSection, ...]:
    return tuple(
        PreviewSection(
            provider_id=provider_id,
            title=section.title,
            body=section.body,
        )
        for section in response.preview_sections
    )


def _load_manifest_trust_store() -> InMemoryManifestTrustStore:
    return InMemoryManifestTrustStore.load(manifest_trust_store_path())


def _session_manifest_discovery(session: SessionInfo):
    return discover_provider_manifests(
        pane.cwd
        for window in session.windows
        for pane in window.panes
    )


def _manifest_context_for_session(
    session: SessionInfo,
    base_registry: ProviderRegistry,
    trust_store: InMemoryManifestTrustStore,
) -> tuple[ProviderRegistry, tuple[str, ...]]:
    discovery = _session_manifest_discovery(session)
    trusted_selection = filter_trusted_manifests(discovery.manifests, trust_store)
    health_entries = [
        f"invalid manifest: {failure.canonical_path}: {failure.message}"
        for failure in discovery.failures
    ]
    health_entries.extend(
        f"untrusted manifest: {manifest.canonical_path}"
        for manifest in trusted_selection.rejected_manifests
    )
    trusted_definitions = manifest_provider_definitions(
        trusted_selection.trusted_manifests
    )
    if not trusted_definitions:
        return base_registry, tuple(health_entries)
    return (
        ProviderRegistry.from_definitions(
            (
                *base_registry.providers.values(),
                *trusted_definitions,
            )
        ),
        tuple(health_entries),
    )


def _registry_provider_definitions(registry: ProviderRegistry) -> tuple:
    providers = getattr(registry, "providers", None)
    if providers is None:
        return ()
    return tuple(providers.values())


def build_session_runtime_state(
    session: SessionInfo,
    config: AppConfig,
    registry: ProviderRegistry,
) -> SessionRuntimeState:
    request = ProviderRequest(
        session=session,
        include_secondary_git_hints=config.secondary_git_hints,
    )
    session_name_response = run_provider_command(
        registry.get("builtin.session-name"),
        request,
    )
    git_response = run_provider_command(
        registry.get("builtin.git"),
        request,
    )
    windows_response = run_provider_command(
        registry.get("builtin.windows"),
        request,
    )

    row_items = list(session_name_response.row_items)
    if config.show_cwd:
        row_items.extend(
            run_provider_command(
                registry.get("builtin.cwd"),
                request,
            ).row_items
        )
    if config.show_branch:
        row_items.extend(git_response.row_items)

    eager_preview_sections = [
        *_preview_sections("builtin.session-name", session_name_response),
        *_preview_sections("builtin.git", git_response),
        *_preview_sections("builtin.windows", windows_response),
    ]
    registry_definitions = _registry_provider_definitions(registry)
    preview_provider_definitions = tuple(
        definition
        for definition in registry_definitions
        if not definition.is_builtin
        and definition.supports(ProviderCapability.PREVIEW)
    )
    for definition in registry_definitions:
        if definition.is_builtin or not definition.supports(ProviderCapability.ROW):
            continue
        row_items.extend(run_provider_command(definition, request).row_items)

    return SessionRuntimeState(
        session=session,
        row_items=tuple(row_items),
        eager_preview_sections=tuple(eager_preview_sections),
        preview_provider_definitions=preview_provider_definitions,
    )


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

    provider_parser = subparsers.add_parser("provider")
    provider_parser.add_argument("name", choices=builtin_provider_subcommands())
    provider_parser.add_argument("--request-file", type=Path, required=True)

    trust_manifest_parser = subparsers.add_parser("trust-manifest")
    trust_manifest_parser.add_argument("path", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "provider":
            return _run_provider_subcommand(args.name, args.request_file)

        if args.command == "trust-manifest":
            manifest = load_provider_manifest(args.path)
            trust_store_path = manifest_trust_store_path()
            trust_store = InMemoryManifestTrustStore.load(trust_store_path)
            trust_store.trust_manifest(manifest)
            trust_store.save(trust_store_path)
            print(f"trusted manifest: {manifest.canonical_path}")
            return 0

        server = _server_from_env()
        config = _load_config(server)
        picker_cmd = os.environ.get("TMUX_SESSION_PICKER_PICKER_CMD")
        if picker_cmd:
            config = replace(config, picker_cmd=picker_cmd)
        tmux = TmuxServerFacade(server)

        if args.command == "preview":
            runtime_state = load_runtime_state(args.state_file)
            runtime_sessions = {
                session_runtime.session_id: session_runtime
                for session_runtime in runtime_state.sessions
            }
            if not args.session_id or args.session_id not in runtime_sessions:
                print("")
                return 0
            capture_text = None
            if config.session_preview_mode is SessionPreviewMode.CAPTURE:
                capture_text = capture_pane_text(
                    tmux,
                    runtime_sessions[args.session_id].session.active_pane_id,
                )
            print(
                build_preview_text(
                    state_file=args.state_file,
                    session_id=args.session_id,
                    include_secondary_git_hints=args.secondary_git_hints == "on",
                    capture_text=capture_text,
                    runtime_state=runtime_state,
                )
            )
            return 0

        if args.command == "focus":
            runtime_sessions = {
                session_runtime.session_id: session_runtime
                for session_runtime in load_runtime_state(args.state_file).sessions
            }
            if (
                config.session_preview_mode is SessionPreviewMode.LIVE
                and args.session_id in runtime_sessions
            ):
                tmux.switch_client(runtime_sessions[args.session_id].session.name)
            return 0

        sessions = [
            attach_git_metadata(
                session,
                include_secondary_git_hints=config.secondary_git_hints,
            )
            for session in build_all_session_info(server)
        ]
        registry = default_provider_registry()
        trust_store = _load_manifest_trust_store()
        runtime_sessions = []
        manifest_health_entries: list[str] = []
        for session in sessions:
            session_registry, session_manifest_health = _manifest_context_for_session(
                session,
                registry,
                trust_store,
            )
            manifest_health_entries.extend(session_manifest_health)
            runtime_sessions.append(
                build_session_runtime_state(
                    session,
                    config,
                    session_registry,
                )
            )
        manifest_health = tuple(dict.fromkeys(manifest_health_entries))
        current_session_name = tmux.display("#{client_session}")
        session_names_by_id = {
            session_runtime.session_id: session_runtime.session.name
            for session_runtime in runtime_sessions
        }
        rows = [
            f"{session_runtime.session_id}\t{render_row(session_runtime)}"
            for session_runtime in runtime_sessions
        ]
        state = PreviewState(
            original_session=current_session_name,
            original_last_session=tmux.display("#{client_last_session}"),
        )

        with tempfile.TemporaryDirectory() as tmp_dir:
            state_file = Path(tmp_dir) / "sessions.json"
            dump_runtime_state(
                state_file,
                PickerRuntimeState(
                    sessions=tuple(runtime_sessions),
                    manifest_health=manifest_health,
                ),
            )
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
    except (HistoryRestoreError, ProviderExecutionError, TmuxCommandError, ValueError) as exc:
        print(str(exc), file=sys.stderr)
        return 1


def main(argv: list[str] | None = None) -> NoReturn:
    raise SystemExit(run(argv))


if __name__ == "__main__":
    main()
