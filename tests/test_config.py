import pytest

from tmux_session_picker.config import AppConfig, SessionPreviewMode, parse_options


def test_parse_options_uses_defaults_when_tmux_options_missing() -> None:
    config = parse_options({})

    assert config == AppConfig(
        picker_cmd="fzf",
        popup_width="60%",
        popup_height="60%",
        preview_enabled=True,
        session_preview_mode=SessionPreviewMode.LIVE,
        secondary_git_hints=False,
        show_cwd=True,
        show_branch=True,
    )


def test_parse_options_honors_tmux_overrides() -> None:
    config = parse_options(
        {
            "@session-picker-picker-cmd": "sk",
            "@session-picker-popup-width": "90%",
            "@session-picker-preview": "off",
            "@session-picker-session-preview-mode": "capture",
            "@session-picker-secondary-git-hints": "on",
            "@session-picker-show-cwd": "off",
        }
    )

    assert config.picker_cmd == "sk"
    assert config.popup_width == "90%"
    assert config.preview_enabled is False
    assert config.session_preview_mode is SessionPreviewMode.CAPTURE
    assert config.secondary_git_hints is True
    assert config.show_cwd is False
    assert config.show_branch is True


def test_parse_options_uses_default_preview_mode_for_blank_values() -> None:
    config = parse_options(
        {
            "@session-picker-session-preview-mode": "   ",
        }
    )

    assert config.session_preview_mode is SessionPreviewMode.LIVE


def test_parse_options_normalizes_whitespace_padded_booleans() -> None:
    config = parse_options(
        {
            "@session-picker-preview": "  off  ",
            "@session-picker-secondary-git-hints": "  on  ",
            "@session-picker-show-cwd": "  yes  ",
            "@session-picker-show-branch": "  no  ",
        }
    )

    assert config.preview_enabled is False
    assert config.secondary_git_hints is True
    assert config.show_cwd is True
    assert config.show_branch is False


@pytest.mark.parametrize(
    ("option_name", "value", "expected_message"),
    [
        (
            "@session-picker-preview",
            "maybe",
            "Invalid boolean value for @session-picker-preview: 'maybe'",
        ),
        (
            "@session-picker-session-preview-mode",
            "hover",
            "Invalid session preview mode: 'hover'",
        ),
    ],
)
def test_parse_options_raises_clear_errors_for_invalid_values(
    option_name: str,
    value: str,
    expected_message: str,
) -> None:
    with pytest.raises(ValueError, match=expected_message):
        parse_options({option_name: value})
