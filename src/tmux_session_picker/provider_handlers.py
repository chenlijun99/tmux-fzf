from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from tmux_session_picker.builtin_providers import BUILTIN_PROVIDER_SUBCOMMANDS
from tmux_session_picker.provider_models import (
    ProviderPreviewSection,
    ProviderRequest,
    ProviderResponse,
)


ProviderHandler = Callable[[ProviderRequest], ProviderResponse]


def _display_cwd(path: Path) -> str:
    return path.name or str(path)


def _handle_session_name(request: ProviderRequest) -> ProviderResponse:
    return ProviderResponse(
        row_items=(request.session.name,),
        preview_sections=(
            ProviderPreviewSection(
                title="Session",
                body=(
                    f"{request.session.name}\n\n"
                    f"Active window: {request.session.active_window_id}"
                ),
            ),
        ),
    )


def _handle_cwd(request: ProviderRequest) -> ProviderResponse:
    return ProviderResponse(row_items=(_display_cwd(request.session.active_pane.cwd),))


def _handle_git(request: ProviderRequest) -> ProviderResponse:
    row_items: tuple[str, ...] = ()
    preview_sections: list[ProviderPreviewSection] = []

    if request.session.primary_git is not None:
        body_lines = [request.session.primary_git.repo_name]
        if request.session.primary_git.branch:
            body_lines.append(f"Branch: {request.session.primary_git.branch}")
            row_items = (request.session.primary_git.branch,)
        preview_sections.append(
            ProviderPreviewSection(
                title="Repo",
                body="\n".join(body_lines),
            )
        )

    if request.include_secondary_git_hints and request.session.secondary_git:
        lines = []
        for git in request.session.secondary_git:
            line = f"- {git.repo_name}"
            if git.branch:
                line = f"{line}: {git.branch}"
            lines.append(line)
        preview_sections.append(
            ProviderPreviewSection(
                title="Other repos",
                body=f"\n{'\n'.join(lines)}",
            )
        )

    return ProviderResponse(
        row_items=row_items,
        preview_sections=tuple(preview_sections),
    )


def _render_windows_body(request: ProviderRequest) -> str:
    lines: list[str] = []
    for window in request.session.windows:
        marker = "*" if window.is_active else "-"
        lines.append(f"{marker} Window {window.window_id} {window.name}")
        for pane in window.panes:
            pane_marker = "*" if pane.is_active else "-"
            lines.append(f"  {pane_marker} Pane {pane.pane_id} {pane.cwd}")
    return "\n".join(lines)


def _handle_windows(request: ProviderRequest) -> ProviderResponse:
    body = _render_windows_body(request)
    if not body:
        return ProviderResponse()
    return ProviderResponse(
        preview_sections=(
            ProviderPreviewSection(
                title="Windows",
                body=f"\n{body}",
            ),
        )
    )


def _handle_capture(request: ProviderRequest) -> ProviderResponse:
    if request.captured_text is None:
        return ProviderResponse()
    return ProviderResponse(
        preview_sections=(
            ProviderPreviewSection(
                title="Captured pane",
                body=f"\n{request.captured_text}",
            ),
        )
    )


BUILTIN_PROVIDER_HANDLERS: dict[str, ProviderHandler] = {
    "session-name": _handle_session_name,
    "cwd": _handle_cwd,
    "git": _handle_git,
    "windows": _handle_windows,
    "capture": _handle_capture,
}

_missing_builtin_handlers = set(BUILTIN_PROVIDER_SUBCOMMANDS) - set(
    BUILTIN_PROVIDER_HANDLERS
)
if _missing_builtin_handlers:
    missing = ", ".join(sorted(_missing_builtin_handlers))
    raise ValueError(f"Missing built-in provider handlers: {missing}")


def builtin_provider_subcommands() -> tuple[str, ...]:
    return BUILTIN_PROVIDER_SUBCOMMANDS


def handle_builtin_provider(name: str, request: ProviderRequest) -> ProviderResponse:
    try:
        handler = BUILTIN_PROVIDER_HANDLERS[name]
    except KeyError as exc:
        raise LookupError(f"Unknown built-in provider: {name}") from exc
    return handler(request)
