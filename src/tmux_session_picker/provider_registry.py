from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from types import MappingProxyType

from tmux_session_picker.builtin_providers import BUILTIN_PROVIDER_DEFINITIONS
from tmux_session_picker.provider_models import ProviderDefinition


@dataclass(frozen=True)
class ProviderRegistry:
    providers: Mapping[str, ProviderDefinition] = field(default_factory=dict)

    def __post_init__(self) -> None:
        object.__setattr__(self, "providers", MappingProxyType(dict(self.providers)))

    @classmethod
    def from_definitions(
        cls, definitions: Iterable[ProviderDefinition]
    ) -> "ProviderRegistry":
        providers: dict[str, ProviderDefinition] = {}
        for definition in definitions:
            if definition.provider_id in providers:
                raise ValueError(
                    f"Registry contains duplicate provider id: {definition.provider_id}"
                )
            providers[definition.provider_id] = definition
        return cls(providers)

    def get(self, provider_id: str) -> ProviderDefinition:
        try:
            return self.providers[provider_id]
        except KeyError as exc:
            raise LookupError(f"Provider not found: {provider_id}") from exc

    def resolve_command(self, provider_id: str) -> tuple[str, ...]:
        return self.get(provider_id).command


def default_provider_registry() -> ProviderRegistry:
    return ProviderRegistry.from_definitions(BUILTIN_PROVIDER_DEFINITIONS)
