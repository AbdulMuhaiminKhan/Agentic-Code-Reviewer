"""Pack the scanner and what it needs into docs/scanner.zip, for the "Your own code" tab of the project page.

    python examples/build_scanner.py

Bandit, stevedore, unidiff and PyYAML are taken from PyPI with their licenses. PyYAML is used without its C
extension. Bandit imports `rich` only for a progress bar, so a two-line stand-in replaces that package.
"""

import io
import subprocess
import sys
import tarfile
import tempfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
WHEELS = ["bandit==1.9.4", "stevedore==5.10.0", "unidiff==1.0.1"]
YAML = "pyyaml==6.0.3"
SKIP = ("bandit/formatters/", "bandit/cli/", "stevedore/tests/", "stevedore/example")
FIXED_DATE = (2026, 1, 1, 0, 0, 0)  # the same input gives the same zip


def download(folder: Path) -> None:
    pip = [sys.executable, "-m", "pip", "download", "-q", "--no-deps", "-d", str(folder)]
    subprocess.run([*pip, "--only-binary", ":all:", *WHEELS], check=True)
    subprocess.run([*pip, "--no-binary", "pyyaml", YAML], check=True)


def collect(folder: Path) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for wheel in sorted(folder.glob("*.whl")):
        with zipfile.ZipFile(wheel) as z:
            files |= {n: z.read(n) for n in z.namelist() if not n.endswith("/") and ".data/" not in n and not n.startswith(SKIP)}
    with tarfile.open(next(folder.glob("pyyaml-*.tar.gz"))) as tar:
        for member in tar:
            name = member.name.split("/", 1)[-1]
            if member.isfile() and (name == "LICENSE" or (name.startswith("lib/yaml/") and name.endswith(".py"))):
                files["yaml/LICENSE" if name == "LICENSE" else name.removeprefix("lib/")] = tar.extractfile(member).read()  # pyright: ignore
    files["rich/__init__.py"] = b""
    files["rich/progress.py"] = b"def track(items, **_):\n    return items\n"
    for path in ["__init__.py", "diff_parser.py", "scanner.py", "tools.py"]:
        files[f"acr/{path}"] = (ROOT / "acr" / path).read_bytes()
    files["scan.py"] = (ROOT / "docs/scan.py").read_bytes()
    return files


def main() -> None:
    with tempfile.TemporaryDirectory() as tmp:
        download(Path(tmp))
        files = collect(Path(tmp))
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as z:
        for name in sorted(files):
            info = zipfile.ZipInfo(name, FIXED_DATE)
            info.compress_type = zipfile.ZIP_DEFLATED
            z.writestr(info, files[name])
    (ROOT / "docs/scanner.zip").write_bytes(buffer.getvalue())
    print(f"docs/scanner.zip: {len(files)} files, {len(buffer.getvalue()) // 1024} KB")


if __name__ == "__main__":
    main()
