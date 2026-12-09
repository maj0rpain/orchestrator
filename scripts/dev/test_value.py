#!/usr/bin/env python3
"""scripts/dev/test_value.py: identify low-value tests in scripts/orch_py/tests/.

Combines static AST/pattern analysis with dynamic per-test execution tracing
(via Python 3.12+ sys.monitoring, falling back to sys.settrace on 3.9-3.11) to
flag tests that do not provide clear, useful behavioral signal:

  Dynamic signals (measured per test item):
    - zero_prod_coverage / fake_only_coverage: executes 0 production lines
    - zero_unique_coverage: 0 unique production lines and 0 unique branch arcs
    - file_redundant_coverage: 0 lines/arcs unique within its own test file
    - exact_cov_duplicate / subsumed_in_file: identical or subset prod path
    - redundant_sessions: @SESSIONS test whose [autopilot] run executes the
      exact same production lines & arcs as [plain]
    - redundant_parametrize_cases: parametrized cases adding 0 new lines/arcs
    - slow_without_unique_cov: >= 200ms with 0 unique lines/arcs

  Static signals (AST & source inspection):
    - scaffolding_file: tests test-helpers/fakes rather than shipped code
    - constant_mirror: asserts literal fields of module constants/tables
    - immutability_check: tests MappingProxyType/frozen dataclass TypeError
    - static_file_mirror: mirrors repo text files (Dockerfile/hooks.json/etc.)
    - bash_fossil: bash-migration parity, no-jq/no-awk, or deleted-cmd fossils
    - duplicate_cli_route: tests cli.main() routing outside test_entry_point
    - sigpipe_duplicate: repeated closed-pipe SIGPIPE subprocess checks
    - foreign_imports_dup: repeated per-module stdlib-only import scans
    - py38_guard_dup: repeated Python < 3.9 version-check tests
    - import_graph_check: subprocess sys.modules import-order assertions
    - file_open_count: Opens(...) micro-tests asserting local open() counts
    - executable_bit_check: os.access(..., X_OK) or mode-644 checks
    - private_access: calls private _helper methods on production objects
    - usage_boilerplate: tests only usage/unknown-op/arg-count refusals
    - weak_assertion: only trivial truthiness/is-not-None/isinstance checks
    - over_parametrized: >= 12 parametrized cases on one test function

Usage:
    scripts/dev/test_value.py [--no-dynamic] [--json PATH] [--top N]
                              [--min-score N] [--workers W] [TEST_FILE ...]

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
import json  # noqa: E402
import os  # noqa: E402
import re  # noqa: E402
import subprocess  # noqa: E402
import tempfile  # noqa: E402

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
ORCH_PY = os.path.join(REPO_ROOT, "scripts", "orch_py")
TESTS_DIR = os.path.join(ORCH_PY, "tests")
ORCH_DIR = os.path.join(ORCH_PY, "orch")

FAKE_PROD_FILES = {
    os.path.normpath(os.path.join(ORCH_DIR, "gh_fake.py")),
    os.path.normpath(os.path.join(ORCH_DIR, "docker_fake.py")),
}

SCAFFOLDING_TEST_FILES = {
    "test_gh_fake.py",
    "test_docker_fake.py",
    "test_conftest.py",
    "test_protocol_bound.py",
    "test_teardown_stop.py",
}

BASH_FOSSIL_RE = re.compile(
    r"\b("
    r"as bash(?:'s)?|bash(?:'s)? printf|bash parser|bash helper|bash lookup|"
    r"before it was deleted|was deleted|were deleted|deleted bash|"
    r"converted earlier|converted before|converted after|keeps its flush failure|"
    r"were removed: they stay unknown|as the bash|as the deleted bash|"
    r"pinned.*bash|bash's answers|needs_no_awk|no_jq_on_path"
    r")\b",
    re.I,
)
SIGPIPE_RE = re.compile(r"closed_pipe|sigpipe|broken_pipe", re.I)
UNKNOWN_OP_USAGE_RE = re.compile(
    r"unknown[_ ].*op|usage(?!_limit)|extra[_ ]arg|missing[_ ]arg|bogus|no[_ ]arg|"
    r"refuses.*flag|unknown[_ ]flag|unknown[_ ]verb",
    re.I,
)
PY38_RE = re.compile(r"below_python_3_9|python_below_3_9|py38|3_8_10", re.I)
STATIC_FILE_RE = re.compile(
    r"\b(DOCKERFILE|HOOKS_JSON|ROOT_HOOKS_JSON|SETTINGS|GOLDEN)\b.*\.read_(text|bytes)\("
)
IMPORT_GRAPH_RE = re.compile(r"\bsys\.modules\b")
EXEC_BIT_RE = re.compile(r"os\.access\([^)]*X_OK|mode_644|0o644")
SUBPROCESS_CALLS = {
    "subprocess.run",
    "subprocess.Popen",
    "subprocess.check_output",
    "subprocess.check_call",
    "subprocess.call",
    "orch_sh",
    "bash_run",
    "into_a_closed_pipe",
    "run_git",
    "run_git_failing",
    "run_hook",
    "run_script",
    "run_all",
}
CONFTEST_ASSERTING_HELPERS = {
    "refuse",
    "died_of",
    "outcome",
    "answered",
}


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


def _module_asserting_helpers(tree):
    direct = set(CONFTEST_ASSERTING_HELPERS)
    call_graph = {}
    for node in tree.body:
        if isinstance(node, ast.FunctionDef) and not node.name.startswith("test_"):
            has_a = False
            called = set()
            for sub in ast.walk(node):
                if isinstance(sub, ast.Assert):
                    has_a = True
                elif isinstance(sub, ast.Call):
                    d = _dotted_name(sub.func)
                    if d.endswith("pytest.raises") or d == "raises":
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


def analyze_file_static(path):
    """Return a list of static test-function records for <path>."""
    rel = os.path.relpath(path, ORCH_PY).replace(os.sep, "/")
    base = os.path.basename(path)
    with open(path, "r", encoding="utf-8") as fh:
        src = fh.read()
    lines = src.splitlines()
    tree = ast.parse(src, filename=path)

    asserting_helpers = _module_asserting_helpers(tree)
    mod_fixtures = _module_scoped_fixtures(tree)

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
        arg_names = {a.arg for a in node.args.args}
        dec_texts = [lines[d.lineno - 1].strip() for d in node.decorator_list]
        has_sessions_dec = any("@SESSIONS" in d for d in dec_texts)

        calls = set()
        simple_calls = set()
        private_calls = set()
        asserts = []
        raises_types = []
        has_raises = False
        has_subprocess = False
        cli_main_call = False
        foreign_imports_call = False
        uses_opens = False

        for sub in ast.walk(node):
            if isinstance(sub, ast.Call):
                d = _dotted_name(sub.func)
                if d:
                    calls.add(d)
                    if "." not in d:
                        simple_calls.add(d)
                if d in SUBPROCESS_CALLS or d.startswith("subprocess."):
                    has_subprocess = True
                if d == "cli.main" and base != "test_entry_point.py":
                    cli_main_call = True
                if d == "foreign_imports" and base != "test_conftest.py":
                    foreign_imports_call = True
                if d == "Opens":
                    uses_opens = True
                if isinstance(sub.func, ast.Attribute):
                    attr = sub.func.attr
                    if attr.startswith("_") and not attr.startswith("__"):
                        private_calls.add(attr)
                if d.endswith("pytest.raises") or d == "raises":
                    has_raises = True
                    if sub.args:
                        raises_types.append(_dotted_name(sub.args[0]))
            elif isinstance(sub, ast.Assert):
                asserts.append(sub.test)

        has_helper_assert = bool(simple_calls & asserting_helpers)
        smells = []
        if base in SCAFFOLDING_TEST_FILES:
            smells.append("scaffolding_file")

        const_asserts = sum(1 for a in asserts if _is_constant_attr_compare(a))
        if asserts and const_asserts == len(asserts) and not has_raises:
            smells.append("constant_mirror")
        if any(rt in ("TypeError", "AttributeError", "FrozenInstanceError") for rt in raises_types):
            if "immutab" in node.name or "MappingProxy" in body_src or "HOST_SPECS" in body_src:
                smells.append("immutability_check")
            elif re.search(r"#\s*type:\s*ignore", body_src):
                smells.append("immutability_check")

        if STATIC_FILE_RE.search(body_src):
            smells.append("static_file_mirror")
        if IMPORT_GRAPH_RE.search(body_src) or "import_graph" in base:
            smells.append("import_graph_check")
        if uses_opens:
            smells.append("file_open_count")
        if EXEC_BIT_RE.search(body_src) or "is_executable" in node.name or "mode_644" in node.name:
            smells.append("executable_bit_check")

        if (
            BASH_FOSSIL_RE.search(doc)
            or BASH_FOSSIL_RE.search(node.name)
            or BASH_FOSSIL_RE.search(lead_comment)
        ):
            smells.append("bash_fossil")
        if cli_main_call:
            smells.append("duplicate_cli_route")
        if foreign_imports_call:
            smells.append("foreign_imports_dup")
        if SIGPIPE_RE.search(node.name) or "into_a_closed_pipe" in calls:
            smells.append("sigpipe_duplicate")
        if PY38_RE.search(node.name):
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

        if UNKNOWN_OP_USAGE_RE.search(node.name):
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
            "has_subprocess": has_subprocess,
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

import pytest

ORCH_DIR = os.path.normpath(os.environ["TV_ORCH_DIR"])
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
_last_line = {}
_used_subprocess = False

_orig_popen_init = subprocess.Popen.__init__


def _tracked_popen(self, *args, **kwargs):
    global _used_subprocess
    if _active:
        _used_subprocess = True
    return _orig_popen_init(self, *args, **kwargs)


subprocess.Popen.__init__ = _tracked_popen


def _file_kind_and_id(filename):
    norm = os.path.normpath(filename)
    if norm in _file_ids:
        return _file_ids[norm]
    if norm.startswith(ORCH_DIR + os.sep) and norm.endswith(".py"):
        is_fake = norm in FAKE_FILES
        fid = len(_id_to_file)
        _id_to_file.append(os.path.relpath(norm, ORCH_DIR).replace(os.sep, "/"))
        val = (2 if is_fake else 1, fid)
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


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_setup(item):
    global _active, _prod_lines, _prod_arcs, _fake_lines, _last_line, _used_subprocess
    _prod_lines = set()
    _prod_arcs = set()
    _fake_lines = set()
    _last_line = {}
    _used_subprocess = False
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
            _used_subprocess,
            dt_ms,
        )


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_call(item):
    global _active, _prod_lines, _prod_arcs, _fake_lines, _last_line, _used_subprocess
    s_pl, s_pa, s_fl, s_subp, s_ms = _setup_cache.pop(
        item.nodeid, (set(), set(), set(), False, 0.0)
    )
    _prod_lines = set()
    _prod_arcs = set()
    _fake_lines = set()
    _last_line = {}
    _used_subprocess = False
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
        _results[item.nodeid] = {
            "prod_lines": sorted(_prod_lines | s_pl),
            "prod_arcs": sorted(_prod_arcs | s_pa),
            "call_prod_lines": len(_prod_lines),
            "fake_lines": sorted(_fake_lines | s_fl),
            "used_subprocess": _used_subprocess or s_subp,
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
    if not _results:
        return
    out_path = os.path.join(OUT_DIR, "shard_%s_%d.json" % (wid, os.getpid()))
    with open(out_path, "w", encoding="utf-8") as fh:
        json.dump({"files": _id_to_file, "items": _results}, fh)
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
        for shard_path in sorted(glob.glob(os.path.join(out_dir, "shard_*.json"))):
            with open(shard_path, "r", encoding="utf-8") as fh:
                shard = json.load(fh)
            files = shard["files"]
            for nodeid, data in shard["items"].items():
                prod_lines = {(files[fid], ln) for fid, ln in data["prod_lines"]}
                prod_arcs = {(files[fid], a, b) for fid, a, b in data["prod_arcs"]}
                fake_lines = {(files[fid], ln) for fid, ln in data["fake_lines"]}
                merged_items[nodeid] = {
                    "prod_lines": prod_lines,
                    "prod_arcs": prod_arcs,
                    "call_prod_lines": data.get("call_prod_lines", len(prod_lines)),
                    "fake_lines": fake_lines,
                    "used_subprocess": data["used_subprocess"],
                    "duration_ms": data["duration_ms"],
                }
        return merged_items, proc.returncode, proc.stdout, proc.stderr


def _func_key_of(nodeid):
    bracket = nodeid.find("[")
    return nodeid if bracket == -1 else nodeid[:bracket]


def _sessions_redundant(items):
    """True when an @SESSIONS test's [autopilot] cases add 0 lines & 0 arcs over [plain]."""
    pairs = collections.defaultdict(dict)
    for nodeid, data in items:
        if "[" not in nodeid:
            continue
        param = nodeid.split("[", 1)[1][:-1]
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


def score_tests(static_records, dynamic_items):
    by_func = collections.defaultdict(list)
    for nodeid, item in dynamic_items.items():
        by_func[_func_key_of(nodeid)].append((nodeid, item))

    func_prod_lines = {}
    func_prod_arcs = {}
    func_fake_lines = {}
    func_duration = {}
    func_subproc = {}
    func_param_count = {}
    func_redundant_params = {}
    func_redundant_sessions = {}

    for rec in static_records:
        key = rec["node_prefix"]
        items = by_func.get(key, [])
        pl = set()
        pa = set()
        fl = set()
        dur = 0.0
        subp = rec["has_subprocess"]
        for _, it in items:
            pl |= it["prod_lines"]
            pa |= it["prod_arcs"]
            fl |= it["fake_lines"]
            dur += it["duration_ms"]
            if it["used_subprocess"]:
                subp = True

        redundant_params = 0
        if len(items) > 1 and not subp and pl:
            line_counts = collections.Counter()
            arc_counts = collections.Counter()
            for _, it in items:
                for x in it["prod_lines"]:
                    line_counts[x] += 1
                for x in it["prod_arcs"]:
                    arc_counts[x] += 1
            for _, it in items:
                if (
                    all(line_counts[x] > 1 for x in it["prod_lines"])
                    and all(arc_counts[x] > 1 for x in it["prod_arcs"])
                ):
                    redundant_params += 1

        func_prod_lines[key] = pl
        func_prod_arcs[key] = pa
        func_fake_lines[key] = fl
        func_duration[key] = round(dur, 2)
        func_subproc[key] = subp
        func_param_count[key] = len(items) if items else rec["param_est"]
        func_redundant_params[key] = redundant_params
        func_redundant_sessions[key] = bool(
            rec["has_sessions_dec"] and items and _sessions_redundant(items)
        )

    global_line_freq = collections.Counter()
    global_arc_freq = collections.Counter()
    file_line_freq = collections.defaultdict(collections.Counter)
    file_arc_freq = collections.defaultdict(collections.Counter)
    by_file = collections.defaultdict(list)

    for rec in static_records:
        key = rec["node_prefix"]
        f = rec["file"]
        by_file[f].append(key)
        for x in func_prod_lines[key]:
            global_line_freq[x] += 1
            file_line_freq[f][x] += 1
        for x in func_prod_arcs[key]:
            global_arc_freq[x] += 1
            file_arc_freq[f][x] += 1

    sig_groups = collections.defaultdict(list)
    for rec in static_records:
        key = rec["node_prefix"]
        pl = func_prod_lines[key]
        pa = func_prod_arcs[key]
        if pl and not func_subproc[key]:
            sig = (frozenset(pl), frozenset(pa))
            sig_groups[sig].append(key)

    scored = []
    has_dynamic = bool(dynamic_items)

    smell_weights = {
        "constant_mirror": 45,
        "immutability_check": 45,
        "static_file_mirror": 40,
        "import_graph_check": 40,
        "file_open_count": 35,
        "executable_bit_check": 40,
        "bash_fossil": 35,
        "duplicate_cli_route": 40,
        "sigpipe_duplicate": 45,
        "foreign_imports_dup": 35,
        "py38_guard_dup": 35,
        "scaffolding_file": 25,
        "private_access": 25,
        "no_assertion": 35,
        "weak_assertion": 30,
        "usage_boilerplate": 15,
        "over_parametrized": 15,
    }

    for rec in static_records:
        key = rec["node_prefix"]
        f = rec["file"]
        pl = func_prod_lines[key]
        pa = func_prod_arcs[key]
        fl = func_fake_lines[key]
        subp = func_subproc[key]
        dur = func_duration[key]
        pcount = func_param_count[key]
        rparams = func_redundant_params[key]

        uniq_lines = sum(1 for x in pl if global_line_freq[x] == 1)
        uniq_arcs = sum(1 for x in pa if global_arc_freq[x] == 1)
        file_uniq_lines = sum(1 for x in pl if file_line_freq[f][x] == 1)
        file_uniq_arcs = sum(1 for x in pa if file_arc_freq[f][x] == 1)

        subsumed_by = []
        exact_dups = []
        if has_dynamic and pl and not subp:
            sig = (frozenset(pl), frozenset(pa))
            if len(sig_groups[sig]) > 1:
                exact_dups = [k for k in sig_groups[sig] if k != key]
            for other in by_file[f]:
                if other == key or func_subproc[other]:
                    continue
                opl = func_prod_lines[other]
                opa = func_prod_arcs[other]
                if len(opl) >= len(pl) and len(opa) >= len(pa):
                    if pl <= opl and pa <= opa:
                        if opl != pl or opa != pa or other < key:
                            subsumed_by.append(other)

        reasons = list(rec["smells"])
        score = sum(smell_weights.get(s, 10) for s in rec["smells"])

        if has_dynamic:
            if func_redundant_sessions[key]:
                reasons.append("redundant_sessions")
                score += 40
            if not pl and not subp and not rec["uses_mod_fixture"]:
                if fl:
                    reasons.append("fake_only_coverage")
                    score += 40
                else:
                    reasons.append("zero_prod_coverage")
                    score += 45
            elif pl and not subp:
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
            if pcount >= 4 and rparams > 0 and rparams >= pcount - 1:
                reasons.append("redundant_parametrize_cases")
                score += 15
            if dur >= 200.0 and uniq_lines == 0 and uniq_arcs == 0:
                reasons.append("slow_without_unique_cov")
                score += 20

            if uniq_lines > 0:
                score -= min(40, 15 + uniq_lines * 3)
            elif uniq_arcs > 0:
                score -= min(25, 10 + uniq_arcs * 2)

        scored.append({
            "file": f,
            "func": rec["func"],
            "node_prefix": key,
            "start_line": rec["start_line"],
            "end_line": rec["end_line"],
            "loc": rec["loc"],
            "param_count": pcount,
            "redundant_params": rparams,
            "has_subprocess": subp,
            "uses_mod_fixture": rec["uses_mod_fixture"],
            "duration_ms": dur,
            "prod_lines": len(pl),
            "prod_arcs": len(pa),
            "fake_lines": len(fl),
            "uniq_prod_lines": uniq_lines,
            "uniq_prod_arcs": uniq_arcs,
            "file_uniq_lines": file_uniq_lines,
            "file_uniq_arcs": file_uniq_arcs,
            "exact_dups": exact_dups[:5],
            "subsumed_by": subsumed_by[:5],
            "reasons": sorted(set(reasons)),
            "score": score,
        })

    scored.sort(key=lambda r: (-r["score"], -r["duration_ms"], r["file"], r["start_line"]))
    return scored


def print_report(scored, top_n, min_score):
    total_funcs = len(scored)
    total_cases = sum(r["param_count"] for r in scored)
    total_loc = sum(r["loc"] for r in scored)
    flagged = [r for r in scored if r["score"] >= min_score]
    reason_counts = collections.Counter()
    for r in scored:
        for reason in r["reasons"]:
            reason_counts[reason] += 1

    print(
        "Test Value Report: %d test functions (%d cases, %d LOC); %d scored >= %d"
        % (total_funcs, total_cases, total_loc, len(flagged), min_score)
    )
    print("\nSignal counts across all functions:")
    for reason, cnt in reason_counts.most_common():
        print("  %-30s %4d" % (reason, cnt))

    file_counts = collections.Counter()
    file_loc = collections.Counter()
    for r in flagged:
        file_counts[r["file"]] += 1
        file_loc[r["file"]] += r["loc"]
    print("\nTop 25 files by flagged test count (score >= %d):" % min_score)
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


def main(argv):
    parser = argparse.ArgumentParser(description="Identify low-value tests in scripts/orch_py/tests/")
    parser.add_argument("--no-dynamic", action="store_true", help="Static analysis only (skip pytest tracing)")
    parser.add_argument("--json", dest="json_out", default="", help="Write full JSON report to PATH")
    parser.add_argument("--top", type=int, default=60, help="Number of top candidates to print")
    parser.add_argument("--min-score", type=int, default=40, help="Minimum low-value score to list")
    parser.add_argument("--workers", default="auto", help="pytest-xdist -n value (default: auto; 0 for serial)")
    parser.add_argument("files", nargs="*", help="Specific test files to analyze (default: all)")
    args = parser.parse_args(argv)

    if args.files:
        test_files = [os.path.abspath(f) for f in args.files]
    else:
        test_files = sorted(glob.glob(os.path.join(TESTS_DIR, "test_*.py")))

    static_records = []
    for path in test_files:
        static_records.extend(analyze_file_static(path))

    dynamic_items = {}
    if not args.no_dynamic:
        sys.stderr.write("Running dynamic per-test tracing across %d files...\n" % len(test_files))
        dynamic_items, rc, out, err = run_dynamic_analysis(test_files, args.workers)
        sys.stderr.write(
            "Dynamic tracing collected %d test items (pytest exit %d).\n"
            % (len(dynamic_items), rc)
        )

    scored = score_tests(static_records, dynamic_items)
    if args.json_out:
        with open(args.json_out, "w", encoding="utf-8") as fh:
            json.dump(scored, fh, indent=2)
        sys.stderr.write("Wrote JSON report to %s\n" % args.json_out)

    print_report(scored, args.top, args.min_score)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
