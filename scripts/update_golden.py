"""Regenerate the golden Verilog snapshots in tests/golden from the examples.

Run after an intentional change to code generation, then review the diff:

    python scripts/update_golden.py
    git diff tests/golden
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from py2verilog.compiler import compile_file  # noqa: E402


def main() -> int:
    golden = ROOT / "tests" / "golden"
    golden.mkdir(parents=True, exist_ok=True)
    sources = sorted((ROOT / "examples").glob("*.py")) + sorted(
        (ROOT / "tests" / "fixtures").glob("*.py")
    )
    for src in sources:
        result = compile_file(src)
        out = golden / f"{src.stem}.v"
        old = out.read_text(encoding="utf-8") if out.exists() else None
        if old != result.verilog:
            out.write_text(result.verilog, encoding="utf-8", newline="\n")
            print(f"updated {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
