"""Combinational arithmetic: a function decorated with @module becomes a Verilog module.

Parameters become input ports, the return annotation describes the output ports.
"""

from py2verilog import UInt, module

WIDTH = 8


@module
def adder(a: UInt[WIDTH], b: UInt[WIDTH]) -> UInt[WIDTH + 1]:
    """Add two numbers without losing the carry."""
    return a + b


@module
def add_sub(a: UInt[WIDTH], b: UInt[WIDTH], sub: bool) -> {"result": UInt[WIDTH], "carry": bool}:
    """Add or subtract, reporting the carry/borrow bit separately."""
    full = a - b if sub else a + b
    return full[0:WIDTH], full[WIDTH]
