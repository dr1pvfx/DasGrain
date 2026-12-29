"""Install the packaged analysis libraries for the current macOS user only."""

import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path


def main():
    if sys.platform != "darwin" or platform.machine() != "arm64":
        raise SystemExit("These binaries require Apple silicon macOS.")
    source = Path(__file__).resolve().parent / "bin"
    folder = Path.home() / "Library/Application Support/BDE/DasGrain/3"
    files = sorted(source.glob("BDEGrainAnalyze3_*.dylib"))
    if not files:
        raise SystemExit(
            "No builds in native/bin. Use the complete package or build locally."
        )
    for binary in files:
        subprocess.run(
            ["/usr/bin/codesign", "--verify", "--strict", str(binary)], check=True
        )
    folder.mkdir(mode=0o755, parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=folder) as temp:
        for binary in files:
            dest = folder / binary.name
            if dest.exists() and dest.read_bytes() == binary.read_bytes():
                print("Already installed", dest)
                continue
            staged = Path(temp) / binary.name
            shutil.copy2(binary, staged)
            os.replace(staged, dest)
            print("Installed", dest)


if __name__ == "__main__":
    main()
