"""The scanner on the project page (docs/scanner.zip) must be the one in acr/."""

import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_page_runs_the_current_scanner():
    with zipfile.ZipFile(ROOT / "docs/scanner.zip") as z:
        for path in ["acr/diff_parser.py", "acr/scanner.py", "acr/tools.py"]:
            assert z.read(path).decode() == (ROOT / path).read_text(encoding="utf-8"), f"run examples/build_scanner.py: {path} changed"
        assert z.read("scan.py").decode() == (ROOT / "docs/scan.py").read_text(encoding="utf-8")
