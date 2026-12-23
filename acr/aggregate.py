"""Deterministic post-processing. This is where most hallucinations die:
a finding must point at a real added line whose text matches the quoted evidence."""

import logging
import re

from .diff_parser import FileDiff
from .schemas import SEVERITY_RANK, Finding

log = logging.getLogger("acr")
_WS = re.compile(r"\s+")
_WORD = re.compile(r"[a-z_][a-z0-9_]{2,}")


def _norm(s: str) -> str:
    # Models re-type quotes when they copy code ('next' for "next"); that must not make a real finding "ungrounded".
    return _WS.sub(" ", s.replace("'", '"').replace("`", "")).strip()


def _quotes(evidence: str, line: str) -> bool:
    """True if the quoted evidence is really this added line, or a meaningful part of it.

    Both directions need a guard: a bare `)` or `else:` is contained in almost any quote, so without one an
    invented quote was "grounded" on the nearest closing bracket."""
    if not evidence or not line or not _WORD.search(line.lower()):
        return False
    if evidence == line:
        return True
    if evidence in line:
        return len(evidence) >= 4
    return line in evidence and len(line) >= 0.75 * len(evidence)  # e.g. the model copied the line number too


def _joined_statement(evidence: str, start: int, added: dict[int, str]) -> bool:
    """Models often copy a statement that spans several lines as one. Accept that when the quote starts with a real
    line that ends in an open bracket and names everything on the line after it (the exact text can be garbled)."""
    quote, first = (re.sub(r"[\s,]", "", _norm(t)) for t in (evidence, added[start]))
    words = set(_WORD.findall(added.get(start + 1, "").lower()))
    return (
        len(first) >= 3
        and first[-1] in "([{"
        and quote.startswith(first)
        and bool(words)
        and words <= set(_WORD.findall(evidence.lower()))
    )


def ground(f: Finding, fd: FileDiff, window: int = 3) -> Finding | None:
    """Return the finding snapped to the real line, or None if it can't be grounded in the diff."""
    ev_lines = [_norm(ln.lstrip("+")) for ln in f.evidence.splitlines() if _norm(ln.lstrip("+"))]
    if ev_lines:
        matches = [n for n, text in fd.added_lines.items() if _quotes(ev_lines[0], _norm(text))] or [
            n for n in fd.added_lines if _joined_statement(f.evidence, n, fd.added_lines)
        ]
        if matches:
            f.line = min(matches, key=lambda n: abs(n - f.line))
            return f
    # test-coverage findings often quote a def line loosely; accept if the line itself is added code
    if f.category == "test_coverage" and any(abs(n - f.line) <= window for n in fd.added_lines):
        return f
    return None


# Real problems a finding on a `raise` line can still be about: a leaky message, or the except clause around it.
_NOT_JUST_RAISING = re.compile(
    r"leak|expos|disclos|sensitive|secret|password|token|credential|internal|bare except|swallow|broad|catches all", re.I
)


def _complains_about_raising(f: Finding, fd: FileDiff) -> bool:
    """An error-handling finding on a `raise` line itself ("this exception is not caught here"). Raising on bad input
    IS error handling, and the prompt's rule against it doesn't hold for a 7B model."""
    line = fd.added_lines.get(f.line, "").strip()
    return (
        f.category == "error_handling"
        and bool(re.match(r"raise\b", line))
        and not _NOT_JUST_RAISING.search(f.title + " " + f.explanation)
    )


def _similar(a: Finding, b: Finding) -> bool:
    wa = set(_WORD.findall((a.title + " " + a.explanation).lower()))
    wb = set(_WORD.findall((b.title + " " + b.explanation).lower()))
    jaccard = len(wa & wb) / max(1, len(wa | wb))
    if a.cwe and b.cwe and a.cwe != b.cwe:
        return False  # SQL injection on line 7 and command injection on line 8 are two issues, not one
    if a.category == b.category or jaccard >= 0.25:
        return True
    # Another agent straying into security's lane on the very same line ("security risk: shell=True")
    # next to the security agent's "Command injection" is one issue, even when the wording differs.
    if a.line == b.line and "security" in (a.category, b.category):
        other = b if a.category == "security" else a
        return "secur" in (other.title + " " + other.explanation).lower()
    return False


def dedupe(findings: list[Finding], line_window: int = 2) -> list[Finding]:
    kept: list[Finding] = []
    # Keep the most severe, then the security agent's version (its label and CWE), then the most confident.
    for f in sorted(findings, key=lambda x: (-SEVERITY_RANK[x.severity], x.category != "security", -x.confidence)):
        dup = next((k for k in kept if k.file == f.file and abs(k.line - f.line) <= line_window and _similar(k, f)), None)
        if dup:
            dup.agents = sorted(set(dup.agents + f.agents))
            dup.confidence = max(dup.confidence, f.confidence)
            dup.cwe = dup.cwe or f.cwe  # keep the label when the merged-away twin had one
        else:
            kept.append(f)
    return sorted(kept, key=lambda x: (-SEVERITY_RANK[x.severity], x.file, x.line))


def aggregate(raw: list[Finding], files: list[FileDiff], min_conf: float) -> tuple[list[Finding], dict]:
    by_path = {fd.path: fd for fd in files}
    grounded, dropped_ungrounded, dropped_raise = [], 0, 0
    for f in raw:
        fd = by_path.get(f.file)
        g = ground(f, fd) if fd else None
        if g and fd and _complains_about_raising(g, fd):
            dropped_raise += 1
            log.info("dropped complaint about a raise statement %s:%s %r", g.file, g.line, g.title)
            continue
        if g is None:
            dropped_ungrounded += 1
            log.info("dropped ungrounded %s finding %s:%s %r evidence=%r", f.category, f.file, f.line, f.title, f.evidence)
        else:
            grounded.append(g)
    confident = [f for f in grounded if f.confidence >= min_conf]
    for f in grounded:
        if f.confidence < min_conf:
            log.info("dropped low-confidence (%.2f) %s finding %s:%s %r", f.confidence, f.category, f.file, f.line, f.title)
    final = dedupe(confident)
    stats = {
        "raw": len(raw),
        "dropped_ungrounded": dropped_ungrounded,
        "dropped_raise_complaints": dropped_raise,
        "dropped_low_confidence": len(grounded) - len(confident),
        "merged_duplicates": len(confident) - len(final),
    }
    return final, stats
