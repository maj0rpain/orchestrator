#!/usr/bin/env python3
"""scripts/dev/test_value.py: identify low-value tests in scripts/orch_py/tests/.

Combines static AST/pattern analysis with dynamic per-test execution tracing
(via Python 3.12+ sys.monitoring, falling back to sys.settrace on 3.9-3.11) to
flag tests that do not provide clear, useful behavioral signal:

  Dynamic signals (measured per test item):
    - zero_prod_coverage / fake_only_coverage / test_helper_only_coverage:
      a measured run executes 0 production lines (in orch/ and the
      standalone scripts of PROD_SCRIPTS); they need a measured run, so an
      unmeasured function never gets them
    - zero_unique_coverage: 0 unique production lines and 0 unique branch arcs
    - file_redundant_coverage: 0 lines/arcs unique within its own test file
    - exact_cov_duplicate / subsumed_in_file / cross_file_subsumed:
      identical or subset production execution path
    - redundant_sessions: @SESSIONS test whose [autopilot] run executes the
      exact same production lines & arcs as [plain]
    - slow_without_unique_cov: >= 200ms with 0 unique lines/arcs

  Static signals (AST & source inspection):
    - scaffolding_file: test_<name>.py beside a tests/<name>.py helper module,
      so it tests a test helper rather than shipped code
    - constant_mirror: asserts literal fields of module constants/tables
    - immutability_check: tests MappingProxyType/frozen dataclass TypeError
    - static_file_mirror / golden_mirror: mirrors repo text or golden files
    - bash_fossil: bash/jq/awk/cat/octal/NUL/collation/deleted-cmd fossils
    - zero_padded_dup: repeated leading-zero ("007"/"012") boilerplate
    - crlf_dup: repeated CRLF/LF-twin boilerplate
    - check_order_micro: read-only error-priority ("X before Y") micro-tests
    - unknown_op_dup: per-noun unknown-op check duplicating test_entry_point
    - toctou_or_unreadable_dup: synthetic TOCTOU / chmod / unreadable boilerplate
    - docs_lint_registry_dup: repeated docs_lint registry-formatting tail mirror
    - duplicate_cli_route: tests cli.main() routing outside test_entry_point
    - sigpipe_duplicate: repeated closed-pipe SIGPIPE subprocess checks
    - foreign_imports_dup: repeated per-module stdlib-only import scans
    - py38_guard_dup: repeated Python < 3.9 version-check tests
    - import_graph_check: subprocess sys.modules import-order assertions
    - file_open_count: Opens(...) micro-tests asserting local open() counts
    - executable_bit_check: os.access(..., X_OK) or mode-assertion checks
    - private_access: calls private _helper methods on production objects
    - usage_boilerplate: tests only CLI usage/arg-count/flag refusals
    - no_assertion / weak_assertion: missing or trivial assertions
    - over_parametrized: >= 12 parametrized cases on one test function

  Protection: a test function that is the only one to run some production
  line or branch arc is never listed as a candidate, whatever its other
  signals - deleting it leaves that code with no test. Several static
  signals key on words in a test's name ("bash", "usage", "unreadable"), so
  they say what a test is called, not what it is worth; the name alone must
  not delete the one test of a rule. Protected functions are counted in the
  report and marked "protected" in the JSON. Protection needs the dynamic
  pass: a --no-dynamic report has none, so do not delete from it.

  Unmeasured: under a dynamic pass, a test function with no measured item
  is not measured - pytest skipped it by a marker or a fixture, it errored
  in setup, it skipped inside its body (a call-phase skip is not recorded;
  an xfail is, as its body ran), or it was lost with an xdist worker that
  crashed before writing its shard. Every skip raised in a
  unittest.TestCase method's body - self.skipTest(), raise
  unittest.SkipTest or pytest.skip() - is recorded and measured all the
  same: unittest's run loop catches the skip, and pytest's unittest plugin
  keeps it and reports it as a skip, so the call wrapper's outcome holds no
  exception. The function gets a traced record and is not marked
  "not_measured", although the lines it ran before it stopped measure
  nothing, as it ran none of its assertions: the skip rule's known gap.
  A missing measurement is not an empty run: such a function gets none of
  the three zero-coverage signals and is never a candidate, as Protection
  cannot see it. Its static smells are still listed and scored. It is marked
  "not_measured" in the JSON and the report counts it. A --no-dynamic
  report marks none.

  Coverage sameness: every dynamic signal but the three zero-coverage ones
  says only that another test runs the same production lines and arcs. That
  is not that the other test checks the same thing: two tests on one path
  with different inputs or different assertions catch different faults, and
  a mutation run on this suite found tests scored as exact coverage
  duplicates that were the only ones to fail on a logic change. So these
  signals raise a score but never make a candidate on their own: a function
  whose every signal is one of them is counted in the report, marked
  "coverage_only" in the JSON, and not listed. Each JSON record's
  "candidate" is the verdict: at or over --min-score, not protected, not
  coverage-only, and measured.

  Parametrized rows: a row that runs no line or arc of its own within its
  function is recorded in "same_path_param_ids" and shown by --show-params.
  It is information, not a signal, and adds nothing to the score - a table
  of inputs down one path is how a parser or a guard is tested, and such
  rows were the ones a mutation run needed back.

Usage:
    scripts/dev/test_value.py [--no-dynamic] [--json PATH] [--top N]
                              [--min-score N] [--workers W] [--show-params]
                              [TEST_FILE ...]

  A failed dynamic pass - pytest exiting other than 0 or 1, or collecting no
  items - prints the tail of pytest's stderr and stdout and exits 1, with no
  report and no --json file.

A repo-development tool: it does not ship to users. Needs Python 3.9+.
"""
import sys

if tuple(sys.version_info[:2]) < (3, 9):
    sys.stderr.write("test_value.py: needs python3 3.9 or newer\n")
    sys.exit(1)

import argparse  # noqa: E402
import ast  # noqa: E402
import collections  # noqa: E402
import glob  # noqa: E402
import heapq  # noqa: E402
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ORCH_PY = os.path.join(REPO_ROOT, "scripts", "orch_py")
TESTS_DIR = os.path.join(ORCH_PY, "tests")
ORCH_DIR = os.path.join(ORCH_PY, "orch")

PROD_SCRIPTS = {
    os.path.normpath(os.path.join(ORCH_PY, "hook.py")),
    os.path.normpath(os.path.join(ORCH_PY, "orch_entry.py")),
    os.path.normpath(os.path.join(ORCH_PY, "autopilot_container.py")),
    os.path.normpath(os.path.join(REPO_ROOT, "scripts", "autopilot-up.py")),
    os.path.normpath(os.path.join(REPO_ROOT, "scripts", "version-bump.py")),
    os.path.normpath(os.path.join(REPO_ROOT, "scripts", "test", "docs_lint.py")),
    os.path.normpath(os.path.join(REPO_ROOT, "scripts", "dev", "test_value.py")),
}

FAKE_PROD_FILES = {
    os.path.normpath(os.path.join(ORCH_DIR, "gh_fake.py")),
    os.path.normpath(os.path.join(ORCH_DIR, "docker_fake.py")),
}

# The dynamic signals that say only "another test runs the same production
# lines and arcs" - see the module docstring's Coverage sameness paragraph.
COVERAGE_SAMENESS = frozenset({
    "zero_unique_coverage",
    "file_redundant_coverage",
    "exact_cov_duplicate",
    "subsumed_in_file",
    "cross_file_subsumed",
    "redundant_sessions",
    "slow_without_unique_cov",
})

BASH_FOSSIL_RE = re.compile(
    r"\b("
    r"as bash(?:'s|\s+s)?|bash(?:'s|\s+s)?\s+(?:printf|read|test|arithmetic|order|coercion|reader|scan|cache)|"
    r"bash\s+(?:parser|helper|lookup|written|left|saved|format|script|noun)|"
    r"before it was deleted|was deleted|were deleted|deleted bash|"
    r"converted (?:earlier|before|after|with|noun)|keeps its flush failure|"
    r"only for python nouns|were removed: they stay unknown|as the bash|as the deleted bash|"
    r"pinned.*bash|bash's answers|no awk|no jq|without jq|no setsid|"
    r"jq(?:'s|\s+s)\s+(?:compact|text|digits)|as jq does|as awk prints|"
    r"cat(?:'s|\s+s)\s+error|test e\b|ansi c quotes|"
    r"locale(?:'s|\s+s)\s+collation|collation order|in byte order|"
    r"as octal|no octal|version-bump\.sh|"
    r"nul bytes?|nul in a|nul bearing|noreply"
    r")\b",
    re.I,
)
ZERO_PADDED_RE = re.compile(r"\b(zero padded|leading zeros?)\b", re.I)
CRLF_RE = re.compile(r"\b(crlf|lf twin|crs are removed)\b", re.I)
CHECK_ORDER_RE = re.compile(
    r"\b("
    r"before (?:its|the) (?:usage|busy|detached|main checkout|body|phase|issue|file|"
    r"knobs|tree|standing|lenses|state read|merged check|unmarked|ticket worktree|github pause)|"
    r"before any other check|before a later|wins over|ahead of a|in listing order|"
    r"in bash(?:'s|\s+s) order"
    r")\b",
    re.I,
)
MUTATION_GUARD_RE = re.compile(
    r"\b(before any (?:write|gh|git|create|sweep|session|docker)|before mutating|before touching|before deleting)\b",
    re.I,
)
UNKNOWN_OP_RE = re.compile(
    r"\b(unknown (?:or missing )?(?:op|verb|subcommand)|op the noun lacks|listing every verb|naming every op|naming the (?:ops|three|six))\b",
    re.I,
)
USAGE_BOILERPLATE_RE = re.compile(
    r"\b("
    r"usage error|usage line|usage refusal|with its usage|with the usage|"
    r"wrong (?:argument|number of arguments|shape)|extra argument|missing argument|"
    r"bogus|takes no arguments|refuses.*(?:flag|option|arguments|bad call|bad input|bad command line)|"
    r"unknown (?:flag|option)|misplaced.*flag|positional in place|empty value|"
    r"argument count|misuse|not a plain number|no plain number|more than one|with an argument"
    r")\b",
    re.I,
)
RATE_LIMIT_USAGE_RE = re.compile(r"\b(usage limit|usage pause|rate limit|graphql usage)\b", re.I)
SIGPIPE_RE = re.compile(r"\b(closed pipe|sigpipe|broken pipe)\b", re.I)
PY38_RE = re.compile(r"\b(below python 3 9|python below 3 9|py38|3 8 10)\b", re.I)
STATIC_FILE_RE = re.compile(
    r"\b(DOCKERFILE|HOOKS_JSON|ROOT_HOOKS_JSON|SETTINGS)\b.*\.read_(text|bytes)\("
)
GOLDEN_RE = re.compile(r"\b(golden|byte for byte)\b", re.I)
DOCS_LINT_REGISTRY_RE = re.compile(
    r"\b(prints each ok and fail under|runs each rule under its section header|"
    r"under their header in order|prints each .* check under)\b",
    re.I,
)
IMPORT_GRAPH_RE = re.compile(r"\bsys\.modules\b")
EXEC_BIT_ASSERT_RE = re.compile(
    r"assert[^\n]*(?:os\.access\([^)]*X_OK|S_IMODE|st_mode|0o(?:644|755))|\b(?:is_executable|mode_644)\b"
)
TOCTOU_UNREADABLE_CALLS = {"gone_after_check", "read_once", "unwritable_temp_file", "unreadable"}
PY_SUBPROCESS_CALLS = {
    "orch_sh",
    "bash_run",
    "into_a_closed_pipe",
    "run_hook",
    "run_script",
    "run_all",
    "run_entry",
    "fresh_loaded",
}
EXTERNAL_SUBPROCESS_CALLS = {
    "subprocess.run",
    "subprocess.Popen",
    "subprocess.check_output",
    "subprocess.check_call",
    "subprocess.call",
    "run_git",
    "run_git_failing",
}


def _norm_name(name):
    return name.replace("_", " ")


def _dotted_name(node):
    parts = []
    cur = node
    while isinstance(cur, ast.Attribute):
        parts.append(cur.attr)
        cur = cur.value
    if isinstance(cur, ast.Name):
        parts.append(cur.id)
        return ".".join(reversed(parts))
    return ""


def _const_len(node):
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return len(node.elts)
    return None


def _parametrize_count(func_node):
    total = 1
    for dec in func_node.decorator_list:
        if isinstance(dec, ast.Call):
            name = _dotted_name(dec.func)
            if name.endswith("parametrize") and len(dec.args) >= 2:
                n = _const_len(dec.args[1])
                if n is not None:
                    total *= max(n, 1)
    return total


def _is_weak_assert(test_expr):
    if isinstance(test_expr, ast.Constant) and bool(test_expr.value):
        return True
    if isinstance(test_expr, ast.Compare) and len(test_expr.ops) == 1:
        if isinstance(test_expr.ops[0], ast.IsNot):
            comp = test_expr.comparators[0]
            if isinstance(comp, ast.Constant) and comp.value is None:
                return True
    if isinstance(test_expr, ast.Call) and _dotted_name(test_expr.func) in (
        "isinstance",
        "hasattr",
        "callable",
    ):
        return True
    return False


def _is_constant_attr_compare(node):
    if not isinstance(node, ast.Compare):
        return False
    names = []
    for sub in ast.walk(node.left):
        if isinstance(sub, ast.Attribute) and sub.attr.isupper() and len(sub.attr) >= 3:
            names.append(sub.attr)
        elif isinstance(sub, ast.Name) and sub.id.isupper() and len(sub.id) >= 3:
            names.append(sub.id)
    if not names:
        return False
    for sub in ast.walk(node):
        if isinstance(sub, ast.Call):
            d = _dotted_name(sub.func)
            if d not in ("tuple", "list", "set", "frozenset", "len", "sorted", "dict"):
                if not d.endswith(".keys") and not d.endswith(".values") and not d.endswith(".items"):
                    return False
    return True


def _discover_conftest_asserting_helpers():
    helpers = {"refuse", "died_of", "outcome", "answered"}
    conftest_path = os.path.join(TESTS_DIR, "conftest.py")
    if not os.path.isfile(conftest_path):
        return helpers
    with open(conftest_path, "r", encoding="utf-8") as fh:
        tree = ast.parse(fh.read(), filename=conftest_path)
    helpers |= _module_asserting_helpers(tree, base_helpers=helpers)
    return helpers


def _imported_asserting_aliases(tree, conftest_helpers):
    aliases = set(conftest_helpers)
    for node in tree.body:
        if isinstance(node, ast.ImportFrom) and node.module in ("conftest", "tests.conftest"):
            for alias in node.names:
                local = alias.asname or alias.name
                if alias.name in conftest_helpers or alias.name.startswith("assert_"):
                    aliases.add(local)
    return aliases


def _module_asserting_helpers(tree, base_helpers=None):
    direct = set(base_helpers or ())
    call_graph = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("test_"):
            has_a = node.name.startswith("assert_")
            called = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assert):
                    has_a = True
                elif isinstance(sub, ast.Call):
                    d = _dotted_name(sub.func)
                    if d.endswith("pytest.raises") or d == "raises" or d.endswith("pytest.fail"):
                        has_a = True
                    if "." not in d and d:
                        called.add(d)
            if has_a:
                direct.add(node.name)
            call_graph[node.name] = called
    changed = True
    while changed:
        changed = False
        for fn, called in call_graph.items():
            if fn not in direct and (called & direct):
                direct.add(fn)
                changed = True
    return direct


def _module_scoped_fixtures(tree):
    out = set()
    for node in tree.body:
        if isinstance(node, ast.FunctionDef):
            for dec in node.decorator_list:
                if isinstance(dec, ast.Call) and _dotted_name(dec.func).endswith("fixture"):
                    for kw in dec.keywords:
                        if kw.arg == "scope" and isinstance(kw.value, ast.Constant):
                            if kw.value.value in ("module", "session", "package"):
                                out.add(node.name)
    return out


def _leading_comment(lines, start_line):
    buf = []
    idx = start_line - 2
    while idx >= 0:
        stripped = lines[idx].strip()
        if stripped.startswith("#"):
            buf.append(stripped)
            idx -= 1
        else:
            break
    return "\n".join(reversed(buf))


def _is_scaffolding_test_file(base):
    if base.startswith("test_") and base.endswith(".py"):
        helper_name = base[len("test_"):]
        if os.path.isfile(os.path.join(TESTS_DIR, helper_name)):
            return True
    return False


def analyze_file_static(path, conftest_helpers=None):
    """Return a list of static test-function records for <path>."""
    rel = os.path.relpath(path, ORCH_PY).replace(os.sep, "/")
    base = os.path.basename(path)
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    lines = src.splitlines()
    tree = ast.parse(src, filename=path)

    imported_helpers = _imported_asserting_aliases(tree, conftest_helpers or set())
    asserting_helpers = _module_asserting_helpers(tree, base_helpers=imported_helpers)
    mod_fixtures = _module_scoped_fixtures(tree)
    is_scaffolding = _is_scaffolding_test_file(base)

    records = []
    for node in tree.body:
        if not isinstance(node, ast.FunctionDef) or not node.name.startswith("test_"):
            continue
        start = node.lineno
        if node.decorator_list:
            start = min(start, min(d.lineno for d in node.decorator_list))
        end = getattr(node, "end_lineno", node.lineno)
        body_src = "\n".join(lines[start - 1 : end])
        doc = ast.get_docstring(node) or ""
        lead_comment = _leading_comment(lines, start)
        norm_name = _norm_name(node.name)
        meta_text = "\n".join((norm_name, doc, lead_comment))
        arg_names = {a.arg for a in node.args.args}
        dec_texts = [lines[d.lineno - 1].strip() for d in node.decorator_list]
        has_sessions_dec = any("@SESSIONS" in d for d in dec_texts)

        calls = set()
        simple_calls = set()
        private_calls = set()
        asserts = []
        raises_types = []
        has_raises = False
        has_py_subprocess = False
        has_any_subprocess = False
        cli_main_call = False
        foreign_imports_call = False
        uses_opens = False
        uses_toctou_or_unreadable = False

        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                d = _dotted_name(sub.func)
                if d:
                    calls.add(d)
                    if "." not in d:
                        simple_calls.add(d)
                if d in PY_SUBPROCESS_CALLS:
                    has_py_subprocess = True
                    has_any_subprocess = True
                if d in EXTERNAL_SUBPROCESS_CALLS or d.startswith("subprocess."):
                    has_any_subprocess = True
                if d == "cli.main" and base != "test_entry_point.py":
                    cli_main_call = True
                if d == "foreign_imports" and base not in ("test_conftest.py", "test_entry_point.py"):
                    foreign_imports_call = True
                if d == "Opens":
                    uses_opens = True
                if d in TOCTOU_UNREADABLE_CALLS or d.endswith(".chmod"):
                    uses_toctou_or_unreadable = True
                if isinstance(sub.func, ast.Attribute):
                    attr = sub.func.attr
                    if attr.startswith("_") and not attr.startswith("__"):
                        private_calls.add(attr)
                if d.endswith("pytest.raises") or d == "raises" or d.endswith("pytest.fail"):
                    has_raises = True
                    if sub.args and not d.endswith("pytest.fail"):
                        raises_types.append(_dotted_name(sub.args[0]))
            elif isinstance(sub, ast.Assert):
                asserts.append(sub.test)

        has_helper_assert = bool(simple_calls & asserting_helpers)
        smells = []
        if is_scaffolding:
            smells.append("scaffolding_file")

        const_asserts = sum(1 for a in asserts if _is_constant_attr_compare(a))
        if asserts and const_asserts == len(asserts) and not has_raises and not has_helper_assert:
            smells.append("constant_mirror")
        if any(rt in ("TypeError", "AttributeError", "FrozenInstanceError") for rt in raises_types):
            if "immutab" in node.name or "MappingProxy" in body_src or "HOST_SPECS" in body_src:
                smells.append("immutability_check")
            elif re.search(r"#\s*type:\s*ignore", body_src):
                smells.append("immutability_check")

        if STATIC_FILE_RE.search(body_src):
            smells.append("static_file_mirror")
        if GOLDEN_RE.search(norm_name) or re.search(r"\bGOLDEN\b", body_src):
            smells.append("golden_mirror")
        if IMPORT_GRAPH_RE.search(body_src) or "import_graph" in base:
            smells.append("import_graph_check")
        if uses_opens:
            smells.append("file_open_count")
        if EXEC_BIT_ASSERT_RE.search(body_src) or "is_executable" in node.name or "mode_644" in node.name:
            smells.append("executable_bit_check")

        if BASH_FOSSIL_RE.search(meta_text):
            smells.append("bash_fossil")
        if ZERO_PADDED_RE.search(norm_name):
            smells.append("zero_padded_dup")
        if CRLF_RE.search(norm_name):
            smells.append("crlf_dup")
        if CHECK_ORDER_RE.search(norm_name) and not MUTATION_GUARD_RE.search(norm_name):
            smells.append("check_order_micro")
        if base != "test_entry_point.py" and UNKNOWN_OP_RE.search(norm_name):
            smells.append("unknown_op_dup")
        if base.startswith("test_docs_lint_") and DOCS_LINT_REGISTRY_RE.search(norm_name):
            smells.append("docs_lint_registry_dup")
        if uses_toctou_or_unreadable or re.search(
            r"\b(gone after its check|unreadable|cannot be read)\b", norm_name
        ):
            smells.append("toctou_or_unreadable_dup")

        if cli_main_call:
            smells.append("duplicate_cli_route")
        if foreign_imports_call:
            smells.append("foreign_imports_dup")
        if SIGPIPE_RE.search(norm_name) or "into_a_closed_pipe" in calls:
            smells.append("sigpipe_duplicate")
        if PY38_RE.search(norm_name):
            smells.append("py38_guard_dup")
        if private_calls:
            smells.append("private_access")

        if not asserts and not has_raises and not has_helper_assert:
            smells.append("no_assertion")
        elif (
            asserts
            and not has_raises
            and not has_helper_assert
            and all(_is_weak_assert(a) for a in asserts)
        ):
            smells.append("weak_assertion")

        if USAGE_BOILERPLATE_RE.search(norm_name) and not RATE_LIMIT_USAGE_RE.search(norm_name):
            smells.append("usage_boilerplate")

        param_est = _parametrize_count(node)
        if param_est >= 12:
            smells.append("over_parametrized")

        records.append({
            "file": rel,
            "basename": base,
            "func": node.name,
            "node_prefix": "%s::%s" % (rel, node.name),
            "start_line": start,
            "end_line": end,
            "loc": end - start + 1,
            "param_est": param_est,
            "has_py_subprocess": has_py_subprocess,
            "has_subprocess": has_any_subprocess,
            "has_sessions_dec": has_sessions_dec,
            "uses_mod_fixture": bool(arg_names & mod_fixtures),
            "private_calls": sorted(private_calls),
            "smells": sorted(set(smells)),
        })
    return records


_PLUGIN_SOURCE = r'''
import json
import os
import subprocess
import sys
import time
import unittest

import pytest

ORCH_DIR = os.path.normpath(os.environ["TV_ORCH_DIR"])
TESTS_DIR = os.path.normpath(os.environ["TV_TESTS_DIR"])
PROD_SCRIPTS = set(json.loads(os.environ["TV_PROD_SCRIPTS"]))
FAKE_FILES = set(json.loads(os.environ["TV_FAKE_FILES"]))
OUT_DIR = os.environ["TV_OUT_DIR"]
USE_MONITORING = hasattr(sys, "monitoring")
TOOL_ID = 4

_file_ids = {}
_id_to_file = []
_active = False
_prod_lines = set()
_prod_arcs = set()
_fake_lines = set()
_helper_lines = set()
_last_line = {}
_used_subprocess = False
_used_py_subprocess = False
_failed_items = []
# pytest reports a unittest.SkipTest raised in a plain test body as a skip,
# but the call wrapper's outcome still holds the raw unittest.SkipTest. No
# skip raised in a unittest.TestCase method's body - self.skipTest(), raise
# unittest.SkipTest or pytest.skip() - reaches the call wrapper as an
# exception: unittest's run loop catches the skip, and pytest's unittest
# plugin keeps it and reports it as a skip, so the outcome holds none and
# this tuple cannot see any of them.
_SKIP_EXCEPTIONS = (pytest.skip.Exception, unittest.SkipTest)

_orig_popen_init = subprocess.Popen.__init__

_PY_CMD_TOKENS = (
    "python",
    "orch.sh",
    "all.sh",
    "orch_entry.py",
    "hook.py",
    "docs_lint.py",
    "autopilot_container.py",
    "autopilot-up.py",
    "version-bump.py",
    "lens-bench.py",
    "width.py",
    "hook-edit-width.py",
)


def _is_py_subprocess(popen_args):
    if not popen_args:
        return False
    cmd = popen_args[0]
    if isinstance(cmd, (list, tuple)):
        parts = [str(x) for x in cmd]
        if not parts:
            return False
        head = os.path.basename(parts[0]).lower()
        if head in ("git", "sleep", "true", "false", "cat", "rm", "mkdir", "cp", "mv", "ssh"):
            return False
        joined = " ".join(parts).lower()
    else:
        joined = str(cmd).lower()
        head = os.path.basename(joined.split()[0]) if joined.split() else ""
        if head in ("git", "sleep", "true", "false", "ssh"):
            return False
    return any(tok in joined for tok in _PY_CMD_TOKENS)


def _tracked_popen(self, *args, **kwargs):
    global _used_subprocess, _used_py_subprocess
    if _active:
        _used_subprocess = True
        if _is_py_subprocess(args):
            _used_py_subprocess = True
    return _orig_popen_init(self, *args, **kwargs)


subprocess.Popen.__init__ = _tracked_popen


def _file_kind_and_id(filename):
    norm = os.path.normpath(filename)
    if norm in _file_ids:
        return _file_ids[norm]
    if norm in PROD_SCRIPTS or (norm.startswith(ORCH_DIR + os.sep) and norm.endswith(".py")):
        is_fake = norm in FAKE_FILES
        fid = len(_id_to_file)
        _id_to_file.append(os.path.relpath(norm, os.path.dirname(ORCH_DIR)).replace(os.sep, "/"))
        val = (2 if is_fake else 1, fid)
    elif norm.startswith(TESTS_DIR + os.sep) and norm.endswith(".py"):
        base = os.path.basename(norm)
        if not base.startswith("test_"):
            fid = len(_id_to_file)
            _id_to_file.append("tests/" + base)
            val = (3, fid)
        else:
            val = (0, -1)
    else:
        val = (0, -1)
    _file_ids[norm] = val
    return val


if USE_MONITORING:
    _mon = sys.monitoring
    _DISABLE = _mon.DISABLE
    _LINE_EV = _mon.events.LINE
    _PY_START = _mon.events.PY_START
    _PY_RETURN = _mon.events.PY_RETURN
    _code_info = {}

    def _on_py_start(code, offset):
        info = _code_info.get(code)
        if info is None:
            kind, fid = _file_kind_and_id(code.co_filename)
            info = (kind, fid)
            _code_info[code] = info
            if kind == 0:
                return _DISABLE
            _mon.set_local_events(TOOL_ID, code, _LINE_EV | _PY_RETURN)
        elif info[0] == 0:
            return _DISABLE
        if _active:
            _last_line[code] = 0
        return None

    def _on_py_return(code, offset, retval):
        if _active:
            _last_line.pop(code, None)
        return None

    def _on_line(code, lineno):
        if not _active:
            return None
        info = _code_info.get(code)
        if info is None:
            kind, fid = _file_kind_and_id(code.co_filename)
            info = (kind, fid)
            _code_info[code] = info
        kind, fid = info
        if kind == 1:
            _prod_lines.add((fid, lineno))
            prev = _last_line.get(code, 0)
            _prod_arcs.add((fid, prev, lineno))
            _last_line[code] = lineno
        elif kind == 2:
            _fake_lines.add((fid, lineno))
        elif kind == 3:
            _helper_lines.add((fid, lineno))
        return None
else:
    def _trace_fn(frame, event, arg):
        if not _active:
            return None
        code = frame.f_code
        kind, fid = _file_kind_and_id(code.co_filename)
        if kind == 0:
            return None
        if event == "call":
            _last_line[code] = 0
            return _trace_fn
        if event == "line":
            lineno = frame.f_lineno
            if kind == 1:
                _prod_lines.add((fid, lineno))
                prev = _last_line.get(code, 0)
                _prod_arcs.add((fid, prev, lineno))
                _last_line[code] = lineno
            elif kind == 2:
                _fake_lines.add((fid, lineno))
            elif kind == 3:
                _helper_lines.add((fid, lineno))
            return _trace_fn
        if event == "return":
            _last_line.pop(code, None)
        return None


_results = {}
_setup_cache = {}


def pytest_sessionstart(session):
    if "PYTEST_XDIST_WORKER" in os.environ or not hasattr(session.config, "workerinput"):
        if "PYTEST_XDIST_WORKER" in os.environ or not session.config.pluginmanager.hasplugin("xdist"):
            prev = os.environ.pop("TV_PREV_PYTHONPATH", None)
            if prev is not None:
                if prev:
                    os.environ["PYTHONPATH"] = prev
                else:
                    os.environ.pop("PYTHONPATH", None)
    if USE_MONITORING:
        _mon.use_tool_id(TOOL_ID, "orch_test_value")
        _mon.register_callback(TOOL_ID, _PY_START, _on_py_start)
        _mon.register_callback(TOOL_ID, _PY_RETURN, _on_py_return)
        _mon.register_callback(TOOL_ID, _LINE_EV, _on_line)
        _mon.set_events(TOOL_ID, _PY_START)


def pytest_runtest_logreport(report):
    if report.failed:
        _failed_items.append(report.nodeid)


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    global _active, _prod_lines, _prod_arcs, _fake_lines, _helper_lines
    global _last_line, _used_subprocess, _used_py_subprocess
    _prod_lines = set()
    _prod_arcs = set()
    _fake_lines = set()
    _helper_lines = set()
    _last_line = {}
    _used_subprocess = False
    _used_py_subprocess = False
    _active = True
    t0 = time.perf_counter()
    if not USE_MONITORING:
        sys.settrace(_trace_fn)
    try:
        yield
    finally:
        if not USE_MONITORING:
            sys.settrace(None)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        _active = False
        _setup_cache[item.nodeid] = (
            set(_prod_lines),
            set(_prod_arcs),
            set(_fake_lines),
            set(_helper_lines),
            _used_subprocess,
            _used_py_subprocess,
            dt_ms,
        )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    global _active, _prod_lines, _prod_arcs, _fake_lines, _helper_lines
    global _last_line, _used_subprocess, _used_py_subprocess
    s_pl, s_pa, s_fl, s_hl, s_subp, s_pysubp, s_ms = _setup_cache.pop(
        item.nodeid, (set(), set(), set(), set(), False, False, 0.0)
    )
    _prod_lines = set()
    _prod_arcs = set()
    _fake_lines = set()
    _helper_lines = set()
    _last_line = {}
    _used_subprocess = False
    _used_py_subprocess = False
    _active = True
    t0 = time.perf_counter()
    if not USE_MONITORING:
        sys.settrace(_trace_fn)
    try:
        outcome = yield
    finally:
        if not USE_MONITORING:
            sys.settrace(None)
        dt_ms = (time.perf_counter() - t0) * 1000.0
        _active = False
    # A call that stopped at a real skip ran none of its assertions, so the
    # lines it ran first are no measurement. An xfail's body did run, and
    # any xfail ends in no skip exception - a marker xfail in its body's own
    # exception, or none when it passes, and pytest.xfail() in XFailed, which
    # subclasses Failed - so it is recorded. A skip raised in a
    # unittest.TestCase method's body - self.skipTest(), raise
    # unittest.SkipTest or pytest.skip() - is a real skip, yet it reaches
    # here with no exception: unittest's run loop catches the skip, and
    # pytest's unittest plugin keeps it and reports it as a skip. This check
    # cannot see it, so its record is kept although its lines are no
    # measurement. That is the rule's known gap, not intended behaviour.
    if outcome.excinfo is not None and issubclass(outcome.excinfo[0], _SKIP_EXCEPTIONS):
        return
    _results[item.nodeid] = {
        "prod_lines": sorted(_prod_lines | s_pl),
        "prod_arcs": sorted(_prod_arcs | s_pa),
        "call_prod_lines": len(_prod_lines),
        "fake_lines": sorted(_fake_lines | s_fl),
        "helper_lines": sorted(_helper_lines | s_hl),
        "used_subprocess": _used_subprocess or s_subp,
        "used_py_subprocess": _used_py_subprocess or s_pysubp,
        "duration_ms": round(dt_ms + s_ms, 2),
    }


def pytest_sessionfinish(session, exitstatus):
    if USE_MONITORING:
        try:
            _mon.set_events(TOOL_ID, 0)
            _mon.free_tool_id(TOOL_ID)
        except Exception:
            pass
    wid = os.environ.get("PYTEST_XDIST_WORKER", "master")
    if not _results and not _failed_items:
        return
    out_path = os.path.join(OUT_DIR, "shard_%s_%d.json" % (wid, os.getpid()))
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"files": _id_to_file, "items": _results, "failed": _failed_items}, fh)
'''


def _choose_python():
    venv_py = "/opt/orch-dev/bin/python"
    if os.path.isfile(venv_py) and os.access(venv_py, os.X_OK):
        return venv_py
    return sys.executable


def run_dynamic_analysis(test_files, workers):
    with tempfile.TemporaryDirectory(prefix="orch-test-value-") as tmp:
        plugin_dir = os.path.join(tmp, "plugin")
        out_dir = os.path.join(tmp, "out")
        os.makedirs(plugin_dir)
        os.makedirs(out_dir)
        with open(os.path.join(plugin_dir, "tv_plugin.py"), "w", encoding="utf-8") as fh:
            fh.write(_PLUGIN_SOURCE)

        env = dict(os.environ)
        env["PYTHONDONTWRITEBYTECODE"] = "1"
        env["ORCH_TEST_QUIET"] = "1"
        env["TV_ORCH_DIR"] = ORCH_DIR
        env["TV_TESTS_DIR"] = TESTS_DIR
        env["TV_PROD_SCRIPTS"] = json.dumps(sorted(PROD_SCRIPTS))
        env["TV_FAKE_FILES"] = json.dumps(sorted(FAKE_PROD_FILES))
        env["TV_OUT_DIR"] = out_dir
        prev_pp = env.get("PYTHONPATH", "")
        env["TV_PREV_PYTHONPATH"] = prev_pp
        env["PYTHONPATH"] = plugin_dir + (os.pathsep + prev_pp if prev_pp else "")

        cmd = [
            _choose_python(),
            "-m",
            "pytest",
            "-p",
            "tv_plugin",
            "-q",
            "--no-header",
            "--tb=no",
            "--basetemp",
            os.path.join(tmp, "basetemp"),
        ]
        if workers and workers != "0":
            cmd += ["-n", str(workers)]
        if test_files:
            cmd += [os.path.relpath(f, ORCH_PY) for f in test_files]

        proc = subprocess.run(
            cmd,
            cwd=ORCH_PY,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            universal_newlines=True,
        )
        merged_items = {}
        failed_items = []
        for shard_path in sorted(glob.glob(os.path.join(out_dir, "shard_*.json"))):
            with open(shard_path, "r", encoding="utf-8") as fh:
                shard = json.load(fh)
            files = shard["files"]
            failed_items.extend(shard.get("failed", []))
            for nodeid, data in shard["items"].items():
                prod_lines = {(files[fid], ln) for fid, ln in data["prod_lines"]}
                prod_arcs = {(files[fid], a, b) for fid, a, b in data["prod_arcs"]}
                fake_lines = {(files[fid], ln) for fid, ln in data["fake_lines"]}
                helper_lines = {(files[fid], ln) for fid, ln in data.get("helper_lines", [])}
                merged_items[nodeid] = {
                    "prod_lines": prod_lines,
                    "prod_arcs": prod_arcs,
                    "call_prod_lines": data.get("call_prod_lines", len(prod_lines)),
                    "fake_lines": fake_lines,
                    "helper_lines": helper_lines,
                    "used_subprocess": data["used_subprocess"],
                    "used_py_subprocess": data.get("used_py_subprocess", data["used_subprocess"]),
                    "duration_ms": data["duration_ms"],
                }
        return merged_items, sorted(set(failed_items)), proc.returncode, proc.stdout, proc.stderr


def _func_key_of(nodeid):
    bracket = nodeid.find("[")
    return nodeid if bracket == -1 else nodeid[:bracket]


def _param_id_of(nodeid):
    bracket = nodeid.find("[")
    return "" if bracket == -1 else nodeid[bracket + 1 : -1]


def _sessions_redundant(items):
    """True when an @SESSIONS test's [autopilot] cases add 0 lines & 0 arcs over [plain]."""
    pairs = collections.defaultdict(dict)
    for nodeid, data in items:
        if "[" not in nodeid:
            continue
        param = _param_id_of(nodeid)
        parts = param.split("-")
        if "plain" in parts:
            pairs[tuple(p for p in parts if p != "plain")]["plain"] = data
        elif "autopilot" in parts:
            pairs[tuple(p for p in parts if p != "autopilot")]["autopilot"] = data
    matched = 0
    for d in pairs.values():
        if "plain" in d and "autopilot" in d:
            matched += 1
            if (d["autopilot"]["prod_lines"] - d["plain"]["prod_lines"]) or (
                d["autopilot"]["prod_arcs"] - d["plain"]["prod_arcs"]
            ):
                return False
    return matched > 0


def _greedy_cover_size(func_prod_lines, func_prod_arcs, func_py_subproc):
    """Approximate minimum number of test functions covering all observed prod lines & arcs."""
    cov_list = []
    elem_to_funcs = collections.defaultdict(list)
    for key, pl in func_prod_lines.items():
        if func_py_subproc.get(key):
            continue
        items = {("L", x) for x in pl} | {("A", x) for x in func_prod_arcs[key]}
        if items:
            idx = len(cov_list)
            cov_list.append(items)
            for e in items:
                elem_to_funcs[e].append(idx)
    gains = [len(items) for items in cov_list]
    heap = [(-g, i) for i, g in enumerate(gains)]
    heapq.heapify(heap)
    covered = set()
    chosen = 0
    while heap:
        neg_g, idx = heapq.heappop(heap)
        cur = gains[idx]
        if cur <= 0:
            continue
        if cur < -neg_g:
            heapq.heappush(heap, (-cur, idx))
            continue
        chosen += 1
        for e in cov_list[idx]:
            if e not in covered:
                covered.add(e)
                for other in elem_to_funcs[e]:
                    gains[other] -= 1
    return chosen


def score_tests(static_records, dynamic_items, min_score=40):
    by_func = collections.defaultdict(list)
    for nodeid, item in dynamic_items.items():
        by_func[_func_key_of(nodeid)].append((nodeid, item))

    func_prod_lines = {}
    func_prod_arcs = {}
    func_fake_lines = {}
    func_helper_lines = {}
    func_duration = {}
    func_subproc = {}
    func_py_subproc = {}
    func_param_count = {}
    func_same_path_param_ids = {}
    func_redundant_sessions = {}
    func_measured = {}

    for rec in static_records:
        key = rec["node_prefix"]
        items = by_func.get(key, [])
        pl = set()
        pa = set()
        fl = set()
        hl = set()
        dur = 0.0
        subp = rec["has_subprocess"]
        py_subp = rec["has_py_subprocess"]
        for _, it in items:
            pl |= it["prod_lines"]
            pa |= it["prod_arcs"]
            fl |= it["fake_lines"]
            hl |= it["helper_lines"]
            dur += it["duration_ms"]
            if it["used_subprocess"]:
                subp = True
            if it["used_py_subprocess"]:
                py_subp = True

        same_path_param_ids = []
        if len(items) > 1 and not py_subp and pl:
            line_counts = collections.Counter()
            arc_counts = collections.Counter()
            for _, it in items:
                for x in it["prod_lines"]:
                    line_counts[x] += 1
                for x in it["prod_arcs"]:
                    arc_counts[x] += 1
            for nid, it in items:
                if (
                    all(line_counts[x] > 1 for x in it["prod_lines"])
                    and all(arc_counts[x] > 1 for x in it["prod_arcs"])
                ):
                    same_path_param_ids.append(_param_id_of(nid))

        func_prod_lines[key] = pl
        func_prod_arcs[key] = pa
        func_fake_lines[key] = fl
        func_helper_lines[key] = hl
        func_duration[key] = round(dur, 2)
        func_subproc[key] = subp
        func_py_subproc[key] = py_subp
        func_param_count[key] = len(items) if items else rec["param_est"]
        func_same_path_param_ids[key] = same_path_param_ids
        func_redundant_sessions[key] = bool(
            rec["has_sessions_dec"] and items and _sessions_redundant(items)
        )
        func_measured[key] = bool(items)

    global_line_freq = collections.Counter()
    global_arc_freq = collections.Counter()
    file_line_freq = collections.defaultdict(collections.Counter)
    file_arc_freq = collections.defaultdict(collections.Counter)

    for rec in static_records:
        key = rec["node_prefix"]
        f = rec["file"]
        pl = func_prod_lines[key]
        pa = func_prod_arcs[key]
        for x in pl:
            global_line_freq[x] += 1
            file_line_freq[f][x] += 1
        for x in pa:
            global_arc_freq[x] += 1
            file_arc_freq[f][x] += 1

    sig_groups = collections.defaultdict(list)
    for rec in static_records:
        key = rec["node_prefix"]
        pl = func_prod_lines[key]
        pa = func_prod_arcs[key]
        if pl and not func_py_subproc[key]:
            sig = (frozenset(pl), frozenset(pa))
            sig_groups[sig].append(key)

    # Index non-py-subproc functions by production line for fast cross-file subsumption
    line_to_funcs = collections.defaultdict(set)
    for rec in static_records:
        key = rec["node_prefix"]
        if func_prod_lines[key] and not func_py_subproc[key]:
            for x in func_prod_lines[key]:
                line_to_funcs[x].add(key)

    scored = []
    has_dynamic = bool(dynamic_items)

    smell_weights = {
        "constant_mirror": 45,
        "immutability_check": 45,
        "static_file_mirror": 40,
        "golden_mirror": 30,
        "import_graph_check": 40,
        "file_open_count": 35,
        "executable_bit_check": 40,
        "bash_fossil": 40,
        "zero_padded_dup": 35,
        "crlf_dup": 25,
        "check_order_micro": 30,
        "unknown_op_dup": 40,
        "docs_lint_registry_dup": 45,
        "toctou_or_unreadable_dup": 20,
        "duplicate_cli_route": 40,
        "sigpipe_duplicate": 45,
        "foreign_imports_dup": 35,
        "py38_guard_dup": 35,
        "scaffolding_file": 35,
        "private_access": 25,
        "no_assertion": 35,
        "weak_assertion": 30,
        "usage_boilerplate": 20,
        "over_parametrized": 15,
    }

    for rec in static_records:
        key = rec["node_prefix"]
        f = rec["file"]
        pl = func_prod_lines[key]
        pa = func_prod_arcs[key]
        fl = func_fake_lines[key]
        hl = func_helper_lines[key]
        subp = func_subproc[key]
        py_subp = func_py_subproc[key]
        dur = func_duration[key]
        pcount = func_param_count[key]
        # See the module docstring's Unmeasured paragraph.
        unmeasured = has_dynamic and not func_measured[key]

        uniq_lines = sum(1 for x in pl if global_line_freq[x] == 1)
        uniq_arcs = sum(1 for x in pa if global_arc_freq[x] == 1)
        file_uniq_lines = sum(1 for x in pl if file_line_freq[f][x] == 1)
        file_uniq_arcs = sum(1 for x in pa if file_arc_freq[f][x] == 1)

        subsumed_by = []
        cross_file_subsumed_by = []
        exact_dups = []
        if has_dynamic and pl and not py_subp:
            sig = (frozenset(pl), frozenset(pa))
            if len(sig_groups[sig]) > 1:
                exact_dups = [k for k in sig_groups[sig] if k != key]
            # Candidates that contain the rarest line of this test
            rarest_line = min(pl, key=lambda x: len(line_to_funcs[x]))
            for other in line_to_funcs[rarest_line]:
                if other == key or func_py_subproc[other]:
                    continue
                opl = func_prod_lines[other]
                opa = func_prod_arcs[other]
                if len(opl) >= len(pl) and len(opa) >= len(pa):
                    if pl <= opl and pa <= opa:
                        if opl != pl or opa != pa or other < key:
                            if other.startswith(f + "::"):
                                subsumed_by.append(other)
                            else:
                                cross_file_subsumed_by.append(other)

        reasons = list(rec["smells"])
        score = sum(smell_weights.get(s, 10) for s in rec["smells"])

        if has_dynamic:
            if func_redundant_sessions[key]:
                reasons.append("redundant_sessions")
                score += 40
            if func_measured[key] and not pl and not py_subp and not rec["uses_mod_fixture"]:
                if fl:
                    reasons.append("fake_only_coverage")
                    score += 45
                elif hl:
                    reasons.append("test_helper_only_coverage")
                    score += 45
                else:
                    reasons.append("zero_prod_coverage")
                    score += 45
            elif pl and not py_subp:
                if uniq_lines == 0 and uniq_arcs == 0:
                    reasons.append("zero_unique_coverage")
                    score += 20
                if file_uniq_lines == 0 and file_uniq_arcs == 0:
                    reasons.append("file_redundant_coverage")
                    score += 10
                if exact_dups:
                    reasons.append("exact_cov_duplicate")
                    score += 20
                elif subsumed_by:
                    reasons.append("subsumed_in_file")
                    score += 15
                elif cross_file_subsumed_by:
                    reasons.append("cross_file_subsumed")
                    score += 10
            if dur >= 200.0 and uniq_lines == 0 and uniq_arcs == 0:
                reasons.append("slow_without_unique_cov")
                score += 20

            if uniq_lines > 0:
                score -= min(40, 15 + uniq_lines * 3)
            elif uniq_arcs > 0:
                score -= min(25, 10 + uniq_arcs * 2)

        # The only test to run some production line or arc is never a
        # candidate: see the module docstring's Protection paragraph.
        protected = has_dynamic and (uniq_lines > 0 or uniq_arcs > 0)
        # Nor is one whose every signal is coverage sameness: see the
        # docstring's Coverage sameness paragraph.
        coverage_only = bool(reasons) and COVERAGE_SAMENESS.issuperset(reasons)

        scored.append({
            "file": f,
            "func": rec["func"],
            "node_prefix": key,
            "start_line": rec["start_line"],
            "end_line": rec["end_line"],
            "loc": rec["loc"],
            "param_count": pcount,
            "same_path_param_ids": func_same_path_param_ids[key],
            "has_subprocess": subp,
            "has_py_subprocess": py_subp,
            "uses_mod_fixture": rec["uses_mod_fixture"],
            "duration_ms": dur,
            "prod_lines": len(pl),
            "prod_arcs": len(pa),
            "fake_lines": len(fl),
            "helper_lines": len(hl),
            "uniq_prod_lines": uniq_lines,
            "uniq_prod_arcs": uniq_arcs,
            "file_uniq_lines": file_uniq_lines,
            "file_uniq_arcs": file_uniq_arcs,
            "exact_dups": sorted(exact_dups)[:5],
            "subsumed_by": sorted(subsumed_by)[:5],
            "cross_file_subsumed_by": sorted(cross_file_subsumed_by)[:5],
            "reasons": sorted(set(reasons)),
            "score": score,
            "protected": protected,
            "coverage_only": coverage_only,
            "not_measured": unmeasured,
            "candidate": (score >= min_score and not protected and not coverage_only
                          and not unmeasured),
        })

    scored.sort(key=lambda r: (-r["score"], -r["duration_ms"], r["file"], r["start_line"]))
    meta = {
        "total_prod_lines": len(global_line_freq),
        "total_prod_arcs": len(global_arc_freq),
        "has_dynamic": has_dynamic,
        "greedy_cover_funcs": _greedy_cover_size(
            func_prod_lines, func_prod_arcs, func_py_subproc
        ) if has_dynamic else 0,
    }
    return scored, meta


def print_report(scored, meta, top_n, min_score, show_params=False):
    total_funcs = len(scored)
    total_cases = sum(r["param_count"] for r in scored)
    total_loc = sum(r["loc"] for r in scored)
    flagged = [r for r in scored if r["candidate"]]
    spared = sum(1 for r in scored if r["score"] >= min_score and r["protected"])
    same_coverage = sum(1 for r in scored if r["score"] >= min_score and r["coverage_only"]
                        and not r["protected"])
    not_measured = sum(1 for r in scored if r["not_measured"])
    reason_counts = collections.Counter()
    for r in scored:
        for reason in r["reasons"]:
            reason_counts[reason] += 1

    print(
        "Test Value Report: %d test functions (%d cases, %d LOC); %d candidates (score >= %d)"
        % (total_funcs, total_cases, total_loc, len(flagged), min_score)
    )
    if meta.get("has_dynamic"):
        print(
            "Protected: %d more scored >= %d but are the only test of some production line or"
            " arc, so they are not candidates" % (spared, min_score)
        )
        print(
            "Same coverage only: %d more scored >= %d on nothing but another test running the"
            " same lines, which does not show it checks the same thing, so they are not"
            " candidates" % (same_coverage, min_score)
        )
        print(
            "Not measured: %d test functions had no traced run (skipped, errored in setup,"
            " or lost with a worker), so they get no coverage signal and are not candidates"
            % not_measured
        )
    else:
        print(
            "No dynamic pass: nothing here is protected by unique coverage - do not delete"
            " from this report"
        )
    if meta.get("total_prod_lines"):
        print(
            "Dynamic coverage: %d prod lines, %d prod arcs; greedy cover = %d / %d functions"
            % (
                meta["total_prod_lines"],
                meta["total_prod_arcs"],
                meta["greedy_cover_funcs"],
                total_funcs,
            )
        )
    print("\nSignal counts across all functions:")
    for reason, cnt in reason_counts.most_common():
        print("  %-30s %4d" % (reason, cnt))

    file_counts = collections.Counter()
    file_loc = collections.Counter()
    for r in flagged:
        file_counts[r["file"]] += 1
        file_loc[r["file"]] += r["loc"]
    print("\nTop 25 files by candidate count:")
    for f, cnt in file_counts.most_common(25):
        print("  %4d funcs | %5d LOC | %s" % (cnt, file_loc[f], f))

    print("\nTop %d lowest-value candidates:" % min(top_n, len(flagged)))
    for r in flagged[:top_n]:
        print(
            "  [%3d] %s:%d-%d (%dc, %.0fms, prod=%dL/%dA, uniq=%dL/%dA) %s :: %s"
            % (
                r["score"],
                r["file"],
                r["start_line"],
                r["end_line"],
                r["param_count"],
                r["duration_ms"],
                r["prod_lines"],
                r["prod_arcs"],
                r["uniq_prod_lines"],
                r["uniq_prod_arcs"],
                r["func"],
                ",".join(r["reasons"]),
            )
        )
        if show_params and r["same_path_param_ids"]:
            preview = ", ".join(r["same_path_param_ids"][:10])
            more = len(r["same_path_param_ids"]) - 10
            suffix = " (+%d more)" % more if more > 0 else ""
            print("        rows on a path another row runs too (%d/%d), not a reason to drop"
                  " them: %s%s" % (len(r["same_path_param_ids"]), r["param_count"], preview,
                                   suffix))


# How many trailing lines of each pytest stream a failed dynamic pass shows:
# the cause sits at the tail, and a full-suite run can print thousands.
OUTPUT_TAIL_LINES = 40


def _write_output_tail(stream, text):
    """Write the last OUTPUT_TAIL_LINES lines of <text>, pytest's captured
    <stream>, to stderr under a header; nothing when <text> is empty."""
    lines = text.splitlines()[-OUTPUT_TAIL_LINES:]
    if not lines:
        return
    sys.stderr.write("Tail of pytest's %s:\n" % stream)
    for line in lines:
        sys.stderr.write(line + "\n")


def main(argv):
    parser = argparse.ArgumentParser(description="Identify low-value tests in scripts/orch_py/tests/")
    parser.add_argument("--no-dynamic", action="store_true", help="Static analysis only (skip pytest tracing)")
    parser.add_argument("--json", dest="json_out", default="", help="Write full JSON report to PATH")
    parser.add_argument("--top", type=int, default=60, help="Number of top candidates to print")
    parser.add_argument("--min-score", type=int, default=40, help="Minimum low-value score to list")
    parser.add_argument("--workers", default="auto", help="pytest-xdist -n value (default: auto; 0 for serial)")
    parser.add_argument("--show-params", action="store_true", help="Show each candidate's parametrize rows that run no line or arc of their own")
    parser.add_argument("files", nargs="*", help="Specific test files to analyze (default: all)")
    args = parser.parse_args(argv)

    if args.files:
        test_files = [os.path.abspath(f) for f in args.files]
    else:
        test_files = sorted(glob.glob(os.path.join(TESTS_DIR, "test_*.py")))

    conftest_helpers = _discover_conftest_asserting_helpers()
    static_records = []
    for path in test_files:
        static_records.extend(analyze_file_static(path, conftest_helpers=conftest_helpers))

    dynamic_items = {}
    if not args.no_dynamic:
        sys.stderr.write("Running dynamic per-test tracing across %d files...\n" % len(test_files))
        dynamic_items, failed_items, rc, out, err = run_dynamic_analysis(test_files, args.workers)
        sys.stderr.write(
            "Dynamic tracing collected %d test items (pytest exit %d).\n"
            % (len(dynamic_items), rc)
        )
        if failed_items:
            sys.stderr.write("Warning: %d test item(s) failed during tracing:\n" % len(failed_items))
            for nid in failed_items[:10]:
                sys.stderr.write("  FAILED %s\n" % nid)
        if rc not in (0, 1) or not dynamic_items:
            sys.stderr.write(
                "test_value.py: dynamic pass failed (pytest exit %d, %d items collected)\n"
                % (rc, len(dynamic_items))
            )
            _write_output_tail("stderr", err)
            _write_output_tail("stdout", out)
            return 1

    scored, meta = score_tests(static_records, dynamic_items, args.min_score)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(scored, fh, indent=2)
        sys.stderr.write("Wrote JSON report to %s\n" % args.json_out)

    print_report(scored, meta, args.top, args.min_score, show_params=args.show_params)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
