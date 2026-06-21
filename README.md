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

## Provider Manifests

Session roots can opt into extra row and preview providers with a
`.tmux-session-picker.json` manifest. The picker discovers manifests by walking
up from each pane's current working directory and loading any matching file it
finds.

Example manifest:

```json
{
  "providers": [
    {
      "id": "demo.workspace",
      "title": "Workspace tag",
      "capabilities": ["row", "preview"],
      "command": ["demo-provider", "workspace"]
    }
  ]
}
```

Manifests are not trusted automatically. Trust is explicit and terminal-only:

```sh
tmux-session-picker trust-manifest /path/to/.tmux-session-picker.json
```

That command writes the manifest's trust key to the shared trust store. Startup
loading and `trust-manifest` use the same path resolution:

1. `TMUX_SESSION_PICKER_MANIFEST_TRUST_STORE` if set
2. `$XDG_STATE_HOME/tmux-session-picker/trusted-manifests.json`
3. `~/.local/state/tmux-session-picker/trusted-manifests.json`

If a manifest changes, its digest changes too, so it must be trusted again.
Untrusted manifests are skipped and reported in runtime state health output.

## Provider Execution Model

Built-in metadata stays eager so the picker can render stable rows and preview
basics before `fzf` opens.

- Row providers are eager. Built-in row providers and any trusted manifest row
  providers run during startup, and their output is stored directly in each row.
- Core preview sections are eager. Session name, git metadata, and window
  summaries are rendered ahead of time.
- Extra preview providers are lazy. Trusted manifest preview providers are
  stored as definitions in runtime state and executed only when a preview is
  requested for the selected session.

This split keeps navigation fast while still allowing richer preview content
from trusted external providers.

## Reloading

TPM executes plugin `*.tmux` files as shell scripts. To reload this plugin
manually, run:

```sh
/home/lijun.chen/.local/share/tmux/plugins/tmux-fzf/tmux-session-picker.tmux
```

Do not use `tmux source-file` on `tmux-session-picker.tmux`; that file is a TPM
entrypoint, not a tmux config snippet.
