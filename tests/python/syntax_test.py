"""Test suite: PYTHON SYNTAX VALIDATION
Byte-compiles every Python file of the project. A file that does not parse
cannot be imported by any other test, so this suite runs first.

Usage:  python tests\\python\\syntax_test.py
"""
from __future__ import annotations

import py_compile
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "lib"))
from result import TestRecorder, project_root  # noqa: E402


def main() -> int:
    root = project_root()
    t = TestRecorder("python-syntax")
    targets = []
    for sub in ["python-ai", "telegram-bot", "scripts"]:
        folder = root / sub
        if folder.is_dir():
            targets.extend(sorted(folder.glob("*.py")))
    for f in targets:
        try:
            py_compile.compile(str(f), doraise=True)
            t.passed(f"py_compile {f.relative_to(root).as_posix()}")
        except py_compile.PyCompileError as exc:
            t.failed(f"py_compile {f.relative_to(root).as_posix()}", str(exc).splitlines()[0])
    return t.finish()


if __name__ == "__main__":
    sys.exit(main())
