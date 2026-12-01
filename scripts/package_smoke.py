"""Install the built wheel in a clean environment and import the public package."""

import argparse
import os
import subprocess
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DIST = ROOT / "dist"
PROBE = """
import importlib.resources as resources

import ddf.application
import ddf.domain
import ddf.ratelimit

for package, name in (
    ("ddf.ratelimit.redis", "scripts/token_bucket.lua"),
    ("ddf.infra.limits.concurrency.redis", "scripts/acquire.lua"),
):
    path = resources.files(package).joinpath(*name.split("/"))
    if not path.is_file():
        raise SystemExit(f"missing package data: {package}/{name}")

print("package smoke ok")
"""


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "wheel", nargs="?", type=Path, help="wheel to verify (defaults to the most recent in dist)"
    )
    wheel = parser.parse_args().wheel
    if wheel is None:
        wheels = list(DIST.glob("*.whl"))
        if not wheels:
            raise SystemExit(f"no wheel found in {DIST}; run uv build first")
        wheel = max(wheels, key=lambda path: path.stat().st_mtime)
    wheel = wheel.resolve(strict=True)
    with tempfile.TemporaryDirectory() as tmp:
        venv = Path(tmp) / "venv"
        subprocess.run(["uv", "venv", "--python", "3.14", str(venv)], check=True)
        python = venv / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        subprocess.run(["uv", "pip", "install", "--python", str(python), str(wheel)], check=True)
        completed = subprocess.run([str(python), "-I", "-c", PROBE], cwd=tmp, check=False)
        if completed.returncode != 0:
            raise SystemExit(completed.returncode)


if __name__ == "__main__":
    sys.exit(main())
