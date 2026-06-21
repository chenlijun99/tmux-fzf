from __future__ import annotations

import json
from pathlib import Path

from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo
from tmux_session_picker.provider_models import (
    PickerRuntimeState,
    PreviewFragment,
    PreviewSection,
    ProviderCapability,
    ProviderDefinition,
    ProviderRunStatus,
    SessionRuntimeState,
)

STATE_STORE_VERSION = 2


def _git_info(data: dict[str, str] | None) -> GitInfo | None:
    if data is None:
        return None
    return GitInfo(
        repo_root=Path(data["repo_root"]),
        repo_name=data["repo_name"],
        branch=data["branch"],
    )


def _session_data(session: SessionInfo) -> dict[str, object]:
    return {
        "session_id": session.session_id,
        "name": session.name,
        "active_window_id": session.active_window_id,
        "active_pane_id": session.active_pane_id,
        "primary_git": _git_data(session.primary_git),
        "secondary_git": [_git_data(item) for item in session.secondary_git],
        "windows": [
            {
                "window_id": window.window_id,
                "name": window.name,
                "is_active": window.is_active,
                "panes": [
                    {
                        "pane_id": pane.pane_id,
                        "title": pane.title,
                        "cwd": str(pane.cwd),
                        "is_active": pane.is_active,
                        "git": _git_data(pane.git),
                    }
                    for pane in window.panes
                ],
            }
            for window in session.windows
        ],
    }


def _git_data(git: GitInfo | None) -> dict[str, str] | None:
    if git is None:
        return None
    return {
        "repo_root": str(git.repo_root),
        "repo_name": git.repo_name,
        "branch": git.branch,
    }


def _session_from_data(session_data: dict[str, object]) -> SessionInfo:
    windows = []
    for window_data in session_data["windows"]:
        panes = tuple(
            PaneInfo(
                pane_id=pane_data["pane_id"],
                title=pane_data["title"],
                cwd=Path(pane_data["cwd"]),
                is_active=pane_data["is_active"],
                git=_git_info(pane_data["git"]),
            )
            for pane_data in window_data["panes"]
        )
        windows.append(
            WindowInfo(
                window_id=window_data["window_id"],
                name=window_data["name"],
                panes=panes,
                is_active=window_data["is_active"],
            )
        )

    return SessionInfo(
        session_id=session_data["session_id"],
        name=session_data["name"],
        windows=tuple(windows),
        active_window_id=session_data["active_window_id"],
        active_pane_id=session_data["active_pane_id"],
        primary_git=_git_info(session_data["primary_git"]),
        secondary_git=tuple(
            _git_info(item)
            for item in session_data["secondary_git"]
            if item is not None
        ),
    )


def _preview_section_data(section: PreviewSection) -> dict[str, str]:
    return {
        "provider_id": section.provider_id,
        "title": section.title,
        "body": section.body,
    }


def _preview_section_from_data(data: dict[str, str]) -> PreviewSection:
    return PreviewSection(
        provider_id=data["provider_id"],
        title=data["title"],
        body=data["body"],
    )


def _preview_fragment_data(fragment: PreviewFragment) -> dict[str, object]:
    return {
        "provider_id": fragment.provider_id,
        "status": fragment.status.value,
        "sections": [_preview_section_data(section) for section in fragment.sections],
        "message": fragment.message,
    }


def _preview_fragment_from_data(data: dict[str, object]) -> PreviewFragment:
    return PreviewFragment(
        provider_id=data["provider_id"],
        status=ProviderRunStatus(data["status"]),
        sections=tuple(
            _preview_section_from_data(section_data)
            for section_data in data.get("sections", [])
        ),
        message=data.get("message", ""),
    )


def _provider_definition_data(definition: ProviderDefinition) -> dict[str, object]:
    return {
        "provider_id": definition.provider_id,
        "title": definition.title,
        "capabilities": sorted(
            capability.value for capability in definition.capabilities
        ),
        "command": list(definition.command),
        "is_builtin": definition.is_builtin,
    }


def _provider_definition_from_data(data: dict[str, object]) -> ProviderDefinition:
    capabilities = data.get("capabilities", [])
    is_builtin = data.get("is_builtin", False)
    if not isinstance(capabilities, list):
        raise ValueError("Provider definition capabilities must be a list")
    if not isinstance(is_builtin, bool):
        raise ValueError("Provider definition is_builtin must be a bool")
    return ProviderDefinition(
        provider_id=data["provider_id"],
        title=data["title"],
        capabilities=frozenset(
            ProviderCapability(capability)
            for capability in capabilities
        ),
        command=tuple(data.get("command", [])),
        is_builtin=is_builtin,
    )


def _session_runtime_data(session_runtime: SessionRuntimeState) -> dict[str, object]:
    return {
        "session": _session_data(session_runtime.session),
        "row_items": list(session_runtime.row_items),
        "eager_preview_sections": [
            _preview_section_data(section)
            for section in session_runtime.eager_preview_sections
        ],
        "preview_provider_definitions": [
            _provider_definition_data(definition)
            for definition in session_runtime.preview_provider_definitions
        ],
        "preview_fragments": {
            provider_id: _preview_fragment_data(fragment)
            for provider_id, fragment in session_runtime.preview_fragments.items()
        },
    }


def _session_runtime_from_data(data: dict[str, object]) -> SessionRuntimeState:
    return SessionRuntimeState(
        session=_session_from_data(data["session"]),
        row_items=tuple(data.get("row_items", [])),
        eager_preview_sections=tuple(
            _preview_section_from_data(section_data)
            for section_data in data.get("eager_preview_sections", [])
        ),
        preview_provider_definitions=tuple(
            _provider_definition_from_data(definition_data)
            for definition_data in data.get("preview_provider_definitions", [])
        ),
        preview_fragments={
            provider_id: _preview_fragment_from_data(fragment_data)
            for provider_id, fragment_data in data.get("preview_fragments", {}).items()
        },
    )


def _runtime_state_data(runtime_state: PickerRuntimeState) -> dict[str, object]:
    return {
        "version": STATE_STORE_VERSION,
        "sessions": [
            _session_runtime_data(session_runtime)
            for session_runtime in runtime_state.sessions
        ],
        "manifest_health": list(runtime_state.manifest_health),
    }


def _runtime_state_from_legacy_data(data: list[dict[str, object]]) -> PickerRuntimeState:
    return PickerRuntimeState(
        sessions=tuple(
            SessionRuntimeState(session=_session_from_data(session_data))
            for session_data in data
        )
    )


def _runtime_state_from_data(data: object) -> PickerRuntimeState:
    if isinstance(data, list):
        return _runtime_state_from_legacy_data(data)

    if not isinstance(data, dict):
        raise ValueError("Runtime state root must be a legacy session list or runtime state dict")

    version = data.get("version")
    if version != STATE_STORE_VERSION:
        raise ValueError(f"Unsupported runtime state version: {version}")

    sessions_data = data.get("sessions")
    if not isinstance(sessions_data, list):
        raise ValueError("Runtime state dict root must contain a valid sessions list")

    return PickerRuntimeState(
        sessions=tuple(
            _session_runtime_from_data(session_data)
            for session_data in sessions_data
        ),
        manifest_health=tuple(data.get("manifest_health", [])),
    )


def dump_runtime_state(path: Path, runtime_state: PickerRuntimeState) -> None:
    path.write_text(json.dumps(_runtime_state_data(runtime_state)))


def load_runtime_state(path: Path) -> PickerRuntimeState:
    return _runtime_state_from_data(json.loads(path.read_text()))


def dump_state(path: Path, sessions: list[SessionInfo]) -> None:
    path.write_text(json.dumps([_session_data(session) for session in sessions]))


def load_state(path: Path) -> list[SessionInfo]:
    return [
        session_runtime.session
        for session_runtime in load_runtime_state(path).sessions
    ]
