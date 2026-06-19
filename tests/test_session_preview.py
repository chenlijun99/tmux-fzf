import pytest

from tmux_session_picker.session_preview import (
    PreviewState,
    confirm_session_switch,
    restore_original_history,
)


class FakeTmux:
    def __init__(self) -> None:
        self.commands: list[tuple[str, ...]] = []
        self.current_session = "alpha"
        self.last_session = "beta"

    def display(self, variable: str) -> str:
        if variable == "#{client_session}":
            return self.current_session
        if variable == "#{client_last_session}":
            return self.last_session
        raise AssertionError(variable)

    def switch_client(self, target_session: str) -> None:
        self.commands.append(("switch-client", target_session))
        self.last_session, self.current_session = self.current_session, target_session


def test_restore_original_history_replays_last_session_before_original() -> None:
    tmux = FakeTmux()
    tmux.current_session = "gamma"
    tmux.last_session = "delta"

    restore_original_history(
        tmux,
        PreviewState(original_session="alpha", original_last_session="beta"),
    )

    assert tmux.commands == [("switch-client", "beta"), ("switch-client", "alpha")]


def test_restore_original_history_does_nothing_when_history_already_matches() -> None:
    tmux = FakeTmux()

    restore_original_history(
        tmux,
        PreviewState(original_session="alpha", original_last_session="beta"),
    )

    assert tmux.commands == []


def test_restore_original_history_raises_when_blank_last_session_cannot_be_restored() -> None:
    tmux = FakeTmux()
    tmux.current_session = "gamma"
    tmux.last_session = "delta"

    with pytest.raises(RuntimeError, match="last-session"):
        restore_original_history(
            tmux,
            PreviewState(original_session="alpha", original_last_session=""),
        )

    assert tmux.commands == [("switch-client", "alpha")]


def test_confirm_session_switch_restores_then_switches_to_target() -> None:
    tmux = FakeTmux()
    tmux.current_session = "gamma"
    tmux.last_session = "delta"

    confirm_session_switch(
        tmux,
        PreviewState(original_session="alpha", original_last_session="beta"),
        "omega",
    )

    assert tmux.commands == [
        ("switch-client", "beta"),
        ("switch-client", "alpha"),
        ("switch-client", "omega"),
    ]


def test_confirm_session_switch_to_original_only_restores_history() -> None:
    tmux = FakeTmux()
    tmux.current_session = "gamma"
    tmux.last_session = "delta"

    confirm_session_switch(
        tmux,
        PreviewState(original_session="alpha", original_last_session="beta"),
        "alpha",
    )

    assert tmux.commands == [("switch-client", "beta"), ("switch-client", "alpha")]


def test_confirm_session_switch_restores_history_when_last_session_is_wrong() -> None:
    tmux = FakeTmux()
    tmux.current_session = "alpha"
    tmux.last_session = "delta"

    confirm_session_switch(
        tmux,
        PreviewState(original_session="alpha", original_last_session="beta"),
        "omega",
    )

    assert tmux.commands == [
        ("switch-client", "beta"),
        ("switch-client", "alpha"),
        ("switch-client", "omega"),
    ]


def test_confirm_session_switch_restores_only_original_session_when_last_session_was_blank() -> None:
    tmux = FakeTmux()
    tmux.current_session = "gamma"
    tmux.last_session = "delta"

    confirm_session_switch(
        tmux,
        PreviewState(original_session="alpha", original_last_session=""),
        "omega",
    )

    assert tmux.commands == [
        ("switch-client", "alpha"),
        ("switch-client", "omega"),
    ]
