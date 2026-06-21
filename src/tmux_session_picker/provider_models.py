from __future__ import annotations

import json
from collections.abc import Iterator, Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from types import MappingProxyType

from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo


class ProviderRunStatus(StrEnum):
    PENDING = "pending"
    READY = "ready"
    FAILED = "failed"


class ProviderCapability(StrEnum):
    ROW = "row"
    PREVIEW = "preview"


ProviderSurface = ProviderCapability


@dataclass(frozen=True)
class ProviderDefinition:
    provider_id: str
    title: str
    capabilities: frozenset[ProviderCapability] = field(default_factory=frozenset)
    command: tuple[str, ...] = ()
    is_builtin: bool = False

    def __post_init__(self) -> None:
        object.__setattr__(self, "provider_id", str(self.provider_id))
        object.__setattr__(self, "title", str(self.title))
        object.__setattr__(self, "capabilities", frozenset(self.capabilities))
        object.__setattr__(self, "command", tuple(self.command))
        if not self.provider_id:
            raise ValueError("Provider id must be a non-empty string")
        if not self.title:
            raise ValueError("Provider title must be a non-empty string")
        if not self.capabilities:
            raise ValueError("Provider capabilities must contain at least one capability")
        if not all(isinstance(capability, ProviderCapability) for capability in self.capabilities):
            raise ValueError("Provider capabilities must contain only ProviderCapability values")
        if not self.command:
            raise ValueError("Providers must define a non-empty command")
        if not all(isinstance(argument, str) for argument in self.command):
            raise ValueError("Provider command arguments must be strings")
        if not all(self.command):
            raise ValueError("Provider command arguments must be non-empty strings")

    def supports(self, capability: ProviderCapability) -> bool:
        return capability in self.capabilities


@dataclass(frozen=True)
class ProviderManifest:
    manifest_path: Path
    canonical_path: Path
    digest: str
    providers: tuple[ProviderDefinition, ...]

    @property
    def trust_key(self) -> str:
        return f"{self.canonical_path}:{self.digest}"


@dataclass(frozen=True)
class ProviderManifestLoadFailure:
    manifest_path: Path
    canonical_path: Path
    message: str


@dataclass(frozen=True)
class ProviderManifestDiscovery:
    manifests: tuple[ProviderManifest, ...] = ()
    failures: tuple[ProviderManifestLoadFailure, ...] = ()

    def __iter__(self) -> Iterator[ProviderManifest]:
        return iter(self.manifests)

    def __len__(self) -> int:
        return len(self.manifests)

    def __getitem__(self, index: int) -> ProviderManifest:
        return self.manifests[index]

    def __bool__(self) -> bool:
        return bool(self.manifests)


@dataclass(frozen=True)
class TrustedManifestSelection:
    trusted_manifests: tuple[ProviderManifest, ...] = ()
    rejected_manifests: tuple[ProviderManifest, ...] = ()

    def __iter__(self) -> Iterator[ProviderManifest]:
        return iter(self.trusted_manifests)

    def __len__(self) -> int:
        return len(self.trusted_manifests)

    def __getitem__(self, index: int) -> ProviderManifest:
        return self.trusted_manifests[index]

    def __bool__(self) -> bool:
        return bool(self.trusted_manifests)


def _git_info_data(git: GitInfo | None) -> dict[str, str] | None:
    if git is None:
        return None
    return {
        "repo_root": str(git.repo_root),
        "repo_name": git.repo_name,
        "branch": git.branch,
    }


def _git_info_from_data(data: object) -> GitInfo | None:
    if data is None:
        return None
    if not isinstance(data, dict):
        raise ValueError("Git info must be an object or null")
    repo_root = data.get("repo_root")
    repo_name = data.get("repo_name")
    branch = data.get("branch")
    if not all(isinstance(value, str) for value in (repo_root, repo_name, branch)):
        raise ValueError("Git info must contain string repo_root, repo_name, and branch")
    return GitInfo(
        repo_root=Path(repo_root),
        repo_name=repo_name,
        branch=branch,
    )


def _session_data(session: SessionInfo) -> dict[str, object]:
    return {
        "session_id": session.session_id,
        "name": session.name,
        "active_window_id": session.active_window_id,
        "active_pane_id": session.active_pane_id,
        "primary_git": _git_info_data(session.primary_git),
        "secondary_git": [_git_info_data(item) for item in session.secondary_git],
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
                        "git": _git_info_data(pane.git),
                    }
                    for pane in window.panes
                ],
            }
            for window in session.windows
        ],
    }


def _session_from_data(data: object) -> SessionInfo:
    if not isinstance(data, dict):
        raise ValueError("Provider request session must be an object")
    session_id = data.get("session_id")
    name = data.get("name")
    active_window_id = data.get("active_window_id")
    active_pane_id = data.get("active_pane_id")
    windows_data = data.get("windows")
    secondary_git_data = data.get("secondary_git", [])
    if not all(
        isinstance(value, str)
        for value in (session_id, name, active_window_id, active_pane_id)
    ):
        raise ValueError(
            "Provider request session must contain string identity fields"
        )
    if not isinstance(windows_data, list):
        raise ValueError("Provider request session must contain a windows list")
    if not isinstance(secondary_git_data, list):
        raise ValueError("Provider request session secondary_git must be a list")

    windows: list[WindowInfo] = []
    for window_data in windows_data:
        if not isinstance(window_data, dict):
            raise ValueError("Provider request window entries must be objects")
        panes_data = window_data.get("panes")
        if not isinstance(panes_data, list):
            raise ValueError("Provider request window panes must be a list")
        window_id = window_data.get("window_id")
        window_name = window_data.get("name")
        is_active = window_data.get("is_active")
        if not isinstance(window_id, str) or not isinstance(window_name, str):
            raise ValueError("Provider request windows must contain string ids and names")
        if not isinstance(is_active, bool):
            raise ValueError("Provider request windows must contain a boolean is_active")

        panes: list[PaneInfo] = []
        for pane_data in panes_data:
            if not isinstance(pane_data, dict):
                raise ValueError("Provider request pane entries must be objects")
            pane_id = pane_data.get("pane_id")
            title = pane_data.get("title")
            cwd = pane_data.get("cwd")
            pane_is_active = pane_data.get("is_active")
            if not isinstance(pane_id, str) or not isinstance(title, str):
                raise ValueError("Provider request panes must contain string ids and titles")
            if not isinstance(cwd, str):
                raise ValueError("Provider request panes must contain a string cwd")
            if not isinstance(pane_is_active, bool):
                raise ValueError("Provider request panes must contain a boolean is_active")
            panes.append(
                PaneInfo(
                    pane_id=pane_id,
                    title=title,
                    cwd=Path(cwd),
                    is_active=pane_is_active,
                    git=_git_info_from_data(pane_data.get("git")),
                )
            )

        windows.append(
            WindowInfo(
                window_id=window_id,
                name=window_name,
                panes=tuple(panes),
                is_active=is_active,
            )
        )

    return SessionInfo(
        session_id=session_id,
        name=name,
        windows=tuple(windows),
        active_window_id=active_window_id,
        active_pane_id=active_pane_id,
        primary_git=_git_info_from_data(data.get("primary_git")),
        secondary_git=tuple(
            git_info
            for git_info in (
                _git_info_from_data(item) for item in secondary_git_data
            )
            if git_info is not None
        ),
    )


@dataclass(frozen=True)
class ProviderPreviewSection:
    title: str
    body: str

    def __post_init__(self) -> None:
        object.__setattr__(self, "title", str(self.title))
        object.__setattr__(self, "body", str(self.body))
        if not self.title:
            raise ValueError("Provider preview section title must be a non-empty string")


@dataclass(frozen=True)
class ProviderRequest:
    session: SessionInfo
    include_secondary_git_hints: bool = False
    captured_text: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.include_secondary_git_hints, bool):
            raise ValueError("Provider request include_secondary_git_hints must be a bool")
        if self.captured_text is not None and not isinstance(self.captured_text, str):
            raise ValueError("Provider request captured_text must be a string or null")

    def to_data(self) -> dict[str, object]:
        return {
            "session": _session_data(self.session),
            "include_secondary_git_hints": self.include_secondary_git_hints,
            "captured_text": self.captured_text,
        }

    def to_json(self) -> str:
        return json.dumps(self.to_data())

    def write_json(self, path: Path) -> None:
        path.write_text(self.to_json())

    @classmethod
    def from_data(cls, data: object) -> "ProviderRequest":
        if not isinstance(data, dict):
            raise ValueError("Provider request must be a JSON object")
        include_secondary_git_hints = data.get("include_secondary_git_hints", False)
        captured_text = data.get("captured_text")
        if not isinstance(include_secondary_git_hints, bool):
            raise ValueError(
                "Provider request include_secondary_git_hints must be a bool"
            )
        if captured_text is not None and not isinstance(captured_text, str):
            raise ValueError("Provider request captured_text must be a string or null")
        return cls(
            session=_session_from_data(data.get("session")),
            include_secondary_git_hints=include_secondary_git_hints,
            captured_text=captured_text,
        )

    @classmethod
    def from_json(cls, payload: str) -> "ProviderRequest":
        return cls.from_data(json.loads(payload))

    @classmethod
    def from_path(cls, path: Path) -> "ProviderRequest":
        return cls.from_json(path.read_text())


@dataclass(frozen=True)
class ProviderResponse:
    row_items: tuple[str, ...] = ()
    preview_sections: tuple[ProviderPreviewSection, ...] = ()

    def __post_init__(self) -> None:
        object.__setattr__(self, "row_items", tuple(self.row_items))
        object.__setattr__(self, "preview_sections", tuple(self.preview_sections))
        if not all(isinstance(item, str) for item in self.row_items):
            raise ValueError("Provider response row_items must contain only strings")
        if not all(
            isinstance(section, ProviderPreviewSection)
            for section in self.preview_sections
        ):
            raise ValueError(
                "Provider response preview_sections must contain ProviderPreviewSection values"
            )

    def to_data(self) -> dict[str, object]:
        return {
            "row_items": list(self.row_items),
            "preview_sections": [
                {"title": section.title, "body": section.body}
                for section in self.preview_sections
            ],
        }

    def to_json(self) -> str:
        return json.dumps(self.to_data())

    @classmethod
    def from_data(cls, data: object) -> "ProviderResponse":
        if not isinstance(data, dict):
            raise ValueError("Provider response must be a JSON object")
        row_items = data.get("row_items", [])
        preview_sections = data.get("preview_sections", [])
        if not isinstance(row_items, list) or not all(
            isinstance(item, str) for item in row_items
        ):
            raise ValueError("Provider response row_items must be a list of strings")
        if not isinstance(preview_sections, list):
            raise ValueError(
                "Provider response preview_sections must be a list of objects"
            )
        parsed_sections: list[ProviderPreviewSection] = []
        for section_data in preview_sections:
            if not isinstance(section_data, dict):
                raise ValueError(
                    "Provider response preview_sections must be a list of objects"
                )
            title = section_data.get("title")
            body = section_data.get("body")
            if not isinstance(title, str) or not isinstance(body, str):
                raise ValueError(
                    "Provider response preview section entries must contain string title and body"
                )
            parsed_sections.append(ProviderPreviewSection(title=title, body=body))
        return cls(
            row_items=tuple(row_items),
            preview_sections=tuple(parsed_sections),
        )

    @classmethod
    def from_json(cls, payload: str) -> "ProviderResponse":
        return cls.from_data(json.loads(payload))


@dataclass(frozen=True)
class PreviewSection:
    provider_id: str
    title: str
    body: str


@dataclass(frozen=True)
class PreviewFragment:
    provider_id: str
    status: ProviderRunStatus
    sections: tuple[PreviewSection, ...] = ()
    message: str = ""


@dataclass(frozen=True)
class SessionRuntimeState:
    session: SessionInfo
    row_items: tuple[str, ...] = ()
    eager_preview_sections: tuple[PreviewSection, ...] = ()
    preview_provider_definitions: tuple[ProviderDefinition, ...] = ()
    preview_fragments: Mapping[str, PreviewFragment] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "row_items", tuple(self.row_items))
        object.__setattr__(
            self,
            "eager_preview_sections",
            tuple(self.eager_preview_sections),
        )
        object.__setattr__(
            self,
            "preview_provider_definitions",
            tuple(self.preview_provider_definitions),
        )
        object.__setattr__(
            self,
            "preview_fragments",
            MappingProxyType(dict(self.preview_fragments)),
        )

    @property
    def session_id(self) -> str:
        return self.session.session_id


@dataclass(frozen=True)
class PickerRuntimeState:
    sessions: tuple[SessionRuntimeState, ...]
    manifest_health: tuple[str, ...] = ()
