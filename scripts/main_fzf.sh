#!/usr/bin/env bash

CURRENT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
SEPARATOR=":"
ORIGINAL_SESSION=$(tmux display-message -p '#{client_session}')
ORIGINAL_LAST_SESSION=$(tmux display-message -p '#{client_last_session}')

switch_client_exact() {
	local target_session=$1

	if [[ -n "$target_session" ]]; then
		tmux switch-client -t "=$target_session"
	fi
}

restore_original_session_history() {
	local current_session
	local current_last_session

	current_session=$(tmux display-message -p '#{client_session}')
	current_last_session=$(tmux display-message -p '#{client_last_session}')

	if [[ "$current_session" == "$ORIGINAL_SESSION" && "$current_last_session" == "$ORIGINAL_LAST_SESSION" ]]; then
		return
	fi

	# Replay the original client history when tmux knows what the previous
	# session was before live preview began.
	if [[ -n "$ORIGINAL_LAST_SESSION" && "$current_session" != "$ORIGINAL_LAST_SESSION" ]]; then
		switch_client_exact "$ORIGINAL_LAST_SESSION"
	fi

	if [[ "$(tmux display-message -p '#{client_session}')" != "$ORIGINAL_SESSION" ]]; then
		switch_client_exact "$ORIGINAL_SESSION"
	fi
}

confirm_session_switch() {
	local target_session=$1
	local current_session
	local current_last_session

	if [[ -z "$target_session" || "$target_session" == "$ORIGINAL_SESSION" ]]; then
		restore_original_session_history
		return
	fi

	current_session=$(tmux display-message -p '#{client_session}')
	current_last_session=$(tmux display-message -p '#{client_last_session}')

	# Avoid a redundant switch when the preview already matches the desired
	# "original session -> target session" history.
	if [[ "$current_session" == "$target_session" && "$current_last_session" == "$ORIGINAL_SESSION" ]]; then
		return
	fi

	if [[ "$current_session" != "$ORIGINAL_SESSION" ]]; then
		switch_client_exact "$ORIGINAL_SESSION"
	fi

	switch_client_exact "$target_session"
}

confirm_window_switch() {
	local target_session=$1
	local target_window=$2
	local current_session
	local current_last_session

	if [[ -z "$target_session" || "$target_session" == "$ORIGINAL_SESSION" ]]; then
		restore_original_session_history
		tmux select-window -t "$target_window"
		return
	fi

	current_session=$(tmux display-message -p '#{client_session}')
	current_last_session=$(tmux display-message -p '#{client_last_session}')

	if [[ "$current_session" == "$target_session" && "$current_last_session" == "$ORIGINAL_SESSION" ]]; then
		tmux select-window -t "$target_window"
		return
	fi

	if [[ "$current_session" != "$ORIGINAL_SESSION" ]]; then
		switch_client_exact "$ORIGINAL_SESSION"
	fi

	switch_client_exact "$target_session"
	tmux select-window -t "$target_window"
}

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
		local target_session
		local target_window
		target_session=$(echo "${entries[0]}" | awk -F"$SEPARATOR" '{print $1}')
		target_window=$(echo "${entries[0]}" | awk -F"$SEPARATOR" '{print $3}')
		confirm_window_switch "$target_session" "$target_window"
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
		restore_original_session_history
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
			confirm_session_switch "${selection[0]}"
			;;
		*)
			# Return to original session for any other key or cancel
			restore_original_session_history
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
	line_num=$(echo "$sessions" | grep -n -x -F "$ORIGINAL_SESSION" | cut -d: -f1)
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
