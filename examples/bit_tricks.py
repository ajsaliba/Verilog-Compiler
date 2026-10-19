"""Loops are unrolled at compile time; helper functions become Verilog functions."""

from py2verilog import UInt, cat, module


def parity(x: UInt[8]) -> bool:
    """A helper function (no decorator): compiled to a Verilog `function`."""
    p = 0
    for i in range(8):
        p ^= x[i]
    return p


@module
def popcount(x: UInt[8]) -> UInt[4]:
    """Count the set bits: `count` widens on every iteration, like a Python int."""
    count = 0
    for i in range(8):
        count = count + x[i]
    return count


@module
def priority_encoder(req: UInt[8]) -> {"index": UInt[3], "valid": bool}:
    """Index of the highest set bit; the last matching iteration wins."""
    index: UInt[3] = 0
    for i in range(8):
        if req[i]:
            index = i
    return index, req != 0


@module
def bit_reverse(x: UInt[8]) -> {"rev": UInt[8], "par": bool}:
    """Reverse the bit order by setting bits one at a time."""
    rev: UInt[8] = 0
    for i in range(8):
        rev[7 - i] = x[i]
    return rev, parity(x)


@module
def gray_code(b: UInt[8]) -> {"gray": UInt[8], "back": UInt[8]}:
    """Binary -> Gray code and back again (the decode loop runs from the MSB down)."""
    gray = b ^ (b >> 1)
    back: UInt[8] = 0
    back[7] = gray[7]
    for i in reversed(range(7)):
        back[i] = back[i + 1] ^ gray[i]
    return gray, cat(back[4:8], back[0:4])
