from __future__ import annotations

import textwrap
from pathlib import Path

import pytest

from py2verilog.compiler import CompileResult, compile_file, compile_source
from py2verilog.sim import Simulator
from py2verilog.verify import iverilog_available

ROOT = Path(__file__).resolve().parent.parent
EXAMPLES = ROOT / "examples"
FIXTURES = Path(__file__).resolve().parent / "fixtures"
GOLDEN = Path(__file__).resolve().parent / "golden"

HEADER = "from py2verilog import *\nfrom enum import IntEnum\n"


def compile_snippet(src: str, top: str | None = None) -> CompileResult:
    return compile_source(HEADER + textwrap.dedent(src), "snippet.py", top=top)


def sim_of(src: str, top: str | None = None) -> Simulator:
    result = compile_snippet(src, top)
    return Simulator(result.design, top)


def example(name: str, top: str | None = None) -> CompileResult:
    return compile_file(EXAMPLES / f"{name}.py", top=top)


requires_iverilog = pytest.mark.skipif(
    not iverilog_available(), reason="Icarus Verilog not installed"
)


@pytest.fixture
def snippet():
    return compile_snippet
