"""py2verilog: compile the logic of a Python script into synthesizable Verilog.

The hardware vocabulary (``UInt``, ``module``, ``Module``, ``comb``, ``seq``...) is
re-exported here so scripts can ``from py2verilog import *``.
"""

__version__ = "0.1.0"

from .hdl import (
    AsyncReset,
    Bool,
    Clock,
    Input,
    Mem,
    Module,
    Output,
    Reg,
    Reset,
    SInt,
    UInt,
    Wire,
    cat,
    clog2,
    comb,
    module,
    reduce_and,
    reduce_or,
    reduce_xor,
    rep,
    seq,
)

__all__ = [
    "AsyncReset",
    "Bool",
    "Clock",
    "Input",
    "Mem",
    "Module",
    "Output",
    "Reg",
    "Reset",
    "SInt",
    "UInt",
    "Wire",
    "__version__",
    "cat",
    "clog2",
    "comb",
    "module",
    "reduce_and",
    "reduce_or",
    "reduce_xor",
    "rep",
    "seq",
]
