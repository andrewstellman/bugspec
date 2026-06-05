"""Tests for the pytest built-in profile."""

from __future__ import annotations

import pytest

from bugspec.profiles import load_profile, resolve_step_dict

from .conftest import load_fixture, regex_matches_any_line


PROFILE_NAME = "pytest"


def test_loads_from_yaml() -> None:
    profile = load_profile(PROFILE_NAME)
    assert profile.name == PROFILE_NAME
    assert "test_path" in profile.required_vars
    assert "test_class" in profile.optional_vars
    assert "test_method" in profile.optional_vars


def test_renders_command_with_full_vars() -> None:
    profile = load_profile(PROFILE_NAME)
    cmd = profile.render_command(
        {
            "test_path": "tests/test_foo.py",
            "test_class": "TestFoo",
            "test_method": "test_bar",
        }
    )
    assert cmd == "pytest tests/test_foo.py::TestFoo::test_bar -v"


def test_renders_command_strips_trailing_separators_when_optional_omitted() -> None:
    profile = load_profile(PROFILE_NAME)
    cmd = profile.render_command({"test_path": "tests/test_foo.py"})
    # Optional class+method left out → trailing :: stripped.
    assert cmd == "pytest tests/test_foo.py -v"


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
