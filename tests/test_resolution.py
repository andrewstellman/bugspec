"""Cross-cutting tests for the profile resolution algorithm.

Per instruction 198 §"Resolution algorithm", the layered override is:

  explicit step field
    over local step.vars
      over top-level vars
        over profile defaults

Plus: missing required vars fail at load time, unknown vars emit a warning.
"""

from __future__ import annotations

import warnings

import pytest

from bugspec.profiles import (
    build_provenance,
    list_builtin_profiles,
    load_profile,
    resolve_step_dict,
)


def test_list_builtin_profiles_returns_all_ten() -> None:
    names = list_builtin_profiles()
    assert len(names) == 10
    assert set(names) == {
        "maven",
        "pytest",
        "jest",
        "go-test",
        "cargo-test",
        "dotnet-xunit",
        "dotnet-nunit",
        "dotnet-mstest",
        "rspec",
        "sbt",
    }


def test_load_profile_unknown_name_raises_with_available_listed() -> None:
    with pytest.raises(FileNotFoundError, match="Built-in profiles"):
        load_profile("nonexistent-profile")


def test_load_profile_is_cached() -> None:
    a = load_profile("maven")
    b = load_profile("maven")
    assert a is b


def test_explicit_command_overrides_profile_template() -> None:
    profile = load_profile("maven")
    resolved = resolve_step_dict(
        {"command": "echo override"},
        profile=profile,
        top_level_vars={"module": "gson", "test_class": "Bug001"},
        step_type="red_test",
        step_name="red_test",
    )
    assert resolved["command"] == "echo override"


def test_explicit_expected_exit_overrides_profile_default() -> None:
    profile = load_profile("maven")
    resolved = resolve_step_dict(
        {"expected_exit": 42},
        profile=profile,
        top_level_vars={"module": "gson", "test_class": "Bug001"},
        step_type="red_test",
        step_name="red_test",
    )
    assert resolved["expected_exit"] == 42


def test_local_vars_override_top_level_vars() -> None:
    profile = load_profile("maven")
    resolved = resolve_step_dict(
        {"vars": {"test_class": "OverrideTest"}},
        profile=profile,
        top_level_vars={"module": "gson", "test_class": "Bug001"},
        step_type="sanity_test",
        step_name="sanity_tests[0]",
    )
    assert "OverrideTest" in resolved["command"]
    assert "Bug001" not in resolved["command"]


def test_top_level_vars_used_when_no_local_override() -> None:
    profile = load_profile("maven")
    resolved = resolve_step_dict(
        {},
        profile=profile,
        top_level_vars={"module": "gson", "test_class": "Bug001"},
        step_type="green_test",
        step_name="green_test",
    )
    assert resolved["command"] == (
        "mvn -pl gson test -Dtest=Bug001 -B"
    )


def test_profile_defaults_fill_in_missing_fields() -> None:
    profile = load_profile("maven")
    resolved = resolve_step_dict(
        {},
        profile=profile,
        top_level_vars={"module": "gson", "test_class": "Bug001"},
        step_type="red_test",
        step_name="red_test",
    )
    assert resolved["expected_exit"] == "nonzero"
    assert resolved["expected_stdout_match_regex"] == (
        r"Tests run: [1-9]\d*,.*(?:Failures|Errors): [1-9]"
    )
    assert resolved["timeout_seconds"] == 1800


def test_missing_required_var_raises_at_resolution() -> None:
    profile = load_profile("maven")
    with pytest.raises(ValueError, match="requires var"):
        resolve_step_dict(
            {},
            profile=profile,
            top_level_vars={"module": "gson"},  # missing test_class
            step_type="red_test",
            step_name="red_test",
        )


def test_unknown_var_emits_warning_not_error() -> None:
    profile = load_profile("maven")
    with warnings.catch_warnings(record=True) as captured:
        warnings.simplefilter("always")
        resolved = resolve_step_dict(
            {},
            profile=profile,
            top_level_vars={
                "module": "gson",
                "test_class": "Bug001",
                "stale_var": "ignored",
            },
            step_type="red_test",
            step_name="red_test",
        )
        # Resolved spec still works fine.
        assert "Bug001" in resolved["command"]
        # And a UserWarning fired.
        unknown = [
            w for w in captured if "unknown" in str(w.message).lower()
        ]
        assert unknown, [str(w.message) for w in captured]


def test_no_profile_no_command_raises() -> None:
    with pytest.raises(ValueError, match="No command and no profile"):
        resolve_step_dict(
            {},
            profile=None,
            top_level_vars={},
            step_type="red_test",
            step_name="red_test",
        )


def test_no_profile_with_explicit_command_passes_through() -> None:
    resolved = resolve_step_dict(
        {"command": "echo hi", "expected_exit": "zero"},
        profile=None,
        top_level_vars={},
        step_type="red_test",
        step_name="red_test",
    )
    assert resolved["command"] == "echo hi"
    assert resolved["expected_exit"] == "zero"


def test_provenance_marks_explicit_command_as_explicit() -> None:
    profile = load_profile("maven")
    prov = build_provenance(
        {"command": "echo override"}, profile=profile, step_type="red_test"
    )
    assert prov["command"] == "explicit"


def test_provenance_marks_template_command_as_from_profile_template() -> None:
    profile = load_profile("maven")
    prov = build_provenance({}, profile=profile, step_type="red_test")
    assert prov["command"] == "from profile template"
    assert prov["expected_exit"] == "profile default"


def test_provenance_no_profile_marks_command_default() -> None:
    prov = build_provenance(
        {"command": "echo hi"}, profile=None, step_type="red_test"
    )
    assert prov["command"] == "explicit"


def test_provenance_for_step_with_no_profile_at_all() -> None:
    prov = build_provenance(None, profile=None, step_type="red_test")
    # No profile + no explicit command → falls through to spec-level default.
    assert prov["command"] == "default"
