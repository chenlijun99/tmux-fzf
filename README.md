# tmux-session-picker

Session-only tmux picker with git-aware rows, rich previews, and optional live
preview while navigating.

## Features

- Python implementation packaged as a normal CLI app
- `libtmux`-based session discovery
- active-pane branch shown directly in each row
- metadata preview plus `live|capture|off` session preview modes
- optional secondary repo hints from other panes

## Requirements

- tmux 3.2+
- fzf
- Python 3.12+
- an installed `tmux-session-picker` executable on `PATH`

## Installation

Install the Python app first, then load the tmux plugin entrypoint.

For a local checkout, prefer an editable install so the CLI follows the repo
without rebuilding on every change.

Primary option with `pipx`:

```sh
pipx install --editable /path/to/tmux-session-picker
```

Alternative with `uv` if you already use it:

```sh
uv tool install --editable /path/to/tmux-session-picker
```

If you install this repo through TPM, the path will usually be your TPM clone,
for example:

```sh
pipx install --editable ~/.tmux/plugins/tmux-fzf
```

Then load [tmux-session-picker.tmux](/home/lijun.chen/.local/share/tmux/plugins/tmux-fzf/tmux-session-picker.tmux:1)
from your tmux config or through TPM.

The popup now runs the installed `tmux-session-picker` executable directly. It
does not call `uv run ...`, so `uv` does not need to exist inside tmux's
runtime environment. By default, the launcher tries:

1. `@session-picker-executable` if you set it
2. `tmux-session-picker` from tmux's `PATH`
3. `$HOME/.local/bin/tmux-session-picker` for the common `pipx` install case

The popup launcher also prepends this checkout's `src/` directory to
`PYTHONPATH`, so the tmux popup uses the current plugin source even if your tool
installer cached an older wheel for the same version.

## Configuration

- `@session-picker-picker-cmd`
- `@session-picker-executable`
- `@session-picker-popup-width`
- `@session-picker-popup-height`
- `@session-picker-preview`
- `@session-picker-session-preview-mode`
- `@session-picker-secondary-git-hints`
- `@session-picker-show-cwd`
- `@session-picker-show-branch`

`@session-picker-executable` defaults to `tmux-session-picker`. Set it to an
absolute path if tmux's `PATH` differs from your shell, for example:

```tmux
set -g @session-picker-executable "/home/me/.local/bin/tmux-session-picker"
```

## Reloading

TPM executes plugin `*.tmux` files as shell scripts. To reload this plugin
manually, run:

```sh
/home/lijun.chen/.local/share/tmux/plugins/tmux-fzf/tmux-session-picker.tmux
```

Do not use `tmux source-file` on `tmux-session-picker.tmux`; that file is a TPM
entrypoint, not a tmux config snippet.
