from __future__ import annotations

from tmux_session_picker.models import SessionInfo


def render_preview(
    session: SessionInfo,
    include_secondary_git_hints: bool,
    captured_text: str | None,
) -> str:
    lines = [f"Session: {session.name}", ""]
    lines.append(f"Active window: {session.active_window_id}")

    if session.primary_git is not None:
        lines.append(f"Repo: {session.primary_git.repo_name}")
        if session.primary_git.branch:
            lines.append(f"Branch: {session.primary_git.branch}")

    lines.append("")
    lines.append("Windows:")
    for window in session.windows:
        marker = "*" if window.is_active else "-"
        lines.append(f"{marker} Window {window.window_id} {window.name}")
        for pane in window.panes:
            pane_marker = "*" if pane.is_active else "-"
            lines.append(f"  {pane_marker} Pane {pane.pane_id} {pane.cwd}")

    if include_secondary_git_hints and session.secondary_git:
        lines.append("")
        lines.append("Other repos:")
        for git in session.secondary_git:
            line = f"- {git.repo_name}"
            if git.branch:
                line = f"{line}: {git.branch}"
            lines.append(line)

    if captured_text is not None:
        lines.append("")
        lines.append("Captured pane:")
        lines.append(captured_text)

    return "\n".join(lines)
