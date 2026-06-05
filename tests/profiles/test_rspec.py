"""Tests for the rspec built-in profile."""

from __future__ import annotations

import pytest

from bugspec.profiles import load_profile, resolve_step_dict

from .conftest import load_fixture, regex_matches_any_line


PROFILE_NAME = "rspec"


def test_loads_from_yaml() -> None:
    profile = load_profile(PROFILE_NAME)
    assert profile.name == PROFILE_NAME
    assert profile.required_vars == ["test_path"]
    assert profile.optional_vars == ["test_name"]


def test_renders_command_with_test_name() -> None:
    profile = load_profile(PROFILE_NAME)
    cmd = profile.render_command(
        {"test_path": "spec/encoder_spec.rb", "test_name": "encodes BigDecimal"}
    )
    assert cmd == (
        'bundle exec rspec spec/encoder_spec.rb -e "encodes BigDecimal"'
    )


def test_renders_command_strips_empty_e_flag_when_test_name_omitted() -> None:
    profile = load_profile(PROFILE_NAME)
    cmd = profile.render_command({"test_path": "spec/encoder_spec.rb"})
    assert cmd == "bundle exec rspec spec/encoder_spec.rb"


def test_red_regex_matches_red_fixture() -> None:
    profile = load_profile(PROFILE_NAME)
    pattern = profile.defaults.red_test["expected_stdout_match_regex"]
    text = load_fixture(PROFILE_NAME, "red")
    assert regex_matches_any_line(pattern, text)


def test_red_regex_does_not_match_green_fixture() -> None:
    profile = load_profile(PROFILE_NAME)
    pattern = profile.defaults.red_test["expected_stdout_match_regex"]
    text = load_fixture(PROFILE_NAME, "green")
    assert not regex_matches_any_line(pattern, text)


def test_green_regex_matches_green_fixture() -> None:
    profile = load_profile(PROFILE_NAME)
    pattern = profile.defaults.green_test["expected_stdout_match_regex"]
    text = load_fixture(PROFILE_NAME, "green")
    assert regex_matches_any_line(pattern, text)


def test_green_regex_does_not_match_red_fixture() -> None:
    profile = load_profile(PROFILE_NAME)
    pattern = profile.defaults.green_test["expected_stdout_match_regex"]
    text = load_fixture(PROFILE_NAME, "red")
    assert not regex_matches_any_line(pattern, text)


def test_required_var_validation_fires_when_test_path_missing() -> None:
    profile = load_profile(PROFILE_NAME)
    with pytest.raises(ValueError, match="requires var"):
        resolve_step_dict(
            {},
            profile=profile,
            top_level_vars={},
            step_type="green_test",
            step_name="green_test",
        )
