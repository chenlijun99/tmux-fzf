#!/usr/bin/env bash

CURRENT_DIR="$( cd "$( dirname "${BASH_SOURCE[0]}" )" && pwd )"

tmux bind-key f run-shell "sh \"$CURRENT_DIR/scripts/launch_popup.sh\""
