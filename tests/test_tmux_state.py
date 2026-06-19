from pathlib import Path

from pathlib import Path

from tmux_session_picker.models import GitInfo
from tmux_session_picker.tmux_state import (
    attach_git_metadata,
    build_all_session_info,
    build_session_info,
)


class FakePane:
    def __init__(self, pane_id: str, title: str, cwd: str) -> None:
        self.pane_id = pane_id
        self.pane_title = title
        self.current_path = cwd


class FakeWindow:
    def __init__(
        self,
        window_id: str,
        name: str,
        panes: list[FakePane],
        active_pane: FakePane,
    ) -> None:
        self.window_id = window_id
        self.window_name = name
        self.panes = panes
        self.active_pane = active_pane


class FakeSession:
    def __init__(
        self,
        session_id: str,
        name: str,
        windows: list[FakeWindow],
        active_window: FakeWindow,
    ) -> None:
        self.session_id = session_id
        self.session_name = name
        self.windows = windows
        self.active_window = active_window


class FakeServer:
    def __init__(self, sessions: list[FakeSession]) -> None:
        self.sessions = sessions


class FakeCommandResult:
    def __init__(self, stdout: list[str]) -> None:
        self.stdout = stdout
        self.stderr: list[str] = []
        self.returncode = 0


class BulkFakeServer:
    def __init__(self) -> None:
        self.calls: list[tuple[str, ...]] = []

    def cmd(self, *args: str) -> FakeCommandResult:
        self.calls.append(tuple(args))
        if args[:2] == ("list-sessions", "-F"):
            return FakeCommandResult(
                [
                    "$1\talpha",
                    "$2\tbeta",
                ]
            )
        if args[:2] == ("list-windows", "-a"):
            return FakeCommandResult(
                [
                    "$1\t@1\tdev\t1",
                    "$1\t@2\tops\t0",
                    "$2\t@3\tshell\t1",
                ]
            )
        if args[:2] == ("list-panes", "-a"):
            return FakeCommandResult(
                [
                    "$1\t@1\t%1\teditor\t1\t/tmp/work/project-alpha",
                    "$1\t@2\t%2\tlogs\t0\t/tmp/work/project-alpha/logs",
                    "$2\t@3\t%3\tshell\t1\t/tmp/work/project-beta",
                ]
            )
        raise AssertionError(args)


class FakePaneWithPaneCurrentPath:
    def __init__(self, pane_id: str, title: str, cwd: str) -> None:
        self.pane_id = pane_id
        self.pane_title = title
        self.pane_current_path = cwd


def test_build_session_info_uses_active_window_and_leaves_git_fields_unset() -> None:
    pane_a = FakePane("%1", "editor", "/tmp/work/project-alpha")
    pane_b = FakePane("%2", "server", "/tmp/work/project-beta")
    window = FakeWindow("@1", "dev", [pane_a, pane_b], pane_a)
    session = FakeSession("$1", "alpha", [window], window)

    info = build_session_info(session)

    assert info.name == "alpha"
    assert info.active_window_id == "@1"
    assert info.active_pane_id == "%1"
    assert info.windows[0].panes[0].cwd == Path("/tmp/work/project-alpha")
    assert info.windows[0].panes[0].is_active is True
    assert info.windows[0].panes[1].is_active is False
    assert info.windows[0].panes[0].git is None
    assert info.primary_git is None
    assert info.secondary_git == ()


def test_build_session_info_marks_active_window_across_multiple_windows() -> None:
    pane_a = FakePane("%1", "editor", "/tmp/work/project-alpha")
    pane_b = FakePane("%2", "server", "/tmp/work/project-beta")
    pane_c = FakePane("%3", "logs", "/tmp/work/project-gamma")
    first_window = FakeWindow("@1", "dev", [pane_a], pane_a)
    second_window = FakeWindow("@2", "ops", [pane_b, pane_c], pane_c)
    session = FakeSession("$1", "alpha", [first_window, second_window], second_window)

    info = build_session_info(session)

    assert info.active_window_id == "@2"
    assert info.active_pane_id == "%3"
    assert info.windows[0].is_active is False
    assert info.windows[1].is_active is True
    assert info.windows[1].panes[0].is_active is False
    assert info.windows[1].panes[1].is_active is True


def test_build_all_session_info_adapts_each_server_session() -> None:
    alpha_pane = FakePane("%1", "editor", "/tmp/work/project-alpha")
    beta_pane = FakePane("%2", "shell", "/tmp/work/project-beta")
    alpha_window = FakeWindow("@1", "dev", [alpha_pane], alpha_pane)
    beta_window = FakeWindow("@2", "shell", [beta_pane], beta_pane)
    server = FakeServer(
        [
            FakeSession("$1", "alpha", [alpha_window], alpha_window),
            FakeSession("$2", "beta", [beta_window], beta_window),
        ]
    )

    info = build_all_session_info(server)

    assert tuple(session.name for session in info) == ("alpha", "beta")
    assert tuple(session.active_window_id for session in info) == ("@1", "@2")


def test_build_all_session_info_uses_bulk_tmux_queries_when_available() -> None:
    server = BulkFakeServer()

    info = build_all_session_info(server)

    assert tuple(session.name for session in info) == ("alpha", "beta")
    assert info[0].active_window_id == "@1"
    assert info[0].active_pane_id == "%1"
    assert info[0].windows[1].panes[0].cwd == Path("/tmp/work/project-alpha/logs")
    assert info[1].active_window_id == "@3"
    assert server.calls == [
        ("list-sessions", "-F", "#{session_id}\t#{session_name}"),
        (
            "list-windows",
            "-a",
            "-F",
            "#{session_id}\t#{window_id}\t#{window_name}\t#{window_active}",
        ),
        (
            "list-panes",
            "-a",
            "-F",
            "#{session_id}\t#{window_id}\t#{pane_id}\t#{pane_title}\t#{pane_active}\t#{pane_current_path}",
        ),
    ]


def test_build_session_info_reads_pane_current_path_when_current_path_missing() -> None:
    pane = FakePaneWithPaneCurrentPath("%1", "editor", "/tmp/work/project-alpha")
    window = FakeWindow("@1", "dev", [pane], pane)
    session = FakeSession("$1", "alpha", [window], window)

    info = build_session_info(session)

    assert info.windows[0].panes[0].cwd == Path("/tmp/work/project-alpha")


def test_attach_git_metadata_skips_inactive_panes_when_secondary_hints_disabled(
    monkeypatch,
) -> None:
    active_pane = FakePane("%1", "editor", "/tmp/work/project-alpha")
    inactive_pane = FakePane("%2", "logs", "/tmp/work/project-beta")
    window = FakeWindow("@1", "dev", [active_pane, inactive_pane], active_pane)
    session = build_session_info(FakeSession("$1", "alpha", [window], window))
    probed_paths: list[Path] = []

    def fake_probe_git_info(path: Path) -> GitInfo:
        probed_paths.append(path)
        return GitInfo(repo_root=path, repo_name=path.name, branch="main")

    monkeypatch.setattr(
        "tmux_session_picker.tmux_state.probe_git_info",
        fake_probe_git_info,
    )
    monkeypatch.setattr(
        "tmux_session_picker.tmux_state.collect_secondary_git",
        lambda panes, active_pane_id: (_ for _ in ()).throw(AssertionError("unexpected secondary probe")),
    )

    enriched = attach_git_metadata(
        session,
        include_secondary_git_hints=False,
    )

    assert probed_paths == [Path("/tmp/work/project-alpha")]
    assert enriched.primary_git is not None
    assert enriched.primary_git.repo_name == "project-alpha"
    assert enriched.windows[0].panes[0].git is not None
    assert enriched.windows[0].panes[1].git is None


def test_attach_git_metadata_skips_active_panes_in_inactive_windows_when_secondary_hints_disabled(
    monkeypatch,
) -> None:
    current_window_pane = FakePane("%1", "editor", "/tmp/work/project-alpha")
    other_window_pane = FakePane("%2", "logs", "/tmp/work/project-beta")
    current_window = FakeWindow("@1", "dev", [current_window_pane], current_window_pane)
    other_window = FakeWindow("@2", "ops", [other_window_pane], other_window_pane)
    session = build_session_info(
        FakeSession("$1", "alpha", [current_window, other_window], current_window),
    )
    probed_paths: list[Path] = []

    def fake_probe_git_info(path: Path) -> GitInfo:
        probed_paths.append(path)
        return GitInfo(repo_root=path, repo_name=path.name, branch="main")

    monkeypatch.setattr(
        "tmux_session_picker.tmux_state.probe_git_info",
        fake_probe_git_info,
    )

    enriched = attach_git_metadata(
        session,
        include_secondary_git_hints=False,
    )

    assert probed_paths == [Path("/tmp/work/project-alpha")]
    assert enriched.windows[0].panes[0].git is not None
    assert enriched.windows[1].panes[0].git is None
