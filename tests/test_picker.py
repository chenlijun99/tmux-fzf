from tmux_session_picker.picker import parse_selected_session_id


def test_parse_selected_session_id_reads_hidden_session_key() -> None:
    output = "$1\talpha  project-alpha  main\n"

    assert parse_selected_session_id(output) == "$1"


def test_parse_selected_session_id_returns_none_for_cancel() -> None:
    assert parse_selected_session_id("") is None


def test_parse_selected_session_id_uses_last_non_empty_tab_delimited_row() -> None:
    output = "query text\n\n$1\talpha\n$2\tbeta\n"

    assert parse_selected_session_id(output) == "$2"
