"""Signed arithmetic, casts and builtins (abs/min/max) mapped to hardware."""

from py2verilog import SInt, UInt, module


@module
def mac(a: SInt[8], b: SInt[8], acc: SInt[16]) -> SInt[17]:
    """Multiply-accumulate on two's complement values."""
    return acc + a * b


@module
def clamp_abs(x: SInt[8], lo: SInt[8], hi: SInt[8]) -> {"clamped": SInt[8], "magnitude": UInt[8]}:
    """Clamp x into [lo, hi] and report |x|."""
    return min(max(x, lo), hi), abs(x)


@module
def mixed(u: UInt[8], s: SInt[8]) -> {"total": SInt[10], "bigger": bool, "low": UInt[4]}:
    """Mixing signed and unsigned operands promotes the unsigned one safely."""
    total = u + s
    return total, u > s, UInt[4](total)
