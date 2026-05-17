# tmux-fzf

Quickly switch between tmux sessions and windows using fzf with live previews and a modern popup UI.

## Usage

### Tmux key bindings

* `prefix + f`: Open **Session** selector (default).
* `prefix + w`: Open **Window** selector.

### FZF window key bindings

#### Session Mode (started with `prefix + f`)
* `focus` (hover): Live preview of the highlighted session.
* `Enter`: Switch to the selected session.
* `Ctrl-w`: Toggle to **Window Mode**.
* `Esc`: Cancel and return to the original session.

#### Window Mode (started with `prefix + w` or toggled from Session Mode)
* `focus` (hover): Live preview of the highlighted window.
* `Enter`: Switch to the selected window.
* `Ctrl-s`: Toggle back to **Session Mode**.
* `Ctrl-d` (supports multi-selection): Kill selected windows.
* `Ctrl-l` (single or double selection): Create link window.
  If two entries are selected, the first one will be the source window and the second one the target.
  If only one entry is selected, a new window in the current session will be created and linked to the selected window.
* `Ctrl-Alt-l` (single selection): Create link window.
  Use the selected window as source window and current window as target window.
* `Esc`: Cancel and return to the original session.

## Features

- **Live Preview:** As you navigate the list, the plugin automatically switches your client to the highlighted session/window for a quick look.
- **Popup UI:** Uses tmux's modern `display-popup` for a clean, centered interface.
- **Context Awareness:** Automatically pre-selects your current session or window when opened.
- **Tiered Navigation:** Quickly jump between session-level and window-level views.

## Requirements

- **tmux 3.2+** (for `display-popup` support).
- **fzf**

## Installation with [Tmux Plugin Manager](https://github.com/tmux-plugins/tpm) (recommended)

Add plugin to the list of TPM plugins in `.tmux.conf`:

```tmux
set -g @plugin 'chenlijun99/tmux-fzf'
```

Hit `prefix + I` to fetch the plugin and source it.

## Manual Installation

Clone the repo:

```
$ git clone https://github.com/chenlijun99/tmux-fzf ~/clone/path
```

Add this line to the bottom of `.tmux.conf`:

    run-shell ~/clone/path/tmux-fzf.tmux

Reload TMUX environment:

    # type this in terminal
    $ tmux source-file ~/.tmux.conf
