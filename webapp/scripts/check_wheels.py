"""Every locked package installs on the server without surprises: from a ready-made wheel, or from a source package that was looked at.

A server update builds the release with `uv sync`. A package with no wheel for the server's Python is built from source there, which
needs a compiler the server may lack (5.7.1 failed that way on mojimoji). This check finds every package without such a wheel and
fails on any that is not listed below, so a new one is decided before a release, not on the server.

Run from webapp/:  python scripts/check_wheels.py [--python 3.13]   (needs uv and the network; CI runs it)
"""

import argparse
import re
import subprocess
import sys
import tempfile
from pathlib import Path

# Source packages of pure Python or data, which build without a compiler.
PURE_SOURCE = {"http-ece", "unidic-lite"}
# Source packages that need a compiler: the server gets one through missing_base_tools in scripts/ctl/common.sh (g++, python3-dev).
NEEDS_COMPILER = {"mojimoji"}
# glibc of Debian 13; Debian 12's is older but the same wheels serve it (manylinux_2_17 and up are what packages ship)
PLATFORM = "x86_64-manylinux_2_36"


def locked_requirements() -> list[str]:
    out = subprocess.run(["uv", "export", "--frozen", "--no-dev", "--no-hashes", "--no-emit-workspace"],
                         capture_output=True, text=True, check=True).stdout
    return [line for line in out.splitlines() if line and not line.startswith(("#", " ", "-e"))]


def without_wheels(requirements: list[str], python: str) -> list[str]:
    """The packages uv cannot install from wheels alone, found one at a time (uv names the first it meets)."""
    missing: list[str] = []
    with tempfile.TemporaryDirectory() as tmp:
        while True:
            left = [r for r in requirements if r.split("==")[0].split(";")[0].strip().lower() not in missing]
            req = Path(tmp) / "requirements.txt"
            req.write_text("\n".join(left) + "\n")
            done = subprocess.run(["uv", "pip", "install", "--dry-run", "--no-deps", "--only-binary", ":all:", "--python-version", python,
                                   "--python-platform", PLATFORM, "--target", str(Path(tmp) / "target"), "-r", str(req)],
                                  capture_output=True, text=True)
            if done.returncode == 0:
                return missing
            found = re.search(r"Because ([A-Za-z0-9_.-]+)==\S+ has no usable wheels", done.stderr)
            if not found:
                sys.stderr.write(done.stderr)
                raise SystemExit(2)
            missing.append(found.group(1).lower())


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--python", default="3.13")
    args = parser.parse_args()
    missing = without_wheels(locked_requirements(), args.python)
    unknown = sorted(set(missing) - PURE_SOURCE - NEEDS_COMPILER)
    print(f"Python {args.python}: without wheels {', '.join(sorted(missing)) or 'none'}.")
    if unknown:
        print(f"Not looked at yet: {', '.join(unknown)}. A server would build them from source on update. Check whether each "
              "needs a compiler, then list it in PURE_SOURCE or NEEDS_COMPILER (and give the server its tools).", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
