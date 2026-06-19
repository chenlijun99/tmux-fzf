from __future__ import annotations

from argparse import ArgumentParser
from pathlib import Path
import os
import subprocess
import sys


def _parse_session_by_name(rows: list[str]) -> dict[str, str]:
    return {
        row.split("\t", 1)[1].split("  ", 1)[0]: row.split("\t", 1)[0]
        for row in rows
    }

def _state_file_from_env() -> Path | None:
    state_file = os.environ.get("TMUX_SESSION_PICKER_STATE_FILE")
    if not state_file:
        return None
    return Path(state_file)


def main() -> int:
    parser = ArgumentParser()
    parser.add_argument("--state-file", type=Path)
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--executable", required=True)
    args, _extra_args = parser.parse_known_args()

    state_file = args.state_file or _state_file_from_env()
    events = args.scenario.split(",")
    rows = [line.rstrip("\n") for line in sys.stdin if line.strip()]
    session_by_name = _parse_session_by_name(rows)

    for event in events:
        if event.startswith("focus-"):
            if state_file is None:
                raise RuntimeError("missing --state-file for focus scenario")
            session_name = event.removeprefix("focus-")
            subprocess.run(
                [
                    args.executable,
                    "-m",
                    "tmux_session_picker.cli",
                    "focus",
                    "--state-file",
                    str(state_file),
                    "--session-id",
                    session_by_name[session_name],
                ],
                check=True,
            )
        elif event == "cancel":
            return 0
        elif event.startswith("confirm-"):
            session_name = event.removeprefix("confirm-")
            sys.stdout.write(f"{session_by_name[session_name]}\t{session_name}\n")
            return 0

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
