"""Built-in profile registry and loader for bugspec v0.3.0.

A profile encodes the per-runner boilerplate that every spec using that
runner would otherwise have to author by hand: the command-template shape,
the canonical "tests actually ran" regex for red and green, the expected
exit code per step type, and the default timeout. Profiles bundle these
defaults so a spec author only needs to declare `profile: maven` plus a
`vars` block with the per-spec inputs (module, test_class, etc.).

User-supplied profile directories (a future `--profile-dir` flag or
`~/.config/bugspec/profiles/`) are explicitly deferred to v0.3.1 — this
module loads only the built-in YAML files shipped alongside it under
`bugspec/profiles/<name>.yaml`.

Resolution algorithm (per instruction 198 §"Resolution algorithm"):

  For each step (red_test, green_test, sanity_tests[i]):
    1. Profile for step = top-level `spec.profile` (sanity inherits).
    2. Vars = step.vars over top-level spec.vars over {}.
    3. Command:
         explicit step.command → use as-is
         else profile.templates.command.format(**vars) → rendered
         else raise (no command for this step)
    4. Each of (expected_exit, expected_stdout_match,
       expected_stdout_match_regex, expected_stderr_match,
       expected_stderr_match_regex, timeout_seconds):
         explicit on step → use
         else profile.defaults[<step_type>][<field>] → use
         else fall back to the spec.py default for that field (or omit).
"""

from __future__ import annotations

import pathlib
import warnings
from typing import Any

import yaml
from pydantic import BaseModel, ConfigDict, Field


_BUILTIN_PROFILES_DIR = pathlib.Path(__file__).parent


# --- Profile model -----------------------------------------------------------


class ProfileDefaults(BaseModel):
    """Per-step-type default fields a profile declares.

    All sub-blocks (`red_test`, `green_test`, `sanity_test`) are optional;
    when a block is absent the resolver falls through to the spec.py
    field default for any field not explicitly set on the spec step.

    v0.3.1 adds `pre_test` — a spec-level sub-block (not per-step) with
    `command` + `suggested_fix` keys. No built-in profile actually sets
    these; they're declared null so the shape is consistent across all
    profiles and so user-supplied profiles can extend.
    """

    model_config = ConfigDict(extra="forbid")

    red_test: dict[str, Any] = Field(default_factory=dict)
    green_test: dict[str, Any] = Field(default_factory=dict)
    sanity_test: dict[str, Any] = Field(default_factory=dict)
    pre_test: dict[str, Any] = Field(default_factory=dict)


class ProfileTemplates(BaseModel):
    """The command template(s) a profile renders for each step."""

    model_config = ConfigDict(extra="forbid")

    command: str


class Profile(BaseModel):
    """One loaded profile (parsed `bugspec/profiles/<name>.yaml`)."""

    model_config = ConfigDict(extra="forbid")

    name: str
    description: str = ""
    required_vars: list[str] = Field(default_factory=list)
    optional_vars: list[str] = Field(default_factory=list)
    templates: ProfileTemplates
    defaults: ProfileDefaults = Field(default_factory=ProfileDefaults)

    # --- Rendering -----------------------------------------------------------

    def known_vars(self) -> set[str]:
        return set(self.required_vars) | set(self.optional_vars)

    def render_command(self, vars_dict: dict[str, Any]) -> str:
        """Render the command template with `vars_dict`.

        Missing optional vars render as empty strings so `pytest
        {test_path}::{test_class}::{test_method}` can collapse to
        `pytest tests/foo.py::` (acceptable degradation). The resolver
        post-processes the rendered command to strip the trailing
        empty `::` segments via :func:`_strip_trailing_separators` for
        the cases where that matters; for now we just substitute.
        """
        # Build a SafeDict that returns "" for missing keys so optional
        # vars left out by the spec author don't blow up the format.
        safe = _SafeFormatDict(vars_dict)
        rendered = self.templates.command.format_map(safe)
        return _strip_trailing_separators(rendered)


class _SafeFormatDict(dict):
    """Format-mapping that returns "" for missing keys instead of KeyError."""

    def __missing__(self, key: str) -> str:  # noqa: D401 — protocol method
        return ""


def _strip_trailing_separators(command: str) -> str:
    """Trim empty `::` segments left by absent optional pytest vars.

    `pytest tests/x.py::::` → `pytest tests/x.py`.
    `pytest tests/x.py:::: -v` → `pytest tests/x.py -v`.
    `pytest tests/x.py::TestClass::` → `pytest tests/x.py::TestClass`.
    Also strips empty `-t ""` / `-e ""` flags emitted by the jest/rspec
    profiles when `test_name` is omitted.
    """
    import re as _re

    # Collapse any run of 2+ colons followed by whitespace or end-of-string
    # down to nothing — this handles both trailing and mid-string runs.
    command = _re.sub(r"(:){2,}(?=\s|$)", "", command)
    # Also strip the colons that appear immediately AFTER another :: token
    # before a non-whitespace segment (the legitimate `tests/x.py::TestClass::`
    # case is covered by the regex above since the trailing `::` is at end).
    # Strip empty quoted flags: `-t ""` / `-e ""`.
    command = _re.sub(r' -[te]\s+""', "", command)
    command = _re.sub(r" -[te]\s+''", "", command)
    return command.rstrip()


# --- Loader + registry -------------------------------------------------------


_CACHE: dict[str, Profile] = {}


def list_builtin_profiles() -> list[str]:
    """Return the sorted list of built-in profile names (sans `.yaml`)."""
    return sorted(p.stem for p in _BUILTIN_PROFILES_DIR.glob("*.yaml"))


def load_profile(name: str) -> Profile:
    """Load a built-in profile by name (e.g. `"maven"`).

    Raises `FileNotFoundError` if no built-in profile of that name exists.
    Cached: the second call for a given name returns the same object.
    """
    if name in _CACHE:
        return _CACHE[name]
    profile_path = _BUILTIN_PROFILES_DIR / f"{name}.yaml"
    if not profile_path.is_file():
        available = ", ".join(list_builtin_profiles()) or "(none)"
        raise FileNotFoundError(
            f"Unknown profile '{name}'. Built-in profiles: {available}"
        )
    with profile_path.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if not isinstance(data, dict):
        raise ValueError(
            f"Profile file {profile_path} must be a YAML mapping at the "
            f"top level (got {type(data).__name__})"
        )
    profile = Profile.model_validate(data)
    _CACHE[name] = profile
    return profile


# --- Validation --------------------------------------------------------------


def validate_required_vars(
    profile: Profile,
    *,
    step_name: str,
    merged_vars: dict[str, Any],
) -> None:
    """Raise ValueError if any required var is missing from `merged_vars`.

    Called by the resolver during spec loading for each step. The error
    message names the offending profile + var so the operator can fix
    the spec without digging through pydantic noise.
    """
    missing = [v for v in profile.required_vars if v not in merged_vars]
    if missing:
        names = ", ".join(missing)
        raise ValueError(
            f"Profile '{profile.name}' requires var(s) {names} but they "
            f"are not provided for step '{step_name}'.\n  Add them to the "
            "top-level `vars:` block or to the step's `vars:` block."
        )


def warn_unknown_vars(
    profile: Profile,
    *,
    step_name: str,
    merged_vars: dict[str, Any],
) -> None:
    """Emit a UserWarning for vars not declared by the profile.

    Non-fatal so future profile evolutions don't break old specs; the
    warning surfaces the typo / stale field in the spec author's terminal.
    """
    known = profile.known_vars()
    unknown = [v for v in merged_vars if v not in known]
    if unknown:
        names = ", ".join(sorted(unknown))
        warnings.warn(
            f"Profile '{profile.name}' (step '{step_name}'): unknown "
            f"var(s) {names}. Declared vars: {sorted(known)}.",
            UserWarning,
            stacklevel=3,
        )


# --- Resolution -------------------------------------------------------------


# Fields the resolver fills in from profile.defaults when the step doesn't
# set them explicitly. Tuples are (yaml-field, default-when-absent).
_RESOLVABLE_FIELDS: tuple[tuple[str, Any], ...] = (
    ("expected_exit", None),
    ("expected_stdout_match", None),
    ("expected_stdout_match_regex", None),
    ("expected_stderr_match", None),
    ("expected_stderr_match_regex", None),
    ("timeout_seconds", None),
)


def resolve_step_dict(
    raw_step: dict[str, Any] | None,
    *,
    profile: Profile | None,
    top_level_vars: dict[str, Any],
    step_type: str,
    step_name: str,
) -> dict[str, Any]:
    """Apply the resolution algorithm to a single raw step dict.

    Returns a NEW dict suitable for feeding into the existing pydantic
    CommandSpec / SanityTestSpec models. The returned dict is the result
    of the profile substitution; provenance is tracked separately via
    :func:`build_provenance` for the `bugspec show` UI.

    `step_type` is one of `"red_test"`, `"green_test"`, `"sanity_test"`;
    drives which sub-block of `profile.defaults` is consulted.
    """
    step = dict(raw_step) if raw_step else {}
    # Extract local var overrides; not part of the resolved dict.
    local_vars = step.pop("vars", None) or {}

    merged_vars: dict[str, Any] = {}
    merged_vars.update(top_level_vars or {})
    merged_vars.update(local_vars)

    if profile is not None:
        validate_required_vars(
            profile, step_name=step_name, merged_vars=merged_vars
        )
        warn_unknown_vars(
            profile, step_name=step_name, merged_vars=merged_vars
        )

    # Command resolution.
    if "command" not in step or step["command"] is None:
        if profile is None:
            raise ValueError(
                f"No command and no profile for step '{step_name}'. "
                "Either add `command:` to the step or declare a top-level "
                "`profile:` field with default templates."
            )
        step["command"] = profile.render_command(merged_vars)

    # Field-by-field default resolution.
    if profile is not None:
        step_defaults = getattr(profile.defaults, step_type, {})
        for field_name, _ in _RESOLVABLE_FIELDS:
            if field_name in step and step[field_name] is not None:
                continue
            if field_name in step_defaults:
                step[field_name] = step_defaults[field_name]

    # `expected_exit` MUST resolve to a value for CommandSpec to validate.
    # If it's still missing post-profile-resolution, leave it absent and
    # let pydantic emit its native error (the test suite covers this
    # case via fixture).
    return step


# --- Provenance for `bugspec show` ------------------------------------------


def build_provenance(
    raw_step: dict[str, Any] | None,
    *,
    profile: Profile | None,
    step_type: str,
) -> dict[str, str]:
    """Return a {field_name: provenance_label} map for `bugspec show`.

    Labels:
      - "explicit" — the field was set on the step itself in the YAML
      - "from profile template" — command rendered from profile.templates
      - "profile default" — the field came from profile.defaults
      - "default" — pydantic's CommandSpec default kicked in
    """
    step = raw_step or {}
    explicit = {k for k, v in step.items() if v is not None and k != "vars"}
    provenance: dict[str, str] = {}

    # Command.
    if "command" in explicit:
        provenance["command"] = "explicit"
    elif profile is not None:
        provenance["command"] = "from profile template"
    else:
        provenance["command"] = "default"

    step_defaults = (
        getattr(profile.defaults, step_type, {}) if profile is not None else {}
    )
    for field_name, _ in _RESOLVABLE_FIELDS:
        if field_name in explicit:
            provenance[field_name] = "explicit"
        elif field_name in step_defaults:
            provenance[field_name] = "profile default"
        else:
            provenance[field_name] = "default"
    return provenance


__all__ = [
    "Profile",
    "ProfileDefaults",
    "ProfileTemplates",
    "build_provenance",
    "list_builtin_profiles",
    "load_profile",
    "resolve_step_dict",
    "validate_required_vars",
    "warn_unknown_vars",
]
