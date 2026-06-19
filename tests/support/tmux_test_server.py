from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import os
import shlex
import shutil
import subprocess
import sys
import tempfile
import time


def _resolve_tmux_bin() -> Path:
    tmux = shutil.which("tmux")
    if tmux is not None:
        return Path(tmux)

    for candidate in Path("/nix/store").glob("*/bin/tmux"):
        if candidate.is_file():
            return candidate

    raise FileNotFoundError("tmux")


TMUX_BIN = _resolve_tmux_bin()
REPO_ROOT = Path(__file__).resolve().parents[2]
SRC_DIR = REPO_ROOT / "src"


def run_tmux(
    socket_name: str,
    *args: str,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [str(TMUX_BIN), "-L", socket_name, "-f", "/dev/null", *args],
        check=True,
        capture_output=True,
        text=True,
        env=env,
    )


def _wait_for_client(socket_name: str, timeout_seconds: float = 5.0) -> str:
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        completed = run_tmux(socket_name, "list-clients", "-F", "#{client_name}")
        clients = [line for line in completed.stdout.splitlines() if line.strip()]
        if clients:
            return clients[0]
        time.sleep(0.05)
    raise RuntimeError("tmux control client did not attach in time")


def _picker_cmd(fake_picker: str, scenario: str) -> str:
    return shlex.join(
        [
            sys.executable,
            fake_picker,
            "--scenario",
            scenario,
            "--executable",
            sys.executable,
        ]
    )


def _run_cli(env: dict[str, str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-m", "tmux_session_picker.cli"],
        capture_output=True,
        text=True,
        check=False,
        env=env,
    )


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--fake-picker", required=True)
    parser.add_argument("--prime-history", action="store_true")
    parser.add_argument("--scenario", required=True)
    args = parser.parse_args()

    with tempfile.TemporaryDirectory() as tmp_dir:
        socket_name = f"tmux-session-picker-test-{os.getpid()}"
        alpha_repo = Path(tmp_dir) / "alpha"
        beta_repo = Path(tmp_dir) / "beta"
        alpha_repo.mkdir()
        beta_repo.mkdir()

        subprocess.run(
            ["git", "init", "-b", "main"],
            cwd=alpha_repo,
            check=True,
            capture_output=True,
        )
        subprocess.run(
            ["git", "init", "-b", "feature-x"],
            cwd=beta_repo,
            check=True,
            capture_output=True,
        )

        run_tmux(socket_name, "new-session", "-d", "-s", "alpha", "-c", str(alpha_repo))
        run_tmux(socket_name, "new-session", "-d", "-s", "beta", "-c", str(beta_repo))
        control = subprocess.Popen(
            [
                str(TMUX_BIN),
                "-L",
                socket_name,
                "-f",
                "/dev/null",
                "-C",
                "attach-session",
                "-t",
                "alpha",
            ],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )

        try:
            client_name = _wait_for_client(socket_name)
            if args.prime_history:
                run_tmux(socket_name, "switch-client", "-c", client_name, "-t", "beta")
                run_tmux(socket_name, "switch-client", "-c", client_name, "-t", "alpha")
            env = os.environ.copy()
            env["PATH"] = f"{TMUX_BIN.parent}:{env.get('PATH', '')}"
            existing_pythonpath = env.get("PYTHONPATH")
            env["PYTHONPATH"] = (
                str(SRC_DIR)
                if not existing_pythonpath
                else f"{SRC_DIR}{os.pathsep}{existing_pythonpath}"
            )
            env["TMUX"] = ""
            env["TMUX_SESSION_PICKER_SOCKET_NAME"] = socket_name
            env["TMUX_SESSION_PICKER_TARGET_CLIENT"] = client_name
            env["TMUX_SESSION_PICKER_PICKER_CMD"] = _picker_cmd(
                args.fake_picker,
                args.scenario,
            )

            cancel = _run_cli(env)
            if cancel.returncode != 0:
                sys.stderr.write(cancel.stderr)
                return cancel.returncode
            cancel_session = run_tmux(
                socket_name,
                "display-message",
                "-p",
                "-c",
                client_name,
                "#{client_session}",
            ).stdout.strip()
            cancel_last = run_tmux(
                socket_name,
                "display-message",
                "-p",
                "-c",
                client_name,
                "#{client_last_session}",
            ).stdout.strip()

            env["TMUX_SESSION_PICKER_PICKER_CMD"] = _picker_cmd(
                args.fake_picker,
                "focus-beta,confirm-beta",
            )
            confirm = _run_cli(env)
            if confirm.returncode != 0:
                sys.stderr.write(confirm.stderr)
                return confirm.returncode
            confirm_session = run_tmux(
                socket_name,
                "display-message",
                "-p",
                "-c",
                client_name,
                "#{client_session}",
            ).stdout.strip()
            confirm_last = run_tmux(
                socket_name,
                "display-message",
                "-p",
                "-c",
                client_name,
                "#{client_last_session}",
            ).stdout.strip()
        finally:
            control.terminate()
            control.wait(timeout=5)
            subprocess.run(
                [str(TMUX_BIN), "-L", socket_name, "-f", "/dev/null", "kill-server"],
                check=False,
                capture_output=True,
                text=True,
            )

    print(f"cancel_session={cancel_session}")
    print(f"cancel_last={cancel_last}")
    print(f"confirm_session={confirm_session}")
    print(f"confirm_last={confirm_last}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
