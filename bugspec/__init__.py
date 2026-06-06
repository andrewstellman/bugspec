"""bugspec — automate the file-an-upstream-PR workflow from a YAML spec.

v0.3.2 — gh pr checks field-name fix + evidence-tree polish. v0.3.1's
`bugspec check` was fully broken against the real gh CLI: the
production code, test mocks, and instruction all agreed on the wrong
`--json` field names (`conclusion` / `detailsUrl`) while real `gh pr
checks` rejects them with "Unknown JSON field" and serves
`bucket` / `link` instead. v0.3.2 switches to the documented schema,
adds the `description` + `event` fields for richer fix-prompt context,
and drops the duplicate "OK OK" / "FAIL FAILED" string in the
pre_test_check tree row plus makes `_file_is_empty` honor its
whitespace-only docstring. Substrate (`subprocess_runner.py`)
byte-frozen for 5th consecutive release.
"""

__version__ = "0.3.2"
