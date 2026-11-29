#!/usr/bin/env bash
#
# The docs linter's shim: it only execs the Python entry,
# scripts/test/docs_lint.py, with its arguments, so all.sh, affected.sh,
# harness.sh, section-durations.sh and the fragment workflow keep calling it
# here until #3951 deletes it. The linter, its rules, its registry and its
# switches are orch.docs_lint's, which documents them.

exec python3 "$(dirname "${BASH_SOURCE[0]}")/docs_lint.py" "$@"
