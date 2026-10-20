"""Typing rules and value semantics of IR operations.

Both the frontend (when it builds typed IR) and the simulator (when it evaluates
IR) use this module, so a compiled design and its Python-side simulation agree
by construction. The Verilog backend must reproduce these semantics.

Result widths are chosen so that ordinary arithmetic does not lose information
(``a + b`` grows by one bit, ``a * b`` doubles), mirroring Python integers.
Assigning to a narrower signal truncates, like hardware.
"""

from __future__ import annotations

from . import ir
from .hwtypes import BOOL, HWType, as_signed, const_type, signed_bits, wrap

VAR_SHIFT_LIMIT = 64  # max growth of `x << y` for a dynamic shift amount


# ---------------------------------------------------------------- evaluation


def trunc_div(a: int, b: int) -> int:
    """Division rounding toward zero (Verilog semantics)."""
    if b == 0:
        return 0
    q = abs(a) // abs(b)
    return q if (a >= 0) == (b >= 0) else -q


def trunc_mod(a: int, b: int) -> int:
    """Remainder with the sign of the dividend (Verilog semantics)."""
    if b == 0:
        return 0
    return a - b * trunc_div(a, b)


def eval_binop(op: str, a: int, b: int, t: HWType) -> int:
    if op == "+":
        r = a + b
    elif op == "-":
        r = a - b
    elif op == "*":
        r = a * b
    elif op == "/":
        r = trunc_div(a, b)
    elif op == "%":
        r = trunc_mod(a, b)
    elif op == "&":
        r = a & b
    elif op == "|":
        r = a | b
    elif op == "^":
        r = a ^ b
    elif op == "<<":
        r = a << b if b < 4096 else 0
    elif op == ">>":
        r = a >> b
    else:  # pragma: no cover - guarded by the frontend
        raise ValueError(op)
    return wrap(r, t)


def eval_compare(op: str, a: int, b: int) -> int:
    return int(
        {
            "==": a == b,
            "!=": a != b,
            "<": a < b,
            "<=": a <= b,
            ">": a > b,
            ">=": a >= b,
        }[op]
    )


def eval_unary(op: str, a: int, src: HWType, t: HWType) -> int:
    if op == "~":
        return wrap(~a, t)
    if op == "-":
        return wrap(-a, t)
    if op == "not":
        return int(a == 0)
    bits = a & ((1 << src.width) - 1)
    if op == "red_or":
        return int(bits != 0)
    if op == "red_and":
        return int(bits == (1 << src.width) - 1)
    if op == "red_xor":
        return bin(bits).count("1") & 1
    raise ValueError(op)  # pragma: no cover


# --------------------------------------------------------------- type rules


def to_signed(e: ir.Expr) -> ir.Expr:
    """Reinterpret an operand as signed without changing its value."""
    if e.type.signed:
        return e
    if isinstance(e, ir.Const):
        return ir.Const(HWType(signed_bits(e.value), True), e.value)
    return ir.Cast(as_signed(e.type), e)


def unify(a: ir.Expr, b: ir.Expr) -> tuple[ir.Expr, ir.Expr]:
    """Make two operands agree on signedness (Verilog would silently go unsigned)."""
    if a.type.signed == b.type.signed:
        return a, b
    return to_signed(a), to_signed(b)


def binop_type(op: str, a: HWType, b: HWType, b_const: int | None = None) -> HWType:
    s = a.signed
    if op in ("+", "-"):
        return HWType(max(a.width, b.width) + 1, s)
    if op == "*":
        return HWType(a.width + b.width, s)
    # Division results are as wide as the wider operand (plus one bit for the signed
    # -MIN / -1 overflow): Verilog never computes them narrower than this.
    if op == "/":
        return HWType(max(a.width, b.width) + (1 if s else 0), s)
    if op == "%":
        return HWType(max(a.width, b.width), s)
    if op in ("&", "|", "^"):
        return HWType(max(a.width, b.width), s)
    if op == "<<":
        if b_const is not None:
            return HWType(a.width + b_const, s)
        return HWType(a.width + min((1 << b.width) - 1, VAR_SHIFT_LIMIT), s)
    if op == ">>":
        return HWType(a.width, s)
    raise ValueError(op)  # pragma: no cover


def fold(value: int) -> ir.Const:
    return ir.Const(const_type(value), value)


def binop(op: str, a: ir.Expr, b: ir.Expr) -> ir.Expr:
    if isinstance(a, ir.Const) and isinstance(b, ir.Const):
        return fold(_python_binop(op, a.value, b.value))
    if op in ("<<", ">>"):
        # The shift amount never changes the signedness of the result.
        if b.type.signed:
            b = ir.Cast(HWType(b.type.width, False), b) if not isinstance(b, ir.Const) else b
        k = b.value if isinstance(b, ir.Const) else None
        if k is not None and k < 0:
            raise ValueError("negative shift amount")
        return ir.BinOp(binop_type(op, a.type, b.type, k), op, a, b)
    a, b = unify(a, b)
    return ir.BinOp(binop_type(op, a.type, b.type), op, a, b)


def _python_binop(op: str, a: int, b: int) -> int:
    if op == "/":
        if b == 0:
            raise ZeroDivisionError("division by zero in a constant expression")
        return a // b
    if op == "%":
        if b == 0:
            raise ZeroDivisionError("modulo by zero in a constant expression")
        return a % b
    if op in ("<<", ">>") and b < 0:
        raise ValueError("negative shift amount")
    return {
        "+": a + b,
        "-": a - b,
        "*": a * b,
        "&": a & b,
        "|": a | b,
        "^": a ^ b,
        "<<": a << b if op == "<<" else 0,
        ">>": a >> b if op == ">>" else 0,
    }[op]


def compare(op: str, a: ir.Expr, b: ir.Expr) -> ir.Expr:
    if isinstance(a, ir.Const) and isinstance(b, ir.Const):
        return ir.Const(BOOL, eval_compare(op, a.value, b.value))
    a, b = unify(a, b)
    return ir.Compare(BOOL, op, a, b)


def logic(op: str, a: ir.Expr, b: ir.Expr) -> ir.Expr:
    if isinstance(a, ir.Const) and isinstance(b, ir.Const):
        v = (a.value != 0 and b.value != 0) if op == "and" else (a.value != 0 or b.value != 0)
        return ir.Const(BOOL, int(v))
    return ir.Logic(BOOL, op, a, b)


def unary(op: str, a: ir.Expr) -> ir.Expr:
    if isinstance(a, ir.Const):
        if op == "~":
            return fold(~a.value)
        if op == "-":
            return fold(-a.value)
        if op == "not":
            return ir.Const(BOOL, int(a.value == 0))
    if op == "~":
        return ir.Unary(a.type.plain(), "~", a)
    if op == "-":
        if a.type.signed:
            return ir.Unary(HWType(a.type.width + 1, True), "-", a)
        return ir.Unary(as_signed(a.type), "-", ir.Cast(as_signed(a.type), a))
    if op in ("not", "red_or", "red_and", "red_xor"):
        if isinstance(a, ir.Const):
            return ir.Const(BOOL, eval_unary(op, a.value, a.type, BOOL))
        return ir.Unary(BOOL, op, a)
    raise ValueError(op)  # pragma: no cover


def mux(cond: ir.Expr, a: ir.Expr, b: ir.Expr) -> ir.Expr:
    if isinstance(cond, ir.Const):
        return a if cond.value else b
    a, b = unify(a, b)
    t = HWType(max(a.type.width, b.type.width), a.type.signed)
    if a.type.enum and a.type.enum == b.type.enum and a.type.width == b.type.width:
        t = a.type
    return ir.Mux(t, cond, a, b)


def cast(a: ir.Expr, t: HWType) -> ir.Expr:
    if a.type == t:
        return a
    if isinstance(a, ir.Const):
        return ir.Const(t, wrap(a.value, t), name=a.name if a.type.plain() == t.plain() else None)
    if a.type.plain() == t.plain():
        # Only enum decoration differs: no hardware conversion is needed.
        return ir.Cast(t, a)
    return ir.Cast(t, a)


def slice_(base: ir.Expr, hi: int, lo: int) -> ir.Expr:
    t = HWType(hi - lo + 1)
    if isinstance(base, ir.Const):
        return ir.Const(t, (base.value >> lo) & ((1 << (hi - lo + 1)) - 1))
    if isinstance(base, ir.Slice):  # x[a:b][c:d] selects bits of x directly
        return slice_(base.base, base.lo + hi, base.lo + lo)
    if lo == 0 and hi == base.type.width - 1 and not base.type.signed:
        return base if not base.type.enum else ir.Cast(base.type.plain(), base)
    return ir.Slice(t, base, hi, lo)


def index(base: ir.Expr, idx: ir.Expr) -> ir.Expr:
    if isinstance(base, ir.Const) and isinstance(idx, ir.Const):
        return ir.Const(BOOL, (base.value >> idx.value) & 1)
    if isinstance(base, ir.Slice) and isinstance(idx, ir.Const):  # x[a:b][i] is a bit of x
        return index(base.base, fold(base.lo + idx.value))
    if base.type.width == 1 and isinstance(idx, ir.Const) and not base.type.signed:
        return base
    if idx.type.signed and not isinstance(idx, ir.Const):
        idx = ir.Cast(HWType(idx.type.width), idx)
    return ir.Index(BOOL, base, idx)


def concat(parts: list[ir.Expr]) -> ir.Expr:
    width = sum(p.type.width for p in parts)
    if all(isinstance(p, ir.Const) for p in parts):
        v = 0
        for p in parts:
            assert isinstance(p, ir.Const)
            v = (v << p.type.width) | (p.value & ((1 << p.type.width) - 1))
        return ir.Const(HWType(width), v)
    if len(parts) == 1 and not parts[0].type.signed and not parts[0].type.enum:
        return parts[0]
    return ir.Concat(HWType(width), tuple(parts))


def repeat(count: int, part: ir.Expr) -> ir.Expr:
    if count == 1:
        return concat([part])
    return ir.Repeat(HWType(part.type.width * count), count, part)


def truthy(e: ir.Expr) -> ir.Expr:
    """A 1-bit condition: ``x != 0`` for multi-bit values."""
    if e.type.width == 1 and not e.type.signed:
        return e
    return compare("!=", e, ir.Const(const_type(0), 0))
