from __future__ import annotations

from tmux_session_picker.provider_models import SessionRuntimeState


def render_row(session_runtime: SessionRuntimeState) -> str:
    return "  ".join(item for item in session_runtime.row_items if item)
