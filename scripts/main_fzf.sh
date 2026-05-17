#!/usr/bin/env bash

CURRENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SEPARATOR=":"
ORIGINAL_SESSION=$(tmux display-message -p '#S')

################################################################################
#
# @brief Dispatcher for Window actions (the "classic" behavior)
#
################################################################################
window_dispatcher() {
	local key=$1
	shift
	local -a entries=("$@")

	case "$key" in
	"ctrl-d")
		"$CURRENT_DIR/actions/kill-window.sh" "${entries[@]}"
		;;
	"ctrl-l")
		local source_window=$(echo "${entries[0]}" | awk -F"$SEPARATOR" '{print $1, $3}')
		local destination_window=$(echo "${entries[1]}" | awk -F"$SEPARATOR" '{print $1, $3}')
		"$CURRENT_DIR/actions/link-window.sh" "$source_window" "$destination_window"
		;;
	"ctrl-alt-l")
		local source_window=$(echo "${entries[0]}" | awk -F"$SEPARATOR" '{print $1, $3}')
		"$CURRENT_DIR/actions/link-window.sh" "$source_window" -c
		;;
	"Enter")
		local target_window=$(echo "${entries[0]}" | awk -F"$SEPARATOR" -v OFS=' ' '{print $1, $3}')
		"$CURRENT_DIR/actions/enter-window.sh" $target_window
		;;
	esac
}

################################################################################
#
# @brief Main Dispatcher for session and window actions.
#
# This function handles the output from fzf. fzf can return:
# 1. Zero lines: If the user cancelled (Esc).
# 2. One line: If the user pressed 'Enter' and Enter is NOT in the --expect list.
#    The line contains the selected item.
# 3. Two lines: If the user pressed a key that IS in the --expect list.
#    Line 1: The key that was pressed (e.g., 'ctrl-w').
#    Line 2: The selected item.
#
# Note: Some fzf versions/configs might return an empty first line for 'Enter'
# even if it's not in --expect. This dispatcher handles that by normalizing
# empty keys to 'Enter'.
#
# @param mode: The current mode ("sessions" or "windows").
#
################################################################################
command_dispatcher() {
	local mode=$1
	local -a fzf_output

	# Capture all lines of fzf output into an array
	mapfile -t fzf_output

	# Case 1: No output means fzf was cancelled
	if [[ ${#fzf_output[@]} -eq 0 ]]; then
		tmux switch-client -t "=$ORIGINAL_SESSION"
		return
	fi

	local key
	local -a selection
	if [[ ${#fzf_output[@]} -eq 1 ]]; then
		# Case 2: Only one line returned -> Default 'Enter' action
		key="Enter"
		selection=("${fzf_output[0]}")
	else
		# Case 3: Multiple lines returned (usually due to --expect)
		# The first line is the key pressed, the rest are the selected items
		key="${fzf_output[0]}"
		selection=("${fzf_output[@]:1}")

		# Normalize: If the key line is empty, it means 'Enter' was pressed
		if [[ -z "$key" ]]; then key="Enter"; fi
	fi

	if [[ "$mode" == "sessions" ]]; then
		case "$key" in
		"ctrl-w")
			list_windows
			;;
		"Enter")
			tmux switch-client -t "=${selection[0]}"
			;;
		*)
			# Return to original session for any other key or cancel
			tmux switch-client -t "=$ORIGINAL_SESSION"
			;;
		esac
	else
		# Mode is windows
		case "$key" in
		"ctrl-s")
			list_sessions
			;;
		*)
			window_dispatcher "$key" "${selection[@]}"
			;;
		esac
	fi
}

################################################################################
#
# @brief UI for listing windows (Classic mode)
#
################################################################################
list_windows() {
	local windows
	windows=$(tmux list-windows -a -F "#{session_name}$SEPARATOR#{window_name}$SEPARATOR#{window_id}$SEPARATOR#{pane_pid}")

	# Identify the current window in the same format to find its line number
	local current_window
	current_window=$(tmux display-message -p "#{session_name}$SEPARATOR#{window_name}$SEPARATOR#{window_id}$SEPARATOR#{pane_pid}")

	local line_num
	line_num=$(echo "$windows" | grep -n -F "$current_window" | cut -d: -f1)
	line_num=${line_num:-1}

	# NOTE: --sync and start:pos are used for reliable preselection.
	# See comments in list_sessions() for details.
	echo "$windows" |
		fzf --sync --reverse -m --with-nth='..2' -d "$SEPARATOR" \
			--header "Windows: Enter:Switch, Ctrl-s:Sessions, Ctrl-d:Kill, Ctrl-l:Link" \
			--expect "ctrl-l,ctrl-alt-l,Enter,ctrl-d,ctrl-s" \
			--bind "start:pos($line_num)" \
			--bind "focus:execute-silent(tmux switch-client -t \"\$(echo {} | cut -d'$SEPARATOR' -f1,3 --output-delimiter='$SEPARATOR')\")" |
		command_dispatcher "windows"
}
################################################################################
#
# @brief UI for listing sessions (New mode)
#
# NOTE: --sync is important for preselection because it ensures that fzf
# has finished reading all the input lines from the pipe before the interface
# starts and the 'start' event is triggered. Without --sync, start:pos($line_num)
# might attempt to jump to a line that hasn't been loaded yet.
#
################################################################################
list_sessions() {
	local sessions
	sessions=$(tmux list-sessions -F "#S")
	local line_num
	line_num=$(echo "$sessions" | grep -n "^${ORIGINAL_SESSION}$" | cut -d: -f1)
	line_num=${line_num:-1}

	echo "$sessions" |
		fzf --sync --reverse --header "Sessions: Enter:Switch, Ctrl-w:Windows (focus to preview)" \
			--expect "ctrl-w" \
			--bind "start:pos($line_num)" \
			--bind "focus:execute-silent(tmux switch-client -t '={}')" |
		command_dispatcher "sessions"
}

main() {
	if [[ "$1" == "windows" ]]; then
		list_windows
	else
		list_sessions
	fi
}

main "$@"
