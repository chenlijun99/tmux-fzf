from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Mapping


class SessionPreviewMode(StrEnum):
    LIVE = "live"
    CAPTURE = "capture"
    OFF = "off"


@dataclass(frozen=True)
class AppConfig:
    picker_cmd: str = "fzf"
    popup_width: str = "60%"
    popup_height: str = "60%"
    preview_enabled: bool = True
    session_preview_mode: SessionPreviewMode = SessionPreviewMode.LIVE
    secondary_git_hints: bool = False
    show_cwd: bool = True
    show_branch: bool = True


def _parse_on_off(value: str | None, default: bool) -> bool:
    if value is None:
        return default
    normalized = value.strip().lower()
    if normalized == "":
        return default
    if normalized in {"1", "on", "yes", "true"}:
        return True
    if normalized in {"0", "off", "no", "false"}:
        return False
    raise ValueError(f"Invalid boolean value: {value!r}")


def _parse_option_bool(option_name: str, value: str | None, default: bool) -> bool:
    try:
        return _parse_on_off(value, default)
    except ValueError as exc:
        raise ValueError(f"Invalid boolean value for {option_name}: {value!r}") from exc


def _parse_session_preview_mode(value: str | None) -> SessionPreviewMode:
    if value is None:
        return SessionPreviewMode.LIVE

    normalized = value.strip().lower()
    if normalized == "":
        return SessionPreviewMode.LIVE

    try:
        return SessionPreviewMode(normalized)
    except ValueError as exc:
        raise ValueError(f"Invalid session preview mode: {value!r}") from exc


def parse_options(options: Mapping[str, str | None]) -> AppConfig:
    return AppConfig(
        picker_cmd=options.get("@session-picker-picker-cmd", "fzf") or "fzf",
        popup_width=options.get("@session-picker-popup-width", "60%") or "60%",
        popup_height=options.get("@session-picker-popup-height", "60%") or "60%",
        preview_enabled=_parse_option_bool(
            "@session-picker-preview",
            options.get("@session-picker-preview"),
            True,
        ),
        session_preview_mode=_parse_session_preview_mode(
            options.get("@session-picker-session-preview-mode"),
        ),
        secondary_git_hints=_parse_option_bool(
            "@session-picker-secondary-git-hints",
            options.get("@session-picker-secondary-git-hints"),
            False,
        ),
        show_cwd=_parse_option_bool(
            "@session-picker-show-cwd",
            options.get("@session-picker-show-cwd"),
            True,
        ),
        show_branch=_parse_option_bool(
            "@session-picker-show-branch",
            options.get("@session-picker-show-branch"),
            True,
        ),
    )
