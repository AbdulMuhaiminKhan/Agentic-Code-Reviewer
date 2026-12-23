"""Write docs/data.js for the demo page: the four pull requests in acr-demo-shop and the
reviews the local model posted on them, both read from GitHub.

    python examples/build_site.py        (needs the GitHub CLI, `gh`)
"""

import json
import re
import subprocess
from pathlib import Path

REPO = "AbdulMuhaiminKhan/acr-demo-shop"
OUT = Path(__file__).resolve().parents[1] / "docs" / "data.js"

# What build_demo_prs.py planted, and the changed lines that count as spotting it.
PLANTED = {
    1: [
        (
            "SQL injection",
            "The search text goes straight into the query, so a visitor can rewrite it.",
            ["shop/db.py:18", "shop/db.py:19"],
        ),
        ("Open redirect", "A link can send someone to a fake site right after they log in.", ["shop/app.py:20"]),
    ],
    2: [
        (
            "Path traversal",
            "A file name like ../../etc/passwd leaves the invoice folder.",
            ["shop/app.py:27", "shop/invoices.py:7", "shop/invoices.py:12"],
        ),
        (
            "Hidden error",
            "Every failure is swallowed, so a missing invoice looks like an empty one.",
            ["shop/invoices.py:14", "shop/invoices.py:15"],
        ),
    ],
    3: [
        ("Command injection", "The upload name becomes part of a shell command.", ["shop/images.py:6", "shop/images.py:7"]),
        (
            "Untested helper",
            "thumbnail_url has a rule about sizes, and no test for it.",
            ["shop/images.py:11", "shop/images.py:12", "shop/images.py:13"],
        ),
    ],
    4: [],
}


def gh(path: str, accept: str = "application/vnd.github+json") -> str:
    return subprocess.run(
        ["gh", "api", path, "-H", f"Accept: {accept}"], check=True, capture_output=True, encoding="utf-8"
    ).stdout


def parse_diff(diff: str) -> list[dict]:
    files: list[dict] = []
    number = 0
    for line in diff.splitlines():
        if line.startswith("+++ b/"):
            files.append({"path": line[6:], "lines": []})
        elif line.startswith("@@"):
            number = int(re.search(r"\+(\d+)", line)[1])  # type: ignore[index]
        elif files and line[:1] in ("+", "-", " ") and not line.startswith("---"):
            files[-1]["lines"].append([line[0], None if line[0] == "-" else number, line[1:]])
            number += line[0] != "-"
    return files


def parse_review(body: str) -> dict:
    findings = [
        {"title": m[1].replace("`", ""), "where": m[2], "text": m[3].strip()}
        for m in re.finditer(
            r"<summary>\S+ <b>(.+?)</b> · <code>(.+?)</code>.*?</summary>\s*```python\n.*?```\s*(.+?)\n\n\*\*Suggested fix",
            body,
            re.S,
        )
    ]
    return {
        "approved": "✅" in body.split("\n")[1],
        "findings": findings,
        "seconds": round(float(re.search(r"· ([\d.]+)s</sub>", body)[1])),  # type: ignore[index]
    }


def main() -> None:
    pulls = []
    for number, planted in PLANTED.items():
        pull = json.loads(gh(f"repos/{REPO}/pulls/{number}"))
        comments = json.loads(gh(f"repos/{REPO}/issues/{number}/comments"))
        body = next(c["body"] for c in comments if "agentic-code-reviewer" in c["body"])
        pulls.append(
            {
                "number": number,
                "title": pull["title"],
                "url": pull["html_url"],
                "files": parse_diff(gh(f"repos/{REPO}/pulls/{number}", "application/vnd.github.diff")),
                "planted": [{"name": n, "why": w, "lines": spots} for n, w, spots in planted],
                "review": parse_review(body),
            }
        )
    OUT.write_text("export default " + json.dumps(pulls, ensure_ascii=False, indent=1) + ";\n", encoding="utf-8")
    print(f"wrote {OUT.name}: " + ", ".join(f"#{p['number']} {len(p['review']['findings'])} findings" for p in pulls))


if __name__ == "__main__":
    main()
