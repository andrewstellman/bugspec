"""Tests for the dotnet-xunit built-in profile."""

from __future__ import annotations

import pytest

from bugspec.profiles import load_profile, resolve_step_dict

from .conftest import load_fixture, regex_matches_any_line


PROFILE_NAME = "dotnet-xunit"


def test_loads_from_yaml() -> None:
    profile = load_profile(PROFILE_NAME)
    assert profile.name == PROFILE_NAME
    assert set(profile.required_vars) == {"project", "test_class"}


def test_renders_command() -> None:
    profile = load_profile(PROFILE_NAME)
    cmd = profile.render_command(
        {"project": "Encoder.Tests", "test_class": "EncoderTests"}
    )
    assert cmd == (
        'dotnet test Encoder.Tests --filter '
        '"FullyQualifiedName~EncoderTests" '
        '--logger "console;verbosity=normal"'
    )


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
    # Red fixture's "Failed!" banner is the failure variant, NOT
    # "Passed!  ... Passed: N". The xunit green regex is `Passed!.*Passed:
    # [1-9]` which the failure summary won't contain.
    assert not regex_matches_any_line(pattern, text)


def test_required_var_validation_fires_when_project_missing() -> None:
    profile = load_profile(PROFILE_NAME)
    with pytest.raises(ValueError, match="requires var"):
        resolve_step_dict(
            {},
            profile=profile,
            top_level_vars={"test_class": "Foo"},
            step_type="red_test",
            step_name="red_test",
        )
