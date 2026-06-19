from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


class TmuxSessionClient(Protocol):
    def display(self, variable: str) -> str: ...

    def switch_client(self, target_session: str) -> None: ...


@dataclass(frozen=True)
class PreviewState:
    original_session: str
    original_last_session: str


class HistoryRestoreError(RuntimeError):
    """Raised when tmux session history cannot be restored faithfully."""


def restore_original_history(
    tmux: TmuxSessionClient,
    state: PreviewState,
    *,
    require_exact_last_session: bool = True,
) -> None:
    current_session = tmux.display("#{client_session}")
    current_last_session = tmux.display("#{client_last_session}")

    if (
        current_session == state.original_session
        and current_last_session == state.original_last_session
    ):
        return

    if state.original_last_session and current_session != state.original_last_session:
        tmux.switch_client(state.original_last_session)

    if tmux.display("#{client_session}") != state.original_session:
        tmux.switch_client(state.original_session)

    if require_exact_last_session:
        restored_last_session = tmux.display("#{client_last_session}")
        if restored_last_session != state.original_last_session:
            expected = state.original_last_session or "<empty>"
            actual = restored_last_session or "<empty>"
            raise HistoryRestoreError(
                "failed to restore tmux last-session history "
                f"(expected {expected}, got {actual})",
            )


def confirm_session_switch(
    tmux: TmuxSessionClient,
    state: PreviewState,
    target_session: str,
) -> None:
    if not target_session or target_session == state.original_session:
        restore_original_history(tmux, state)
        return

    if (
        tmux.display("#{client_session}") != state.original_session
        or tmux.display("#{client_last_session}") != state.original_last_session
    ):
        restore_original_history(
            tmux,
            state,
            require_exact_last_session=bool(state.original_last_session),
        )

    tmux.switch_client(target_session)


def capture_pane_text(tmux: object, pane_id: str) -> str:
    return tmux.capture_pane(pane_id)
