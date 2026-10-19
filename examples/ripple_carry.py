"""Hierarchy: calling a @module from another module instantiates it."""

from py2verilog import UInt, module

N = 4


@module
def full_adder(a: bool, b: bool, cin: bool) -> {"s": bool, "cout": bool}:
    s = a ^ b ^ cin
    cout = (a & b) | (cin & (a ^ b))
    return s, cout


@module
def ripple_carry_adder(a: UInt[N], b: UInt[N], cin: bool) -> {"sum": UInt[N], "cout": bool}:
    """N full adders chained through their carries (the loop is unrolled)."""
    total: UInt[N] = 0
    carry = cin
    for i in range(N):
        bit, carry = full_adder(a[i], b[i], carry)
        total[i] = bit
    return total, carry
