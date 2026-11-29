"""
Exit code 0 when every package in requirements.txt is installed, 1 otherwise (prints what is missing).
Used by run_windows.bat so that pip only runs when something is actually missing.
Only checks that the packages are present, not their exact versions.
"""
import importlib.metadata as metadata
import pathlib
import re
import sys


def missing_packages(requirements_file: pathlib.Path) -> list[str]:
    missing = []
    for line in requirements_file.read_text(encoding="utf-8").splitlines():
        line = line.split("#")[0].strip()
        if not line or line.startswith("-"):
            continue
        name = re.split(r"[<>=!~\[;\s]", line)[0]
        try:
            metadata.version(name)
        except metadata.PackageNotFoundError:
            missing.append(name)
    return missing


if __name__ == "__main__":
    path = pathlib.Path(__file__).resolve().parent / "requirements.txt"
    missing = missing_packages(path)
    if missing:
        print("Missing: " + ", ".join(missing))
        sys.exit(1)
