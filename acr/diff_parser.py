"""Parse a unified diff into per-file views with explicit line numbers.

Small local models are bad at counting lines. Printing the real new-file line number
next to every line is the single cheapest accuracy win in this project.
"""

import re
from dataclasses import dataclass, field

from unidiff.patch import PatchSet

SKIP_SUFFIXES = (".lock", ".min.js", ".map", ".svg", ".png", ".jpg", ".gif", ".ico", ".po", ".mo", ".pdf")
REVIEWABLE_SUFFIXES = (".py",)  # extend when you add languages
MAX_PART_LINES = 400  # what one model call sees; longer files are split into parts, never cut off
MAX_PART_CHARS = 24_000  # ~8k tokens: leaves room for context and the answer in a 16k window
MAX_LINE_CHARS = 1_000  # an embedded data blob must not push the real code out of the context window
_BLOCK_START = re.compile(r"^(\s*)(?:@|(?:async\s+)?def\s|class\s)")
NUMBERED_ROW = re.compile(r"^ *(\d+) ([+ ]) (.*)$", re.S)


@dataclass
class FileDiff:
    path: str
    is_test: bool
    added_lines: dict[int, str] = field(default_factory=dict)  # new line no -> text
    rendered: str = ""  # annotated hunks shown to the model
    removed_count: int = 0

    @property
    def reviewable(self) -> bool:
        return self.path.endswith(REVIEWABLE_SUFFIXES) and bool(self.added_lines)


def _clip(text: str) -> str:
    return text if len(text) <= MAX_LINE_CHARS else text[:MAX_LINE_CHARS] + f" ... [{len(text) - MAX_LINE_CHARS} more characters]"


def is_test_path(path: str) -> bool:
    p = "/" + path.lower()
    name = p.rsplit("/", 1)[-1]
    return "/tests/" in p or "/test/" in p or name.startswith("test_") or name.endswith("_test.py") or name == "conftest.py"


def _block_indent(row: str) -> int | None:
    """Indent of the def/class/decorator a rendered row starts, or None if it doesn't start one."""
    m = NUMBERED_ROW.match(row)
    b = _BLOCK_START.match(m.group(3)) if m else None
    return len(b.group(1)) if b else None


def split_file(fd: FileDiff, max_lines: int = MAX_PART_LINES, max_chars: int = MAX_PART_CHARS) -> list[FileDiff]:
    """Split a long file into parts that each fit one model call, so every added line is reviewed.

    Cuts at the outermost def/class boundary in the second half of a part when there is one (a function split
    over two calls is much harder to judge), otherwise at the limit. Parts keep the real line numbers."""
    rows = fd.rendered.split("\n")
    parts: list[FileDiff] = []
    start = 0
    enclosing: list[tuple[int, str]] = []  # (indent, "class Foo:") blocks open at `start`
    while start < len(rows):
        end = size = 0
        for end in range(start, min(len(rows), start + max_lines)):
            size += len(rows[end]) + 1
            if size > max_chars and end > start:
                break
        else:
            end += 1
        if end < len(rows):
            half = start + (end - start) // 2
            cuts = [(i, 0 if rows[i].startswith("@@") else _block_indent(rows[i])) for i in range(half + 1, end + 1)]
            # The outermost boundary wins, then the latest one. A decorated def is cut before its decorator.
            starts = [(indent, -i) for i, indent in cuts if indent is not None and not re.match(r"^ *\d+ [+ ] \s*@", rows[i - 1])]
            if starts:
                end = -min(starts)[1]
        chunk = rows[start:end]
        numbers = {int(m.group(1)) for r in chunk if (m := NUMBERED_ROW.match(r)) and m.group(2) == "+"}
        header = ""
        if start and not chunk[0].startswith("@@"):
            first = _block_indent(chunk[0])
            inside = [text for indent, text in enclosing if first is None or indent < first]
            header = "@@ part of a longer file" + (f", inside: {' > '.join(inside)}" if inside else "") + " @@\n"
        parts.append(
            FileDiff(fd.path, fd.is_test, {n: t for n, t in fd.added_lines.items() if n in numbers}, header + "\n".join(chunk))
        )
        for r in chunk:
            indent = _block_indent(r)
            if r.startswith("@@"):
                enclosing = []
            elif indent is not None:
                text = NUMBERED_ROW.match(r).group(3).strip()  # pyright: ignore[reportOptionalMemberAccess]
                enclosing = [e for e in enclosing if e[0] < indent]
                if not text.startswith("@"):
                    enclosing.append((indent, text))
        start = end
    return [p for p in parts if p.added_lines] or [fd]


def parse_diff(diff_text: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    for pf in PatchSet(diff_text):
        if pf.is_removed_file or pf.is_binary_file or pf.path.endswith(SKIP_SUFFIXES):
            continue
        fd = FileDiff(path=pf.path, is_test=is_test_path(pf.path))
        out: list[str] = []
        for hunk in pf:
            out.append(
                f"@@ -{hunk.source_start},{hunk.source_length} +{hunk.target_start},{hunk.target_length} @@ {hunk.section_header}".rstrip()
            )
            for line in hunk:
                text = line.value.rstrip("\n")
                if line.is_added and line.target_line_no is not None:
                    fd.added_lines[line.target_line_no] = text
                    out.append(f"{line.target_line_no:>5} + {_clip(text)}")
                elif line.is_removed:
                    fd.removed_count += 1
                    out.append(f"      - {_clip(text)}")
                elif line.target_line_no is not None:  # None: the "\\ No newline at end of file" marker
                    out.append(f"{line.target_line_no:>5}   {_clip(text)}")
        fd.rendered = "\n".join(out)
        files.append(fd)
    return files
