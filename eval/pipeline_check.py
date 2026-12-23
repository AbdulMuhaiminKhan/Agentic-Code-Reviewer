"""Checks of the deterministic parts of the pipeline on the backtest cases. No model needed, about a minute.

coverage   Review each vulnerable file as a whole: is every line the fix later changed shown to an agent?
grounding  Re-ground every labelled finding (real model quotes), then try quotes of code that isn't there.

python -m eval.pipeline_check          # needs the clones and case files from the README's "Reproduce" section
"""

import csv
import json

from acr.aggregate import ground
from acr.diff_parser import FileDiff, parse_diff, split_file
from acr.schemas import Finding
from acr.tools import RepoContext
from eval.snapshot import build_case_diff, synthetic_added_diff

SETS = {
    "django": ("data/cases.jsonl", "eval/labels/django_test.csv"),
    "apps": ("data/cases_apps.jsonl", "eval/labels/apps_test.csv"),
}
INVENTED = [
    "os.system(user_command)",
    'cursor.execute("SELECT * FROM t WHERE id=" + uid)',
    "subprocess.run(cmd, shell=True)",
    'eval(request.args["x"])',
    "return pickle.loads(blob)",
    "if password == stored_password:",
]


def shown_lines(fd: FileDiff) -> set[int]:
    rows = [row for part in split_file(fd) for row in part.rendered.splitlines()]
    return {int(row[:5]) for row in rows if row[:5].strip().isdigit()}


def hidden(case: dict) -> tuple[bool, bool]:
    """(no changed range was shown at all, at least one range was not shown)"""
    seen: list[bool] = []
    repo = RepoContext(case["clone"], f"{case['fix_sha']}^")
    for path, ranges in case["vuln_ranges"].items():
        source = repo.file_text(path)
        if source:
            for fd in parse_diff(synthetic_added_diff(path, source, [(1, len(source.splitlines()))])):
                shown = shown_lines(fd)
                seen += [any(n in shown for n in range(a, b + 1)) for a, b in ranges]
    return not any(seen), not all(seen)


def finding(row: dict, evidence: str) -> Finding:
    return Finding(category=row["category"], line=int(row["line"]), severity="low", title=row["title"], evidence=evidence,
                   explanation="", suggestion="", confidence=1.0, file=row["file"])  # fmt: skip


def main() -> None:
    kept = total = real_kept = real = accepted = probes = 0
    for name, (cases_path, labels_path) in SETS.items():
        with open(cases_path, encoding="utf-8") as fh:
            cases = {c["id"]: c for c in map(json.loads, fh)}
        with open(labels_path, encoding="utf-8", newline="") as fh:
            labels = list(csv.DictReader(fh))
        ids, rows = {r["case_id"] for r in labels}, [r for r in labels if r["evidence"]]
        flags = [hidden(cases[i]) for i in sorted(ids)]
        print(f"{name}: {len(ids)} cases, never shown {sum(a for a, _ in flags)}, partly hidden {sum(b for _, b in flags)}")
        views: dict[tuple[str, str], dict[str, FileDiff]] = {}
        for r in rows:
            k = (r["case_id"], r["version"])
            if k not in views:
                diff = build_case_diff(cases[k[0]]["clone"], cases[k[0]], k[1])[0]
                views[k] = {fd.path: fd for fd in parse_diff(diff)}
            if fd := views[k].get(r["file"]):
                ok = ground(finding(r, r["evidence"]), fd) is not None
                total, kept = total + 1, kept + ok
                if r["human"] == "yes" and r["version"] == "vulnerable":
                    real, real_kept = real + 1, real_kept + ok
        for files in views.values():
            for fd in files.values():
                code = "\n".join(fd.added_lines.values())
                for quote in INVENTED:
                    if quote not in code:
                        row = {"category": "security", "line": 1, "title": "t", "file": fd.path}
                        probes, accepted = probes + 1, accepted + (ground(finding(row, quote), fd) is not None)
    print(f"model quotes still grounded: {kept}/{total}; real catches kept: {real_kept}/{real}")
    print(f"invented quotes accepted: {accepted}/{probes}")


if __name__ == "__main__":
    main()
