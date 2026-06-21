from __future__ import annotations

import json
from collections.abc import Iterable
from collections.abc import Mapping
import os
from pathlib import Path
import subprocess
import tempfile

from tmux_session_picker.provider_models import (
    ProviderCapability,
    ProviderDefinition,
    ProviderManifest,
    ProviderRequest,
    ProviderResponse,
    TrustedManifestSelection,
)


class ProviderExecutionError(RuntimeError):
    """Raised when a provider command cannot be executed successfully."""


MANIFEST_TRUST_STORE_ENV = "TMUX_SESSION_PICKER_MANIFEST_TRUST_STORE"
_TRUST_STORE_RELATIVE_PATH = Path("tmux-session-picker") / "trusted-manifests.json"


def manifest_trust_store_path(
    environ: Mapping[str, str] | None = None,
) -> Path:
    env = os.environ if environ is None else environ
    override = env.get(MANIFEST_TRUST_STORE_ENV)
    if override:
        return Path(override).expanduser()
    state_home = env.get("XDG_STATE_HOME")
    if state_home:
        return Path(state_home).expanduser() / _TRUST_STORE_RELATIVE_PATH
    return Path.home() / ".local" / "state" / _TRUST_STORE_RELATIVE_PATH


class InMemoryManifestTrustStore:
    def __init__(self, trusted_keys: Iterable[str] = ()) -> None:
        self._trusted_keys = set(trusted_keys)

    @classmethod
    def load(cls, path: Path) -> "InMemoryManifestTrustStore":
        if not path.exists():
            return cls()

        payload = json.loads(path.read_text())
        if not isinstance(payload, list) or not all(
            isinstance(item, str) for item in payload
        ):
            raise ValueError("Trust store file must contain a JSON list of trust keys")
        return cls(payload)

    def trust_manifest(self, manifest: ProviderManifest) -> None:
        self._trusted_keys.add(manifest.trust_key)

    def save(self, path: Path) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(sorted(self._trusted_keys), indent=2) + "\n")

    def is_manifest_trusted(self, manifest: ProviderManifest) -> bool:
        return manifest.trust_key in self._trusted_keys

    @property
    def trusted_keys(self) -> frozenset[str]:
        return frozenset(self._trusted_keys)


def filter_trusted_manifests(
    manifests: Iterable[ProviderManifest],
    trust_store: InMemoryManifestTrustStore,
) -> TrustedManifestSelection:
    trusted_manifests: list[ProviderManifest] = []
    rejected_manifests: list[ProviderManifest] = []
    for manifest in manifests:
        if trust_store.is_manifest_trusted(manifest):
            trusted_manifests.append(manifest)
            continue
        rejected_manifests.append(manifest)
    return TrustedManifestSelection(
        trusted_manifests=tuple(trusted_manifests),
        rejected_manifests=tuple(rejected_manifests),
    )


def manifest_provider_definitions(
    manifests: Iterable[ProviderManifest],
    *,
    capability: ProviderCapability | None = None,
) -> tuple[ProviderDefinition, ...]:
    definitions: list[ProviderDefinition] = []
    for manifest in manifests:
        for definition in manifest.providers:
            if capability is not None and not definition.supports(capability):
                continue
            definitions.append(definition)
    return tuple(definitions)


def run_provider_command(
    definition: ProviderDefinition,
    request: ProviderRequest,
) -> ProviderResponse:
    with tempfile.TemporaryDirectory(prefix="tmux-session-picker-provider-") as tmp_dir:
        request_file = Path(tmp_dir) / "request.json"
        request.write_json(request_file)
        command = (*definition.command, "--request-file", str(request_file))
        try:
            result = subprocess.run(
                command,
                text=True,
                capture_output=True,
                check=False,
            )
        except FileNotFoundError as exc:
            raise ProviderExecutionError(
                f"provider command not found: {definition.command[0]}"
            ) from exc

    if result.returncode != 0:
        detail = result.stderr.strip() or f"exit code {result.returncode}"
        raise ProviderExecutionError(
            f"provider {definition.provider_id} failed: {detail}"
        )

    try:
        return ProviderResponse.from_json(result.stdout)
    except ValueError as exc:
        raise ProviderExecutionError(
            f"provider {definition.provider_id} returned invalid JSON: {exc}"
        ) from exc
