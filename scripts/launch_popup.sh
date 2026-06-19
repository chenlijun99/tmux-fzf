#!/usr/bin/env sh

SCRIPT_DIR="$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)"
PROJECT_DIR="$(CDPATH= cd -- "$SCRIPT_DIR/.." && pwd)"
PROJECT_SRC="$PROJECT_DIR/src"

POPUP_WIDTH="$(tmux show-option -gvq @session-picker-popup-width)"
[ -n "$POPUP_WIDTH" ] || POPUP_WIDTH="60%"

POPUP_HEIGHT="$(tmux show-option -gvq @session-picker-popup-height)"
[ -n "$POPUP_HEIGHT" ] || POPUP_HEIGHT="60%"

SESSION_PICKER_EXECUTABLE="$(tmux show-option -gvq @session-picker-executable)"
if [ -z "$SESSION_PICKER_EXECUTABLE" ]; then
    if command -v tmux-session-picker >/dev/null 2>&1; then
        SESSION_PICKER_EXECUTABLE="tmux-session-picker"
    elif [ -x "$HOME/.local/bin/tmux-session-picker" ]; then
        SESSION_PICKER_EXECUTABLE="$HOME/.local/bin/tmux-session-picker"
    else
        tmux display-message "tmux-session-picker executable not found. Set @session-picker-executable to an absolute path."
        exit 127
    fi
fi

tmux set-environment -g TMUX_SESSION_PICKER_EXECUTABLE "$SESSION_PICKER_EXECUTABLE"
tmux set-environment -g TMUX_SESSION_PICKER_PROJECT_SRC "$PROJECT_SRC"
tmux display-popup -E -w "$POPUP_WIDTH" -h "$POPUP_HEIGHT" 'export PYTHONPATH="$TMUX_SESSION_PICKER_PROJECT_SRC${PYTHONPATH:+:$PYTHONPATH}"; exec "$TMUX_SESSION_PICKER_EXECUTABLE"'
