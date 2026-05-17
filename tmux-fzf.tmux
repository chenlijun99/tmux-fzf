#!/usr/bin/env bash

CURRENT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"
tmux bind-key f display-popup -E -w 60% -h 60% "$CURRENT_DIR/scripts/main_fzf.sh"
tmux bind-key w display-popup -E -w 60% -h 60% "$CURRENT_DIR/scripts/main_fzf.sh windows"
