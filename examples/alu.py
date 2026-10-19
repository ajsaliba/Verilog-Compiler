"""An ALU: an IntEnum becomes localparams and `match` becomes a `case` statement."""

from enum import IntEnum

from py2verilog import UInt, module


class Op(IntEnum):
    ADD = 0
    SUB = 1
    AND = 2
    OR = 3
    XOR = 4
    SHL = 5
    SHR = 6
    PASS_B = 7


@module
def alu(op: Op, a: UInt[8], b: UInt[8]) -> {"y": UInt[8], "zero": bool, "carry": bool}:
    """Eight operations selected by `op`; flags describe the result."""
    match op:
        case Op.ADD:
            wide = a + b
        case Op.SUB:
            wide = a - b
        case Op.AND:
            wide = a & b
        case Op.OR:
            wide = a | b
        case Op.XOR:
            wide = a ^ b
        case Op.SHL:
            wide = a << 1
        case Op.SHR:
            wide = a >> 1
        case _:
            wide = b
    y = wide[0:8]
    return y, y == 0, wide[8]
