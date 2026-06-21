import json
from pathlib import Path
import sys

import pytest

from tmux_session_picker.builtin_providers import BUILTIN_PROVIDER_DEFINITIONS
from tmux_session_picker.models import GitInfo, PaneInfo, SessionInfo, WindowInfo
from tmux_session_picker.provider_discovery import MANIFEST_FILENAME, load_provider_manifest
from tmux_session_picker.provider_models import (
    ProviderCapability,
    ProviderDefinition,
    ProviderPreviewSection,
    ProviderRequest,
    ProviderResponse,
)
from tmux_session_picker.provider_registry import ProviderRegistry, default_provider_registry
from tmux_session_picker.provider_runtime import (
    InMemoryManifestTrustStore,
    filter_trusted_manifests,
    manifest_provider_definitions,
    manifest_trust_store_path,
    run_provider_command,
)


def make_beta_session() -> SessionInfo:
    active_pane = PaneInfo(
        pane_id="%4",
        title="shell",
        cwd=Path("/tmp/work/project-beta"),
        is_active=True,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-beta"),
            repo_name="project-beta",
            branch="feature-x",
        ),
    )
    docs_pane = PaneInfo(
        pane_id="%5",
        title="docs",
        cwd=Path("/tmp/work/project-docs"),
        is_active=False,
        git=GitInfo(
            repo_root=Path("/tmp/work/project-docs"),
            repo_name="project-docs",
            branch="docs-update",
        ),
    )
    return SessionInfo(
        session_id="$2",
        name="beta",
        windows=(
            WindowInfo(
                window_id="@3",
                name="shell",
                panes=(active_pane, docs_pane),
                is_active=True,
            ),
        ),
        active_window_id="@3",
        active_pane_id="%4",
        primary_git=active_pane.git,
        secondary_git=(docs_pane.git,),
    )


def write_manifest(path: Path, payload: dict[str, object]) -> None:
    path.write_text(json.dumps(payload))


def test_filter_trusted_manifests_invalidates_trust_when_manifest_content_changes(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    write_manifest(
        manifest_path,
        {
            "providers": [
                {
                    "id": "demo.preview",
                    "title": "Demo preview",
                    "capabilities": ["preview"],
                    "command": ["demo-provider", "preview"],
                }
            ]
        },
    )
    trusted_manifest = load_provider_manifest(manifest_path)
    trust_store = InMemoryManifestTrustStore()
    trust_store.trust_manifest(trusted_manifest)

    trusted = filter_trusted_manifests((trusted_manifest,), trust_store)

    assert trusted.trusted_manifests == (trusted_manifest,)
    assert trusted.rejected_manifests == ()

    write_manifest(
        manifest_path,
        {
            "providers": [
                {
                    "id": "demo.preview",
                    "title": "Demo preview v2",
                    "capabilities": ["preview"],
                    "command": ["demo-provider", "preview", "--new"],
                }
            ]
        },
    )
    updated_manifest = load_provider_manifest(manifest_path)

    assert updated_manifest.trust_key != trusted_manifest.trust_key
    filtered = filter_trusted_manifests((updated_manifest,), trust_store)

    assert filtered.trusted_manifests == ()
    assert filtered.rejected_manifests == (updated_manifest,)


def test_manifest_trust_store_save_and_load_round_trip(tmp_path: Path) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    write_manifest(
        manifest_path,
        {
            "providers": [
                {
                    "id": "demo.preview",
                    "title": "Demo preview",
                    "capabilities": ["preview"],
                    "command": ["demo-provider", "preview"],
                }
            ]
        },
    )
    manifest = load_provider_manifest(manifest_path)
    trust_store_path = manifest_trust_store_path(
        {
            "XDG_STATE_HOME": str(tmp_path / "state"),
        }
    )
    trust_store = InMemoryManifestTrustStore()
    trust_store.trust_manifest(manifest)

    trust_store.save(trust_store_path)

    assert InMemoryManifestTrustStore.load(trust_store_path).trusted_keys == frozenset(
        {manifest.trust_key}
    )


def test_filter_trusted_manifests_preserves_rejected_manifests_for_reporting(
    tmp_path: Path,
) -> None:
    trusted_path = tmp_path / "trusted.json"
    rejected_path = tmp_path / "rejected.json"
    write_manifest(
        trusted_path,
        {
            "providers": [
                {
                    "id": "demo.trusted",
                    "title": "Trusted provider",
                    "capabilities": ["preview"],
                    "command": ["demo-provider", "trusted"],
                }
            ]
        },
    )
    write_manifest(
        rejected_path,
        {
            "providers": [
                {
                    "id": "demo.rejected",
                    "title": "Rejected provider",
                    "capabilities": ["preview"],
                    "command": ["demo-provider", "rejected"],
                }
            ]
        },
    )
    trusted_manifest = load_provider_manifest(trusted_path)
    rejected_manifest = load_provider_manifest(rejected_path)
    trust_store = InMemoryManifestTrustStore((trusted_manifest.trust_key,))

    filtered = filter_trusted_manifests(
        (trusted_manifest, rejected_manifest),
        trust_store,
    )

    assert filtered.trusted_manifests == (trusted_manifest,)
    assert filtered.rejected_manifests == (rejected_manifest,)


def test_manifest_provider_definitions_can_filter_by_capability(tmp_path: Path) -> None:
    row_manifest_path = tmp_path / "row.json"
    preview_manifest_path = tmp_path / "preview.json"
    write_manifest(
        row_manifest_path,
        {
            "providers": [
                {
                    "id": "demo.row",
                    "title": "Row provider",
                    "capabilities": ["row", "preview"],
                    "command": ["demo-provider", "row"],
                }
            ]
        },
    )
    write_manifest(
        preview_manifest_path,
        {
            "providers": [
                {
                    "id": "demo.preview",
                    "title": "Preview provider",
                    "capabilities": ["preview"],
                    "command": ["demo-provider", "preview"],
                }
            ]
        },
    )
    row_manifest = load_provider_manifest(row_manifest_path)
    preview_manifest = load_provider_manifest(preview_manifest_path)

    assert manifest_provider_definitions(
        (row_manifest, preview_manifest),
        capability=ProviderCapability.ROW,
    ) == (row_manifest.providers[0],)
    assert manifest_provider_definitions(
        (row_manifest, preview_manifest),
        capability=ProviderCapability.PREVIEW,
    ) == (
        row_manifest.providers[0],
        preview_manifest.providers[0],
    )
    assert manifest_provider_definitions((row_manifest, preview_manifest)) == (
        row_manifest.providers[0],
        preview_manifest.providers[0],
    )


def test_default_provider_registry_exposes_builtin_provider_definitions() -> None:
    registry = default_provider_registry()

    assert [definition.provider_id for definition in BUILTIN_PROVIDER_DEFINITIONS] == [
        "builtin.session-name",
        "builtin.cwd",
        "builtin.git",
        "builtin.windows",
        "builtin.capture",
    ]
    assert registry.resolve_command("builtin.git") == (
        "tmux-session-picker",
        "provider",
        "git",
    )
    assert registry.get("builtin.session-name").capabilities == frozenset(
        {ProviderCapability.ROW, ProviderCapability.PREVIEW}
    )
    assert registry.get("builtin.git").capabilities == frozenset(
        {ProviderCapability.ROW, ProviderCapability.PREVIEW}
    )
    assert registry.get("builtin.windows").capabilities == frozenset(
        {ProviderCapability.PREVIEW}
    )
    assert all(
        not definition.command[-1].startswith("builtin.")
        for definition in BUILTIN_PROVIDER_DEFINITIONS
    )


def test_provider_registry_rejects_duplicate_provider_ids() -> None:
    with pytest.raises(ValueError, match="duplicate provider id"):
        ProviderRegistry.from_definitions(
            (
                ProviderDefinition(
                    provider_id="demo.duplicate",
                    title="First provider",
                    capabilities=frozenset({ProviderCapability.ROW}),
                    command=("demo-provider", "first"),
                ),
                ProviderDefinition(
                    provider_id="demo.duplicate",
                    title="Second provider",
                    capabilities=frozenset({ProviderCapability.PREVIEW}),
                    command=("demo-provider", "second"),
                ),
            )
        )


def test_provider_definition_rejects_empty_builtin_command() -> None:
    with pytest.raises(ValueError, match="non-empty command"):
        ProviderDefinition(
            provider_id="builtin.invalid",
            title="Invalid builtin",
            capabilities=frozenset({ProviderCapability.PREVIEW}),
            command=(),
            is_builtin=True,
        )


@pytest.mark.parametrize(
    ("kwargs", "message"),
    [
        (
            {
                "provider_id": "",
                "title": "Invalid provider",
                "capabilities": frozenset({ProviderCapability.PREVIEW}),
                "command": ("provider", "preview"),
            },
            "Provider id must be a non-empty string",
        ),
        (
            {
                "provider_id": "demo.invalid",
                "title": "",
                "capabilities": frozenset({ProviderCapability.PREVIEW}),
                "command": ("provider", "preview"),
            },
            "Provider title must be a non-empty string",
        ),
        (
            {
                "provider_id": "demo.invalid",
                "title": "Invalid capability",
                "capabilities": frozenset({"preview"}),
                "command": ("provider", "preview"),
            },
            "Provider capabilities must contain only ProviderCapability values",
        ),
        (
            {
                "provider_id": "demo.invalid",
                "title": "Invalid command",
                "capabilities": frozenset({ProviderCapability.PREVIEW}),
                "command": ("provider", 123),
            },
            "Provider command arguments must be strings",
        ),
    ],
)
def test_provider_definition_rejects_invalid_direct_construction(
    kwargs: dict[str, object],
    message: str,
) -> None:
    with pytest.raises(ValueError, match=message):
        ProviderDefinition(**kwargs)


def test_run_provider_command_writes_request_file_and_parses_json_stdout(
    tmp_path: Path,
) -> None:
    script_path = tmp_path / "provider.py"
    script_path.write_text(
        "\n".join(
            [
                "from __future__ import annotations",
                "",
                "import argparse",
                "import json",
                "",
                'parser = argparse.ArgumentParser()',
                'parser.add_argument("--request-file", required=True)',
                "args = parser.parse_args()",
                "payload = json.loads(open(args.request_file).read())",
                'assert payload[\"session\"][\"name\"] == \"beta\"',
                'assert payload[\"include_secondary_git_hints\"] is True',
                'assert payload[\"captured_text\"] == \"captured line\"',
                "print(",
                "    json.dumps(",
                "        {",
                '            "row_items": ["feature-x"],',
                '            "preview_sections": [',
                '                {"title": "Windows", "body": "* Window @3 shell"}',
                "            ],",
                "        }",
                "    )",
                ")",
            ]
        )
    )
    definition = ProviderDefinition(
        provider_id="demo.provider",
        title="Demo provider",
        capabilities=frozenset({ProviderCapability.ROW, ProviderCapability.PREVIEW}),
        command=(sys.executable, str(script_path)),
    )
    request = ProviderRequest(
        session=make_beta_session(),
        include_secondary_git_hints=True,
        captured_text="captured line",
    )

    response = run_provider_command(definition, request)

    assert response == ProviderResponse(
        row_items=("feature-x",),
        preview_sections=(
            ProviderPreviewSection(
                title="Windows",
                body="* Window @3 shell",
            ),
        ),
    )
