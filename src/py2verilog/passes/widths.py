"""How Verilog sizes the expressions the backend prints.

``natural_width(e)`` is the self-determined width Verilog gives the text emitted
for ``e`` (before any widening the backend adds). The frontend guarantees
``natural_width(e) <= e.type.width`` for every expression.

An operation is *exact* if evaluating it at any width at least as large as its
semantic width yields the (sign/zero) extension of its semantic value. Only
unsigned subtraction, unsigned bitwise NOT and capped dynamic left shifts are not.
"""

from __future__ import annotations

from .. import ir
from ..semantics import VAR_SHIFT_LIMIT


def natural_width(e: ir.Expr) -> int:
    if isinstance(e, ir.BinOp):
        if e.op in ("<<", ">>"):
            return natural_width(e.a)
        return max(natural_width(e.a), natural_width(e.b))
    if isinstance(e, ir.Unary):
        if e.op in ("~", "-"):
            return natural_width(e.a)
        return 1
    if isinstance(e, ir.Compare | ir.Logic | ir.Index):
        return 1
    if isinstance(e, ir.Mux):
        return max(natural_width(e.a), natural_width(e.b))
    if isinstance(e, ir.Ref):
        return e.sig.htype.width
    # Const, Slice, MemRead, Concat, Repeat, Cast and Call are emitted at their exact width.
    return e.type.width


def is_exact(e: ir.Expr) -> bool:
    if isinstance(e, ir.BinOp):
        if e.op == "-":
            return e.type.signed
        if e.op == "<<" and not isinstance(e.b, ir.Const):
            growth = (1 << e.b.type.width) - 1
            return growth <= VAR_SHIFT_LIMIT
        return True
    if isinstance(e, ir.Unary) and e.op == "~":
        return e.type.signed
    return True
