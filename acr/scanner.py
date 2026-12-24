"""Static "leads" for the security agent: Bandit plus a few precise AST rules.

Rule-based scanners are good at patterns (shell=True, SQL built from strings) and bad at judgement (is
this value attacker-controlled? is it already validated?). LLMs are the opposite. So the scanner runs
first and only on the lines a change adds, and its hits are handed to the security agent as leads to
confirm or dismiss. Nothing here calls a model, and a scanner failure never breaks a review.
"""

from __future__ import annotations

import ast
import json
import logging
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, cast

from .diff_parser import NUMBERED_ROW, FileDiff
from .tools import RepoContext

if TYPE_CHECKING:  # keeps pydantic out of the scanner, which also runs in the browser (docs/scan.py)
    from .schemas import Severity

log = logging.getLogger("acr")

# Bandit checks that only say "this module is imported" or fire on every test: noise for a reviewer.
IGNORED_BANDIT = {"B101", "B403", "B404", "B405", "B406", "B408", "B410", "B311"}
REQUEST_ATTRS = {"args", "form", "values", "GET", "POST", "json", "data", "cookies", "headers", "referrer", "files"}
SAFE_PATH_CALLS = {"secure_filename", "basename", "normpath", "realpath", "abspath", "is_relative_to", "commonpath"}
FETCH_CALLS = {"get", "post", "put", "request", "urlopen", "get_url", "urlretrieve"}
DICT_LIKE_FETCH = {"get", "post", "put", "request"}  # only a fetch on an HTTP client: options.get(url_key) is a dict lookup
HTTP_CLIENT = re.compile(r"requests|httpx|aiohttp|urllib|http|session|client", re.I)


@dataclass
class Lead:
    line: int
    rule: str
    cwe: str
    message: str
    severity: Severity

    def render(self) -> str:
        return f"- line {self.line}: [{self.rule}, {self.cwe}] {self.message}"


def _parses(lines: list[str]) -> int | None:
    """None if the lines are valid Python, otherwise the 1-based line where parsing failed."""
    try:
        ast.parse("\n".join(lines) + "\n")
        return None
    except (SyntaxError, ValueError) as e:
        return getattr(e, "lineno", None) or 1


def _repair(block: list[str]) -> tuple[list[str], int]:
    """Make a diff hunk parse. Hunks usually start in the middle of a function, so open the missing outer blocks
    with `if 1:` (or `try:` when the hunk goes on with except/finally); if it still fails, keep the part before the
    error. Returns the lines and how many opening lines were added in front."""
    code = [ln for ln in block if ln.strip() and not ln.lstrip().startswith("#")]
    if not code:
        return [], 0
    first = len(code[0]) - len(code[0].lstrip())
    levels = sorted({n for ln in code if (n := len(ln) - len(ln.lstrip())) < first} | ({0} if first else set()))
    handler = re.compile(r"(except\b|finally\s*:)")
    opened = []
    for n in levels:
        at_level = next((ln.strip() for ln in code if len(ln) - len(ln.lstrip()) == n), "")
        opened.append(" " * n + ("try:" if handler.match(at_level) else "if 1:"))
    lines = opened + block
    while (bad := _parses(lines)) is not None:
        lines = lines[: min(bad, len(lines)) - 1]
        if len(lines) <= len(opened):
            return [], 0
    return lines, len(opened)


def _from_hunks(fd: FileDiff) -> tuple[str, dict[int, int]]:
    """Parseable source built from the diff alone, plus a map from its line numbers to the real ones."""
    source: list[str] = []
    real: dict[int, int] = {}
    hunks: list[list[tuple[int, str]]] = []
    for row in fd.rendered.split("\n"):
        if row.startswith("@@"):
            hunks.append([])
        elif (m := NUMBERED_ROW.match(row)) and hunks:
            hunks[-1].append((int(m.group(1)), m.group(3)))
    for hunk in hunks:
        lines, extra = _repair([text for _, text in hunk])
        for i, line in enumerate(lines):
            source.append(line)
            if i >= extra:
                real[len(source)] = hunk[i - extra][0]
    return "\n".join(source) + "\n", real


def _source_for(fd: FileDiff, repo: RepoContext | None) -> tuple[str, dict[int, int] | None]:
    """(source, line map). The whole new file when we have the repo (so it parses, map None); otherwise whatever
    can be parsed from the diff's hunks."""
    if repo:
        text = repo.file_text(fd.path)
        lines = text.split("\n")
        if text and all(n <= len(lines) and lines[n - 1].rstrip() == t.rstrip() for n, t in fd.added_lines.items()):
            return text, None
        if text:  # e.g. --pr with a clone that is still on main: scanning it would report the wrong lines
            log.warning("%s at %s is not the version in this diff, scanning the diff only", fd.path, repo.ref)
    return _from_hunks(fd)


def run_bandit(source: str) -> list[Lead]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snippet.py"
        path.write_text(source, encoding="utf-8")
        try:
            res = subprocess.run(
                [sys.executable, "-m", "bandit", "-q", "-f", "json", str(path)],
                capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60,
            )  # fmt: skip
            results = json.loads(res.stdout or "{}").get("results", [])
        except (subprocess.TimeoutExpired, json.JSONDecodeError, OSError) as e:
            log.warning("bandit failed: %s", e)
            return []
    return [
        Lead(r["line_number"], f"bandit {r['test_id']}", f"CWE-{r.get('issue_cwe', {}).get('id', '?')}", r["issue_text"],
             cast("Severity", r["issue_severity"].lower()))
        for r in results
        if r["test_id"] not in IGNORED_BANDIT
    ]  # fmt: skip


def _names(node: ast.AST) -> set[str]:
    return {n.id for n in ast.walk(node) if isinstance(n, ast.Name)}


def _from_request(node: ast.AST) -> bool:
    """True if the expression reads request data: request.args, request.form["x"], request.GET.get(...)."""
    return any(
        isinstance(n, ast.Attribute) and n.attr in REQUEST_ATTRS and isinstance(n.value, ast.Name) and n.value.id == "request"
        for n in ast.walk(node)
    )


def _call_name(call: ast.Call) -> str:
    f = call.func
    return f.attr if isinstance(f, ast.Attribute) else f.id if isinstance(f, ast.Name) else ""


def _receiver(call: ast.Call) -> str:
    return ast.unparse(call.func.value) if isinstance(call.func, ast.Attribute) else ""


def _str_join(call: ast.Call) -> bool:
    """ ", ".join(parts) and sep.join(parts) build text, not a path; os.path.join and posixpath.join do build one."""
    return _call_name(call) == "join" and not re.search(r"path", _receiver(call), re.I) and isinstance(call.func, ast.Attribute)


def _outside_functions(tree: ast.Module) -> list[ast.AST]:
    out, todo = [], list(ast.iter_child_nodes(tree))
    while todo:
        node = todo.pop()
        if not isinstance(node, ast.FunctionDef | ast.AsyncFunctionDef):
            out.append(node)
            todo += ast.iter_child_nodes(node)
    return out


def ast_rules(source: str) -> list[Lead]:
    """Patterns Bandit doesn't cover, kept deliberately narrow: they are leads for the model, not verdicts."""
    try:
        tree = ast.parse(source)
    except SyntaxError:
        return []
    leads: list[Lead] = []
    scopes: list[tuple[set[str], list[ast.AST]]] = [(set(), _outside_functions(tree))]
    for fn in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef | ast.AsyncFunctionDef)]:
        a = fn.args
        every = a.posonlyargs + a.args + a.kwonlyargs + [x for x in (a.vararg, a.kwarg) if x]
        scopes.append(({x.arg for x in every} - {"self", "cls"}, list(ast.walk(fn))))
    for params, nodes in scopes:
        sanitized = any(isinstance(c, ast.Call) and _call_name(c) in SAFE_PATH_CALLS for c in nodes)
        for call in [c for c in nodes if isinstance(c, ast.Call)]:
            name, args = _call_name(call), call.args + [k.value for k in call.keywords]
            tainted = [a for a in args if _from_request(a) or (_names(a) & params)]
            if name in ("redirect", "HttpResponseRedirect") and any(_from_request(a) for a in args):
                leads.append(Lead(call.lineno, "acr open-redirect", "CWE-601",
                                  "Redirect target comes from the request without an allow-list check", "medium"))  # fmt: skip
            elif (
                name in ("open", "join", "send_file", "send_from_directory") and tainted and not _str_join(call) and not sanitized
            ):
                leads.append(Lead(call.lineno, "acr path", "CWE-22",
                                  f"{name}() builds a file path from caller/request input without normalising it", "low"))  # fmt: skip
            elif (
                name in FETCH_CALLS
                and (name not in DICT_LIKE_FETCH or HTTP_CLIENT.search(_receiver(call)))
                and args
                and (_from_request(args[0]) or _names(args[0]) & params)
                and "url" in ast.unparse(args[0]).lower()
            ):
                leads.append(Lead(call.lineno, "acr ssrf", "CWE-918",
                                  f"{name}() fetches a URL that comes from caller/request input", "low"))  # fmt: skip
    return leads


def leads_for(fd: FileDiff, repo: RepoContext | None) -> list[Lead]:
    """Scanner leads on the lines this change adds, de-duplicated by (line, CWE)."""
    source, real = _source_for(fd, repo)
    if not source.strip():
        return []
    seen, out = set(), []
    leads = run_bandit(source) + ast_rules(source)
    if real is not None:
        for lead in leads:
            lead.line = real.get(lead.line, 0)
    for lead in sorted(leads, key=lambda x: x.line):
        if lead.line in fd.added_lines and (lead.line, lead.cwe) not in seen:
            seen.add((lead.line, lead.cwe))
            out.append(lead)
    return out
