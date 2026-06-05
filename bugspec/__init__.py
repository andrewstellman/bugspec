"""bugspec — automate the file-an-upstream-PR workflow from a YAML spec.

v0.3.1 — pre-test commands + `bugspec check` subcommand. Pass 1 grows
from 14 → 15 steps with `pre_test_check` inserted between `commit_red`
and `red_test`: if `spec.pre_test_command` is configured (e.g. a
`spotless:check` invocation), it runs against the patched tree and
halts pass 1 with a copy-pasteable `pre_test_suggested_fix` message on
failure. Pass 2's three steps shift to 16–18 (total = 18). The new
`bugspec check <spec>` subcommand queries `gh pr checks` for the open
PR, optionally watches it via Rich `Live`, and on failure runs the
20-detector failure registry across the captured logs and emits a
self-contained markdown fix-prompt package the operator can hand to
any AI coding assistant.
"""

__version__ = "0.3.1"
