from pathlib import Path
import subprocess
import sys


def test_pick_flow_restores_history_on_cancel_and_switches_on_confirm(
    tmp_path: Path,
) -> None:
    test_root = Path(__file__).resolve().parents[1]
    helper = test_root / "support" / "tmux_test_server.py"
    fake_picker = test_root / "support" / "fake_picker_backend.py"

    completed = subprocess.run(
        [
            sys.executable,
            str(helper),
            "--fake-picker",
            str(fake_picker),
            "--prime-history",
            "--scenario",
            "focus-beta,cancel,focus-beta,confirm-beta",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 0, completed.stderr
    assert "cancel_session=alpha" in completed.stdout
    assert "cancel_last=beta" in completed.stdout
    assert "confirm_session=beta" in completed.stdout
    assert "confirm_last=alpha" in completed.stdout


def test_pick_flow_reports_blank_last_session_restore_failure(
    tmp_path: Path,
) -> None:
    test_root = Path(__file__).resolve().parents[1]
    helper = test_root / "support" / "tmux_test_server.py"
    fake_picker = test_root / "support" / "fake_picker_backend.py"

    completed = subprocess.run(
        [
            sys.executable,
            str(helper),
            "--fake-picker",
            str(fake_picker),
            "--scenario",
            "focus-beta,cancel",
        ],
        capture_output=True,
        text=True,
        check=False,
    )

    assert completed.returncode == 1
    assert "failed to restore tmux last-session history" in completed.stderr
