"""Runs acr/scanner.py in the browser (Pyodide), for the "Your own code" tab.

Only one thing differs from a normal run: a browser can't start `python -m bandit` as a second program, so Bandit
is called directly here. The rules, the filtering and the diff handling are the ones in acr/.
"""

import json
import logging
import re
import tempfile
from pathlib import Path

from acr import scanner
from acr.diff_parser import FileDiff, parse_diff
from bandit.core.config import BanditConfig
from bandit.core.manager import BanditManager

logging.disable(logging.CRITICAL)


def run_bandit(source: str) -> list[scanner.Lead]:
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "snippet.py"
        path.write_text(source, encoding="utf-8")
        manager = BanditManager(BanditConfig(), "file")
        manager.discover_files([str(path)])
        manager.run_tests()
        return [
            scanner.Lead(i.lineno, f"bandit {i.test_id}", f"CWE-{i.cwe.id}", i.text, i.severity.lower())
            for i in manager.get_issue_list()
            if i.test_id not in scanner.IGNORED_BANDIT
        ]


scanner.run_bandit = run_bandit


def whole_file(text: str) -> FileDiff:
    """Pasted code counts as a new file, so every line is checked."""
    lines = text.split("\n")
    rendered = "\n".join([f"@@ -0,0 +1,{len(lines)} @@"] + [f"{n:>5} + {line}" for n, line in enumerate(lines, 1)])
    return FileDiff("your code", False, dict(enumerate(lines, 1)), rendered)


def scan(text: str) -> str:
    text = text.replace("\r\n", "\n").rstrip("\n")
    is_diff = re.search(r"^(diff --git |@@ -\d)", text, re.M) is not None
    if is_diff and not re.search(r"^\+\+\+ ", text, re.M):
        text = "--- a/your_code.py\n+++ b/your_code.py\n" + text[text.index("@@ -") :]
    try:
        files = [f for f in parse_diff(text + "\n") if f.reviewable] if is_diff else [whole_file(text)]
    except Exception:  # unidiff raises several kinds of error for a cut-off diff
        return json.dumps({"error": "This looks like a diff, but part of it is missing. Paste all of it, or just the code."})
    if not files:
        return json.dumps({"error": "There is no new Python code in this diff."})
    out = []
    for f in files:
        lines = []
        for row in f.rendered.split("\n"):
            if m := scanner.NUMBERED_ROW.match(row):
                lines.append([m.group(2) if is_diff else "", int(m.group(1)), m.group(3)])
            elif row.startswith("      - "):
                lines.append(["-", None, row[8:]])
        broken = None if is_diff else scanner._parses(text.split("\n"))
        found = [{"line": x.line, "cwe": x.cwe, "message": x.message, "severity": x.severity} for x in scanner.leads_for(f, None)]
        out.append({"path": f.path, "lines": lines, "broken": broken, "found": found})
    return json.dumps({"files": out})
