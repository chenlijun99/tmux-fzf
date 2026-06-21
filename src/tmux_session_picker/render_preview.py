from __future__ import annotations

from collections.abc import Iterable

from tmux_session_picker.provider_models import (
    PreviewSection,
    ProviderPreviewSection,
    ProviderResponse,
    SessionRuntimeState,
)


def _render_section(title: str, body: str) -> list[str]:
    body_lines = body.split("\n")
    if body_lines[0]:
        return [f"{title}: {body_lines[0]}", *body_lines[1:]]
    return [f"{title}:", *body_lines[1:]]


def _append_sections(
    lines: list[str],
    sections: Iterable[PreviewSection | ProviderPreviewSection],
) -> None:
    for section in sections:
        if lines:
            lines.append("")
        lines.extend(_render_section(section.title, section.body))


def render_preview(
    session_runtime: SessionRuntimeState,
    capture_response: ProviderResponse | None = None,
    *,
    lazy_preview_sections: Iterable[PreviewSection | ProviderPreviewSection] = (),
) -> str:
    lines: list[str] = []
    _append_sections(lines, session_runtime.eager_preview_sections)
    _append_sections(lines, lazy_preview_sections)
    if capture_response is not None:
        _append_sections(lines, capture_response.preview_sections)
    return "\n".join(lines)
