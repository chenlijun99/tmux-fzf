from __future__ import annotations

from tmux_session_picker.provider_models import ProviderCapability, ProviderDefinition


BUILTIN_PROVIDER_SUBCOMMANDS = (
    "session-name",
    "cwd",
    "git",
    "windows",
    "capture",
)


def _builtin_command(provider_name: str) -> tuple[str, ...]:
    return ("tmux-session-picker", "provider", provider_name)


BUILTIN_PROVIDER_DEFINITIONS = (
    ProviderDefinition(
        provider_id="builtin.session-name",
        title="Session name",
        capabilities=frozenset({ProviderCapability.ROW, ProviderCapability.PREVIEW}),
        command=_builtin_command("session-name"),
        is_builtin=True,
    ),
    ProviderDefinition(
        provider_id="builtin.cwd",
        title="Current working directory",
        capabilities=frozenset({ProviderCapability.ROW}),
        command=_builtin_command("cwd"),
        is_builtin=True,
    ),
    ProviderDefinition(
        provider_id="builtin.git",
        title="Git status",
        capabilities=frozenset({ProviderCapability.ROW, ProviderCapability.PREVIEW}),
        command=_builtin_command("git"),
        is_builtin=True,
    ),
    ProviderDefinition(
        provider_id="builtin.windows",
        title="Windows",
        capabilities=frozenset({ProviderCapability.PREVIEW}),
        command=_builtin_command("windows"),
        is_builtin=True,
    ),
    ProviderDefinition(
        provider_id="builtin.capture",
        title="Pane capture",
        capabilities=frozenset({ProviderCapability.PREVIEW}),
        command=_builtin_command("capture"),
        is_builtin=True,
    ),
)
