"""Differential tests: the generated Verilog, simulated by Icarus, must match the IR simulator."""

import pytest

from py2verilog.compiler import compile_file
from py2verilog.verify import random_vectors, verify

from conftest import EXAMPLES, FIXTURES, requires_iverilog

SOURCES = sorted(EXAMPLES.glob("*.py")) + sorted(FIXTURES.glob("*.py"))
CASES = [(src, m.name) for src in SOURCES for m in compile_file(src).design.modules]

pytestmark = [pytest.mark.iverilog, requires_iverilog]


@pytest.mark.parametrize(("src", "top"), CASES, ids=[f"{s.stem}-{t}" for s, t in CASES])
def test_matches_reference_model(src, top):
    result = compile_file(src)
    r = verify(result.design, result.verilog, top, cycles=300, seed=7)
    if r.skipped:  # an extern (vendor primitive) without a simulation model
        pytest.skip(r.skipped)
    assert r.ok, "\n".join(r.mismatches[:10]) or r.log


def test_random_vectors_hold_reset_then_release():
    design = compile_file(EXAMPLES / "counter.py").design
    vecs = random_vectors(design.module("Counter"), 50, seed=1)
    assert vecs[0]["rst"] == 1 and vecs[1]["rst"] == 1
    assert any(v["rst"] == 0 for v in vecs[2:])
