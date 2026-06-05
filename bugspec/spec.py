"""Pydantic v2 models for the bugspec YAML spec format.

Schema source of truth: design/bugspec_Design.md (v2 post-Council),
"Spec format / Schema" section. Every field in the design's example YAML is
modelled here, including OPTIONAL fields.

Key invariants enforced at model-construction time:
  - `green_commits` and `artifacts.green_patches` are PARALLEL lists (same length).
  - `expected_exit` accepts exactly the literal "zero", the literal "nonzero",
    or an integer (exact-match return code).
  - `provenance.qpb` is an open dict — QPB v1.6.x may add arbitrary fields
    under that subkey without breaking the schema.

Artifact paths in the YAML are written RELATIVE to the spec file's directory.
`BugSpec.from_yaml(path)` loads + resolves; `validate_artifacts_exist()` then
reports which (if any) referenced files are missing on disk.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Union

import yaml
from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

# --- Reusable types ----------------------------------------------------------

# `expected_exit` is a discriminated value: "zero", "nonzero", or an exact int.
# A custom validator (see CommandSpec / RedTestSpec / GreenTestSpec below)
# enforces the string options; pydantic's Union resolves int vs str natively.
ExpectedExit = Union[Literal["zero", "nonzero"], int]


def _validate_expected_exit(v: Any) -> Any:
    """Coerce + validate the `expected_exit` field.

    Accepts:
      - the string literals "zero" or "nonzero"
      - an integer (exact-match return code)
    Rejects any other string or type with a clear ValueError.
    """
    if isinstance(v, bool):
        # bool is a subclass of int in Python; reject explicitly so True/False
        # in YAML doesn't silently become exit code 1/0.
        raise ValueError(
            "expected_exit must be 'zero', 'nonzero', or an integer "
            f"(got bool: {v!r})"
        )
    if isinstance(v, int):
        return v
    if isinstance(v, str):
        if v in ("zero", "nonzero"):
            return v
        raise ValueError(
            "expected_exit string must be 'zero' or 'nonzero' "
            f"(got {v!r})"
        )
    raise ValueError(
        "expected_exit must be 'zero', 'nonzero', or an integer "
        f"(got {type(v).__name__}: {v!r})"
    )


# --- Sub-models --------------------------------------------------------------


class UpstreamSpec(BaseModel):
    """Upstream repo identity (the PR target)."""

    model_config = ConfigDict(extra="forbid")

    owner: str
    repo: str
    base_branch: str = "main"
    # Short SHA the patches were generated against. Optional: when present the
    # tool verifies upstream HEAD matches and fails-closed-in-batch / prompts in
    # TTY if it differs; when absent the SHA check is skipped (per design v2).
    expected_head_sha: str | None = None


class ForkSpec(BaseModel):
    """Fork identity + local clone location."""

    model_config = ConfigDict(extra="forbid")

    owner: str
    repo: str
    # Where the fork is cloned locally. Optional: when absent the tool defaults
    # to <log-dir>/clones/<upstream.owner>-<upstream.repo>/ at runtime.
    clone_dir: str | None = None


class ArtifactsSpec(BaseModel):
    """Filesystem paths to the patches + PR-body + writeup.

    Paths are stored RELATIVE in the YAML. `BugSpec.from_yaml` resolves them
    against the spec file's directory and re-binds the resolved absolute paths.
    """

    model_config = ConfigDict(extra="forbid")

    red_patch: Path
    # LIST — parallel to BugSpec.green_commits. Single-fix bugs have one
    # element; refactor-then-fix bugs have 2+. Length-equality is enforced
    # in BugSpec.model_validator.
    green_patches: list[Path]
    pr_body: Path
    writeup: Path | None = None


class CommitSpec(BaseModel):
    """Commit message metadata (one per red / green commit)."""

    model_config = ConfigDict(extra="forbid")

    message: str


class CommandSpec(BaseModel):
    """Base shape for `red_test`, `green_test`, and `sanity_tests[i]`.

    All four match-fields (literal substring + regex × stdout + stderr) are
    optional; any combination may be set, and ALL must match for the test
    verification to pass.

    (Named `CommandSpec` rather than `TestCommandSpec` so pytest doesn't
    mis-collect it as a test class via the `Test*` prefix heuristic.)

    v0.3.0 adds `vars` for profile-substitution overrides. `vars` is
    consumed by the profile resolver in `BugSpec.from_yaml` BEFORE this
    model is constructed; by the time pydantic sees the dict, `vars`
    has been popped and `command`/`expected_exit`/etc. are filled in.
    """

    model_config = ConfigDict(extra="forbid")

    command: str
    expected_exit: ExpectedExit
    expected_stdout_match: str | None = None
    expected_stdout_match_regex: str | None = None
    expected_stderr_match: str | None = None
    expected_stderr_match_regex: str | None = None
    # Default 1800s (30 min) per design — applies to test commands; git-op
    # timeouts are handled at the subprocess_runner layer.
    timeout_seconds: int = 1800
    # v0.3.1: per-step pre-test override. If set, overrides the top-level
    # `BugSpec.pre_test_command` / `pre_test_suggested_fix` for this step
    # specifically (almost never used in practice — operators set these at
    # the top level since one pre-test usually applies to both red + green).
    pre_test_command: str | None = None
    pre_test_suggested_fix: str | None = None

    @field_validator("expected_exit", mode="before")
    @classmethod
    def _normalize_expected_exit(cls, v: Any) -> Any:
        return _validate_expected_exit(v)


class SanityTestSpec(CommandSpec):
    """A `sanity_tests` entry — same shape as CommandSpec plus `name`."""

    name: str


class PRSpec(BaseModel):
    """PR opening parameters passed to `gh pr create`."""

    model_config = ConfigDict(extra="forbid")

    title: str
    draft: bool = False
    labels: list[str] = Field(default_factory=list)


class ProvenanceQPBSpec(BaseModel):
    """Reserved subkey for QPB v1.6.x structured fields.

    Open by design: accepts arbitrary keys so QPB can add metadata without
    needing a schema bump on this tool's side.
    """

    model_config = ConfigDict(extra="allow")


class ProvenanceSpec(BaseModel):
    """Optional provenance block — surfaced in the evidence display."""

    model_config = ConfigDict(extra="forbid")

    discovered_by: str | None = None
    run_directory: str | None = None
    related_prs: list[str] = Field(default_factory=list)
    qpb: ProvenanceQPBSpec | None = None


# --- Top-level model ---------------------------------------------------------


class BugSpec(BaseModel):
    """Top-level model — one BugSpec per YAML file."""

    model_config = ConfigDict(extra="forbid")

    bug_id: str
    title: str
    upstream: UpstreamSpec
    fork: ForkSpec
    artifacts: ArtifactsSpec
    branch: str
    red_commit: CommitSpec
    # LIST — parallel to artifacts.green_patches; see model_validator below.
    green_commits: list[CommitSpec]
    red_test: CommandSpec
    green_test: CommandSpec
    pr: PRSpec
    sanity_tests: list[SanityTestSpec] = Field(default_factory=list)
    provenance: ProvenanceSpec | None = None

    # v0.3.0 profile-system additions. Both optional and backwards-compatible
    # with v0.2.0 specs: a spec without `profile` keeps explicit-field
    # behaviour.
    profile: str | None = None
    vars: dict[str, Any] | None = None

    # v0.3.1: pre-test hook. Runs after `apply_red_patch` (step 8 → commit_red
    # at 9) and BEFORE `red_test` (step 11). If `pre_test_command` is unset,
    # the new step 10 (`pre_test_check`) prints SKIPPED. If set and the
    # command exits non-zero, pass 1 halts with `pre_test_suggested_fix`
    # printed to the operator. Profile-var substitution applies the same way
    # as for `red_test.command` (e.g. `{module}` is replaced from `vars`).
    # Backwards-compatible: v0.3.0 specs without these fields keep working.
    pre_test_command: str | None = None
    pre_test_suggested_fix: str | None = None

    # The spec file's parent directory, captured at load time so artifact
    # paths can be resolved relative to it. Not part of the YAML; set by
    # `from_yaml` after construction.
    _spec_dir: Path | None = None
    # Per-step provenance map produced during from_yaml, used by
    # `bugspec show` to annotate where each resolved field came from.
    _provenance: dict[str, dict[str, str]] | None = None

    @model_validator(mode="after")
    def _check_green_parallel_lists(self) -> "BugSpec":
        """Enforce: len(green_commits) == len(artifacts.green_patches)."""
        gc = len(self.green_commits)
        gp = len(self.artifacts.green_patches)
        if gc != gp:
            raise ValueError(
                "green_commits and artifacts.green_patches must be parallel "
                f"lists of the same length (got green_commits={gc}, "
                f"artifacts.green_patches={gp})"
            )
        if gc == 0:
            raise ValueError(
                "green_commits must have at least one entry "
                "(every bug needs at least one fix commit)"
            )
        return self

    # --- Loading + resolution -------------------------------------------------

    @classmethod
    def from_yaml(cls, path: str | Path) -> "BugSpec":
        """Load a spec from a YAML file and resolve artifact paths.

        Artifact paths in YAML are written relative to the spec file's
        directory; after construction we rewrite each artifact field to an
        absolute path anchored at that directory.

        If the spec declares `profile:`, the profile resolver fills in
        each test step's command + expected_exit + regex + timeout
        defaults BEFORE pydantic validates — so the rest of the codebase
        consumes a fully-resolved spec, indistinguishable from one with
        explicit fields written out per-step.
        """
        spec_path = Path(path).expanduser().resolve()
        if not spec_path.is_file():
            raise FileNotFoundError(f"Spec file not found: {spec_path}")

        with spec_path.open("r", encoding="utf-8") as fh:
            data = yaml.safe_load(fh)

        if not isinstance(data, dict):
            raise ValueError(
                f"Spec file {spec_path} must contain a YAML mapping at the "
                f"top level (got {type(data).__name__})"
            )

        provenance = cls._apply_profile_resolution(data)
        spec = cls.model_validate(data)
        spec_dir = spec_path.parent
        # NB: model_config has extra="forbid" + no private attribute support
        # via plain assignment, so we use object.__setattr__ for the private
        # `_spec_dir` field.
        object.__setattr__(spec, "_spec_dir", spec_dir)
        object.__setattr__(spec, "_provenance", provenance)
        spec._resolve_artifact_paths(spec_dir)
        return spec

    @staticmethod
    def _apply_profile_resolution(
        data: dict[str, Any],
    ) -> dict[str, dict[str, str]]:
        """Mutate `data` in place to apply profile defaults to each step.

        Resolution algorithm (per instruction 198): for each test step
        (red_test, green_test, sanity_tests[i]), build the merged vars
        dict, render the command from the profile template if no explicit
        command is set, and fill in defaults for expected_exit / regex /
        timeout.

        Returns a per-step provenance map for `bugspec show`. Steps
        without a profile-level resolution still get a stub provenance
        entry so the renderer doesn't crash on KeyError.
        """
        # Lazy import to avoid an import-cycle: profiles uses pydantic
        # which we're configuring here.
        from . import profiles as profiles_mod

        profile_name = data.get("profile")
        top_vars: dict[str, Any] = data.get("vars") or {}

        profile = (
            profiles_mod.load_profile(profile_name) if profile_name else None
        )

        provenance: dict[str, dict[str, str]] = {}

        # v0.3.1: top-level pre_test_command/pre_test_suggested_fix.
        # If the spec doesn't set them but the profile has a pre_test default,
        # inherit from profile. (No built-in profile actually sets one — but
        # the resolution path is here so a future profile / user-supplied
        # profile can.) Explicit > profile default.
        if profile is not None:
            profile_pre = getattr(profile.defaults, "pre_test", None) or {}
            if (
                data.get("pre_test_command") is None
                and profile_pre.get("command") is not None
            ):
                data["pre_test_command"] = profile_pre["command"]
            if (
                data.get("pre_test_suggested_fix") is None
                and profile_pre.get("suggested_fix") is not None
            ):
                data["pre_test_suggested_fix"] = profile_pre["suggested_fix"]

        # red_test / green_test ------------------------------------------
        for step_name, step_type in (
            ("red_test", "red_test"),
            ("green_test", "green_test"),
        ):
            raw = data.get(step_name)
            provenance[step_name] = profiles_mod.build_provenance(
                raw, profile=profile, step_type=step_type
            )
            data[step_name] = profiles_mod.resolve_step_dict(
                raw,
                profile=profile,
                top_level_vars=top_vars,
                step_type=step_type,
                step_name=step_name,
            )

        # sanity_tests[i] -------------------------------------------------
        sanity = data.get("sanity_tests") or []
        resolved_sanity = []
        sanity_prov: list[dict[str, str]] = []
        for i, raw in enumerate(sanity):
            label = f"sanity_tests[{i}]"
            sanity_prov.append(
                profiles_mod.build_provenance(
                    raw, profile=profile, step_type="sanity_test"
                )
            )
            resolved = profiles_mod.resolve_step_dict(
                raw,
                profile=profile,
                top_level_vars=top_vars,
                step_type="sanity_test",
                step_name=label,
            )
            resolved_sanity.append(resolved)
        data["sanity_tests"] = resolved_sanity
        provenance["sanity_tests"] = sanity_prov  # type: ignore[assignment]
        return provenance

    def _resolve_artifact_paths(self, spec_dir: Path) -> None:
        """Rewrite artifact paths to absolute, anchored at `spec_dir`."""
        a = self.artifacts
        a.red_patch = (spec_dir / a.red_patch).resolve()
        a.green_patches = [(spec_dir / p).resolve() for p in a.green_patches]
        a.pr_body = (spec_dir / a.pr_body).resolve()
        if a.writeup is not None:
            a.writeup = (spec_dir / a.writeup).resolve()

    @property
    def spec_dir(self) -> Path | None:
        """Directory the spec was loaded from (None if built in-memory)."""
        return self._spec_dir

    @property
    def provenance_map(self) -> dict[str, Any] | None:
        """Per-step provenance map produced by profile resolution.

        Shape: `{"red_test": {"command": "explicit"|"from profile template"
        |"profile default"|"default", ...}, "green_test": {...},
        "sanity_tests": [{...}, ...]}`. Consumed by `bugspec show` to
        annotate each resolved field with where it came from. None for
        specs built in-memory (not via `from_yaml`).
        """
        return self._provenance

    # --- v0.3.1 pre-test helpers ---------------------------------------------

    def effective_pre_test_command(self) -> str | None:
        """Return the resolved pre_test_command for this spec.

        Resolution: explicit `red_test.pre_test_command` > top-level
        `pre_test_command`. (Per-step takes priority since an operator who
        bothers setting it at the step level is opting out of inheritance.)
        Profile-var substitution applies via the same SafeFormatDict used
        for the test command itself: `{module}` in the spec becomes the
        value from `vars`, and missing vars render as empty strings.
        """
        raw = self.red_test.pre_test_command or self.pre_test_command
        if raw is None:
            return None
        return self._substitute_vars(raw)

    def effective_pre_test_suggested_fix(self) -> str | None:
        """Return the resolved pre_test_suggested_fix for this spec."""
        raw = (
            self.red_test.pre_test_suggested_fix
            or self.pre_test_suggested_fix
        )
        if raw is None:
            return None
        return self._substitute_vars(raw)

    def _substitute_vars(self, template: str) -> str:
        """Render a `{var}` template using this spec's `vars` dict.

        Uses the same SafeFormatDict as the profile renderer so missing
        keys collapse to empty strings rather than raising.
        """
        # Import lazily to dodge an import-cycle (profiles imports spec via
        # types, and we don't want a hard dep at module-top).
        from . import profiles as profiles_mod

        merged: dict[str, Any] = {}
        if self.vars:
            merged.update(self.vars)
        safe = profiles_mod._SafeFormatDict(merged)
        try:
            return template.format_map(safe)
        except (KeyError, IndexError, ValueError):
            # Defensive fallback: if the template references something the
            # safe-dict can't satisfy, return it verbatim rather than
            # blowing up at workflow time.
            return template

    # --- Filesystem checks ----------------------------------------------------

    def validate_artifacts_exist(self) -> list[Path]:
        """Return the list of artifact files that do NOT exist on disk.

        Empty list means all artifacts are present. Caller decides whether a
        missing writeup (the only optional artifact) is fatal.
        """
        missing: list[Path] = []
        a = self.artifacts
        if not a.red_patch.is_file():
            missing.append(a.red_patch)
        for p in a.green_patches:
            if not p.is_file():
                missing.append(p)
        if not a.pr_body.is_file():
            missing.append(a.pr_body)
        if a.writeup is not None and not a.writeup.is_file():
            missing.append(a.writeup)
        return missing
