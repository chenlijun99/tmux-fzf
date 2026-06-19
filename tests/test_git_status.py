from pathlib import Path
import subprocess

import tmux_session_picker.git_status as git_status
from tmux_session_picker.git_status import collect_secondary_git, probe_git_info
from tmux_session_picker.models import PaneInfo


def init_repo(path: Path, branch: str) -> None:
    subprocess.run(["git", "init", "-b", branch], cwd=path, check=True)
    subprocess.run(["git", "config", "user.name", "Test User"], cwd=path, check=True)
    subprocess.run(["git", "config", "user.email", "test@example.com"], cwd=path, check=True)
    (path / "README.md").write_text(f"{branch}\n")
    subprocess.run(["git", "add", "README.md"], cwd=path, check=True)
    subprocess.run(["git", "commit", "-m", "init"], cwd=path, check=True)


def test_probe_git_info_reads_repo_name_and_branch(tmp_path: Path) -> None:
    repo = tmp_path / "project-alpha"
    repo.mkdir()
    init_repo(repo, "feature/demo")

    info = probe_git_info(repo)

    assert info is not None
    assert info.repo_name == "project-alpha"
    assert info.branch == "feature/demo"


def test_probe_git_info_returns_none_outside_git_repo(tmp_path: Path) -> None:
    outside = tmp_path / "not-a-repo"
    outside.mkdir()

    assert probe_git_info(outside) is None


def test_probe_git_info_returns_none_when_git_executable_is_missing(
    monkeypatch,
    tmp_path: Path,
) -> None:
    repo = tmp_path / "project-alpha"
    repo.mkdir()

    monkeypatch.setattr(
        git_status.subprocess,
        "run",
        lambda *args, **kwargs: (_ for _ in ()).throw(FileNotFoundError("git")),
    )

    assert probe_git_info(repo) is None


def test_probe_git_info_uses_empty_branch_for_detached_head(tmp_path: Path) -> None:
    repo = tmp_path / "project-alpha"
    repo.mkdir()
    init_repo(repo, "main")
    subprocess.run(
        ["git", "checkout", "HEAD~0"],
        cwd=repo,
        check=True,
        capture_output=True,
        text=True,
    )

    info = probe_git_info(repo)

    assert info is not None
    assert info.repo_name == "project-alpha"
    assert info.branch == ""


def test_probe_git_info_uses_single_git_invocation(monkeypatch, tmp_path: Path) -> None:
    repo = tmp_path / "project-alpha"
    repo.mkdir()
    calls: list[list[str]] = []

    class Completed:
        def __init__(self, stdout: str) -> None:
            self.stdout = stdout

    def fake_run(command: list[str], **kwargs) -> Completed:
        calls.append(command)
        return Completed(f"{repo}\nmain\n")

    monkeypatch.setattr(git_status.subprocess, "run", fake_run)

    info = probe_git_info(repo)

    assert info is not None
    assert info.repo_name == "project-alpha"
    assert info.branch == "main"
    assert calls == [
        [
            "git",
            "-C",
            str(repo),
            "rev-parse",
            "--show-toplevel",
            "--abbrev-ref",
            "HEAD",
        ]
    ]


def test_collect_secondary_git_deduplicates_active_repo(tmp_path: Path) -> None:
    repo_a = tmp_path / "project-alpha"
    repo_b = tmp_path / "project-beta"
    repo_a.mkdir()
    repo_b.mkdir()
    init_repo(repo_a, "main")
    init_repo(repo_b, "feature-x")

    panes = (
        PaneInfo(pane_id="%1", title="editor", cwd=repo_a, is_active=True, git=probe_git_info(repo_a)),
        PaneInfo(pane_id="%2", title="server", cwd=repo_a, is_active=False, git=probe_git_info(repo_a)),
        PaneInfo(pane_id="%3", title="logs", cwd=repo_b, is_active=False, git=probe_git_info(repo_b)),
    )

    secondary = collect_secondary_git(panes, active_pane_id="%1")

    assert [item.repo_name for item in secondary] == ["project-beta"]


def test_collect_secondary_git_deduplicates_duplicate_secondary_repo_branch_pairs(
    tmp_path: Path,
) -> None:
    repo_a = tmp_path / "project-alpha"
    repo_b = tmp_path / "project-beta"
    repo_a.mkdir()
    repo_b.mkdir()
    init_repo(repo_a, "main")
    init_repo(repo_b, "feature-x")

    panes = (
        PaneInfo(pane_id="%1", title="editor", cwd=repo_a, is_active=True, git=probe_git_info(repo_a)),
        PaneInfo(pane_id="%2", title="logs", cwd=repo_b, is_active=False, git=probe_git_info(repo_b)),
        PaneInfo(pane_id="%3", title="server", cwd=repo_b, is_active=False, git=probe_git_info(repo_b)),
    )

    secondary = collect_secondary_git(panes, active_pane_id="%1")

    assert len(secondary) == 1
    assert secondary[0].repo_name == "project-beta"
    assert secondary[0].branch == "feature-x"
