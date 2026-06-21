from __future__ import annotations

import hashlib
import json
from collections.abc import Iterable
from pathlib import Path

from tmux_session_picker.provider_models import (
    ProviderCapability,
    ProviderDefinition,
    ProviderManifestDiscovery,
    ProviderManifestLoadFailure,
    ProviderManifest,
)

MANIFEST_FILENAME = ".tmux-session-picker.json"


def _manifest_sort_key(path: Path) -> tuple[int, str]:
    return (len(path.parts), path.as_posix())


def _iter_ancestor_directories(path: Path) -> tuple[Path, ...]:
    absolute_path = path.absolute()
    return tuple(reversed((absolute_path, *absolute_path.parents)))


def _provider_definition_from_data(data: object) -> ProviderDefinition:
    if not isinstance(data, dict):
        raise ValueError("Provider entries must be objects")

    provider_id = data.get("id")
    title = data.get("title")
    capabilities_data = data.get("capabilities")
    surface = data.get("surface")
    command = data.get("command")
    if not isinstance(provider_id, str) or not provider_id:
        raise ValueError("Provider id must be a string")
    if not isinstance(title, str) or not title:
        raise ValueError("Provider title must be a string")
    if capabilities_data is None:
        if surface is None:
            raise ValueError("Provider capabilities must be a list of strings")
        capabilities_data = [surface]
    elif surface is not None:
        raise ValueError("Provider entries cannot define both surface and capabilities")
    if not isinstance(capabilities_data, list) or not all(
        isinstance(item, str) for item in capabilities_data
    ):
        raise ValueError("Provider capabilities must be a list of strings")
    if "command" not in data:
        raise ValueError("Provider command must be an explicit non-empty list of strings")
    if not isinstance(command, list) or not all(isinstance(part, str) for part in command):
        raise ValueError("Provider command must be a non-empty list of strings")
    if not command:
        raise ValueError("Provider command must be a non-empty list of strings")

    return ProviderDefinition(
        provider_id=provider_id,
        title=title,
        capabilities=frozenset(
            ProviderCapability(capability)
            for capability in capabilities_data
        ),
        command=tuple(command),
    )


def _load_manifest_payload(manifest_bytes: bytes) -> object:
    try:
        return json.loads(manifest_bytes)
    except json.JSONDecodeError as exc:
        raise ValueError(f"Manifest is not valid JSON: {exc.msg}") from exc


def _validate_unique_provider_ids(providers: Iterable[ProviderDefinition]) -> None:
    seen: set[str] = set()
    for provider in providers:
        if provider.provider_id in seen:
            raise ValueError(f"Manifest contains duplicate provider id: {provider.provider_id}")
        seen.add(provider.provider_id)


def load_provider_manifest(manifest_path: Path) -> ProviderManifest:
    manifest_bytes = manifest_path.read_bytes()
    payload = _load_manifest_payload(manifest_bytes)
    if not isinstance(payload, dict):
        raise ValueError("Manifest root must be an object")

    providers = payload.get("providers")
    if not isinstance(providers, list):
        raise ValueError("Manifest must define a top-level providers list")
    definitions = tuple(_provider_definition_from_data(item) for item in providers)
    _validate_unique_provider_ids(definitions)

    return ProviderManifest(
        manifest_path=manifest_path,
        canonical_path=manifest_path.resolve(),
        digest=hashlib.sha256(manifest_bytes).hexdigest(),
        providers=definitions,
    )


def discover_manifest_paths(pane_cwds: Iterable[Path]) -> tuple[Path, ...]:
    discovered: dict[Path, None] = {}
    for pane_cwd in pane_cwds:
        for ancestor in _iter_ancestor_directories(pane_cwd):
            manifest_path = ancestor / MANIFEST_FILENAME
            if not manifest_path.is_file():
                continue
            discovered.setdefault(manifest_path.resolve(), None)

    return tuple(sorted(discovered, key=_manifest_sort_key))


def discover_provider_manifests(
    pane_cwds: Iterable[Path],
) -> ProviderManifestDiscovery:
    manifests: list[ProviderManifest] = []
    failures: list[ProviderManifestLoadFailure] = []
    for manifest_path in discover_manifest_paths(pane_cwds):
        try:
            manifests.append(load_provider_manifest(manifest_path))
        except Exception as exc:
            failures.append(
                ProviderManifestLoadFailure(
                    manifest_path=manifest_path.resolve(),
                    canonical_path=manifest_path.resolve(),
                    message=str(exc),
                )
            )
    return ProviderManifestDiscovery(
        manifests=tuple(manifests),
        failures=tuple(failures),
    )
