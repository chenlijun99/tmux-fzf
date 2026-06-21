import json
import os
from pathlib import Path

import pytest

from tmux_session_picker.provider_discovery import (
    MANIFEST_FILENAME,
    discover_provider_manifests,
    load_provider_manifest,
)
from tmux_session_picker.provider_models import ProviderCapability, ProviderDefinition


def write_manifest(path: Path, provider_id: str) -> None:
    path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": provider_id,
                        "title": provider_id,
                        "capabilities": ["preview"],
                        "command": ["demo-provider", provider_id],
                    }
                ]
            }
        )
    )


def test_discover_provider_manifests_orders_unique_manifests_from_farther_to_nearer(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    app_root = workspace / "apps"
    api_dir = app_root / "api"
    tools_root = workspace / "tools"
    dev_dir = tools_root / "dev"
    for directory in (api_dir, dev_dir):
        directory.mkdir(parents=True)

    write_manifest(workspace / MANIFEST_FILENAME, "workspace")
    write_manifest(app_root / MANIFEST_FILENAME, "apps")
    write_manifest(api_dir / MANIFEST_FILENAME, "api")
    write_manifest(tools_root / MANIFEST_FILENAME, "tools")
    write_manifest(dev_dir / MANIFEST_FILENAME, "dev")

    discovery = discover_provider_manifests((api_dir, dev_dir))

    assert [manifest.canonical_path.parent.name for manifest in discovery.manifests] == [
        "workspace",
        "apps",
        "tools",
        "api",
        "dev",
    ]
    assert [manifest.providers[0].provider_id for manifest in discovery.manifests] == [
        "workspace",
        "apps",
        "tools",
        "api",
        "dev",
    ]
    assert discovery.failures == ()


def test_discover_provider_manifests_dedupes_by_canonical_manifest_path(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    project_dir = workspace / "project"
    project_dir.mkdir(parents=True)
    write_manifest(workspace / MANIFEST_FILENAME, "workspace")
    write_manifest(project_dir / MANIFEST_FILENAME, "project")

    symlink_root = tmp_path / "workspace-link"
    os.symlink(workspace, symlink_root, target_is_directory=True)

    discovery = discover_provider_manifests((project_dir, symlink_root / "project"))

    assert [manifest.providers[0].provider_id for manifest in discovery.manifests] == [
        "workspace",
        "project",
    ]
    assert len({manifest.canonical_path for manifest in discovery.manifests}) == 2
    assert discovery.failures == ()


def test_load_provider_manifest_supports_multiple_capabilities_per_provider(
    tmp_path: Path,
) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.combined",
                        "title": "Combined provider",
                        "capabilities": ["row", "preview"],
                        "command": ["demo-provider", "combined"],
                    }
                ]
            }
        )
    )

    manifest = load_provider_manifest(manifest_path)

    assert manifest.providers == (
        ProviderDefinition(
            provider_id="demo.combined",
            title="Combined provider",
            capabilities=frozenset(
                {
                    ProviderCapability.ROW,
                    ProviderCapability.PREVIEW,
                }
            ),
            command=("demo-provider", "combined"),
        ),
    )


def test_discover_provider_manifests_skips_malformed_json_and_records_failure(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    project_dir = workspace / "project"
    project_dir.mkdir(parents=True)
    write_manifest(workspace / MANIFEST_FILENAME, "workspace")
    (project_dir / MANIFEST_FILENAME).write_text("{ invalid json")

    discovery = discover_provider_manifests((project_dir,))

    assert [manifest.providers[0].provider_id for manifest in discovery.manifests] == [
        "workspace",
    ]
    assert len(discovery.failures) == 1
    assert discovery.failures[0].manifest_path == (project_dir / MANIFEST_FILENAME).resolve()
    assert "json" in discovery.failures[0].message.lower()


def test_discover_provider_manifests_skips_invalid_provider_manifest_and_records_failure(
    tmp_path: Path,
) -> None:
    workspace = tmp_path / "workspace"
    project_dir = workspace / "project"
    nested_dir = project_dir / "nested"
    nested_dir.mkdir(parents=True)
    write_manifest(workspace / MANIFEST_FILENAME, "workspace")
    (project_dir / MANIFEST_FILENAME).write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.preview",
                        "title": "Broken provider",
                        "capabilities": ["preview"],
                    }
                ]
            }
        )
    )
    write_manifest(nested_dir / MANIFEST_FILENAME, "nested")

    discovery = discover_provider_manifests((nested_dir,))

    assert [manifest.providers[0].provider_id for manifest in discovery.manifests] == [
        "workspace",
        "nested",
    ]
    assert len(discovery.failures) == 1
    assert discovery.failures[0].manifest_path == (project_dir / MANIFEST_FILENAME).resolve()
    assert "command" in discovery.failures[0].message.lower()


def test_load_provider_manifest_rejects_empty_capabilities(tmp_path: Path) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.empty-capabilities",
                        "title": "Empty capabilities",
                        "capabilities": [],
                        "command": ["demo-provider", "empty"],
                    }
                ]
            }
        )
    )

    with pytest.raises(ValueError, match="capabilities"):
        load_provider_manifest(manifest_path)


def test_load_provider_manifest_requires_explicit_non_empty_command(tmp_path: Path) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.missing-command",
                        "title": "Missing command",
                        "capabilities": ["preview"],
                    }
                ]
            }
        )
    )

    with pytest.raises(ValueError, match="command"):
        load_provider_manifest(manifest_path)


def test_load_provider_manifest_rejects_empty_command_list(tmp_path: Path) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.empty-command",
                        "title": "Empty command",
                        "capabilities": ["preview"],
                        "command": [],
                    }
                ]
            }
        )
    )

    with pytest.raises(ValueError, match="command"):
        load_provider_manifest(manifest_path)


def test_load_provider_manifest_rejects_empty_command_arguments(tmp_path: Path) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.empty-arg",
                        "title": "Empty arg",
                        "capabilities": ["preview"],
                        "command": ["demo-provider", ""],
                    }
                ]
            }
        )
    )

    with pytest.raises(ValueError, match="non-empty strings"):
        load_provider_manifest(manifest_path)


def test_load_provider_manifest_rejects_duplicate_provider_ids(tmp_path: Path) -> None:
    manifest_path = tmp_path / MANIFEST_FILENAME
    manifest_path.write_text(
        json.dumps(
            {
                "providers": [
                    {
                        "id": "demo.duplicate",
                        "title": "First provider",
                        "capabilities": ["row"],
                        "command": ["demo-provider", "first"],
                    },
                    {
                        "id": "demo.duplicate",
                        "title": "Second provider",
                        "capabilities": ["preview"],
                        "command": ["demo-provider", "second"],
                    },
                ]
            }
        )
    )

    with pytest.raises(ValueError, match="duplicate provider id"):
        load_provider_manifest(manifest_path)
