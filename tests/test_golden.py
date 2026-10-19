"""Snapshot tests: generated Verilog for every example must match tests/golden/*.v.

After an intentional codegen change run ``python scripts/update_golden.py`` and
review the diff.
"""

import pytest

from py2verilog.compiler import compile_file

from conftest import EXAMPLES, FIXTURES, GOLDEN

SOURCES = sorted(EXAMPLES.glob("*.py")) + sorted(FIXTURES.glob("*.py"))


@pytest.mark.parametrize("src", SOURCES, ids=lambda p: p.stem)
def test_golden(src):
    golden = GOLDEN / f"{src.stem}.v"
    assert golden.exists(), f"missing {golden.name}; run scripts/update_golden.py"
    expected = golden.read_text(encoding="utf-8")
    actual = compile_file(src).verilog
    assert actual == expected, (
        f"{src.name} output changed; run scripts/update_golden.py and review the diff"
    )
