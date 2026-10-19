"""Make the IR printable as Verilog-2005.

Verilog cannot part-select an arbitrary expression (``(a + b)[3:0]``), so the
base of every bit/part select and every truncating cast is hoisted into a
temporary signal when it is not already a plain signal reference.
"""

from __future__ import annotations

from collections.abc import Callable

from .. import ir
from ..hwtypes import HWType
from .subst import map_expr

Hoist = Callable[[ir.Expr], ir.Expr]


def _needs_temp(e: ir.Expr) -> ir.Expr | None:
    """The sub-expression of ``e`` that must become a signal, if any."""
    if isinstance(e, ir.Slice | ir.Index) and not isinstance(e.base, ir.Ref):
        return e.base
    if (
        isinstance(e, ir.Cast)
        and e.type.width < e.a.type.width
        and not isinstance(e.a, ir.Ref | ir.Const)
    ):
        return e.a
    return None


def _fix(e: ir.Expr, hoist: Hoist) -> ir.Expr:
    def visit(node: ir.Expr) -> ir.Expr:
        inner = _needs_temp(node)
        if inner is None:
            return node
        ref = hoist(inner)
        if isinstance(node, ir.Slice):
            return ir.Slice(node.type, ref, node.hi, node.lo)
        if isinstance(node, ir.Index):
            return ir.Index(node.type, ref, node.index)
        assert isinstance(node, ir.Cast)
        return ir.Cast(node.type, ref)

    return map_expr(e, visit)


class _Names:
    def __init__(self, used: set[str]) -> None:
        self.used = used
        self.n = 0

    def fresh(self) -> str:
        while True:
            self.n += 1
            name = f"tmp_{self.n}"
            if name not in self.used:
                self.used.add(name)
                return name


def _fix_stmts(stmts: list[ir.Stmt], new_temp: Callable[[HWType], ir.Signal],
               nested_temps: list[ir.Signal], depth: int) -> list[ir.Stmt]:  # fmt: skip
    out: list[ir.Stmt] = []
    for s in stmts:
        pre: list[ir.Stmt] = []

        def hoist(
            e: ir.Expr, pre: list[ir.Stmt] = pre, loc: ir.SourceLoc | None = s.loc
        ) -> ir.Expr:
            t = new_temp(e.type)
            if depth > 0:
                nested_temps.append(t)
            pre.append(ir.Assign(ir.Ref(e.type, t), e, loc=loc))
            return ir.Ref(e.type, t)

        if isinstance(s, ir.Assign):
            s.value = _fix(s.value, hoist)
            if isinstance(s.target, ir.Index):
                s.target = ir.Index(s.target.type, s.target.base, _fix(s.target.index, hoist))
            elif isinstance(s.target, ir.MemRead):
                s.target = ir.MemRead(s.target.type, s.target.mem, _fix(s.target.addr, hoist))
        elif isinstance(s, ir.If):
            s.cond = _fix(s.cond, hoist)
            s.then = _fix_stmts(s.then, new_temp, nested_temps, depth + 1)
            s.else_ = _fix_stmts(s.else_, new_temp, nested_temps, depth + 1)
        elif isinstance(s, ir.Case):
            s.subject = _fix(s.subject, hoist)
            for item in s.items:
                item.body = _fix_stmts(item.body, new_temp, nested_temps, depth + 1)
            if s.default is not None:
                s.default = _fix_stmts(s.default, new_temp, nested_temps, depth + 1)
        out.extend(pre)
        out.append(s)
    return out


def legalize_module(m: ir.Module) -> None:
    used = {s.name for s in m.ports} | {s.name for s in m.signals} | {f.name for f in m.functions}
    names = _Names(used)

    def module_temp(t: HWType, procedural: bool) -> ir.Signal:
        sig = ir.Signal(names.fresh(), t, ir.SigKind.WIRE, procedural=procedural)
        m.signals.append(sig)
        return sig

    items: list[ir.Item] = []
    for item in m.items:
        if isinstance(item, ir.ContAssign):
            pre: list[ir.Item] = []

            def hoist(
                e: ir.Expr, pre: list[ir.Item] = pre, loc: ir.SourceLoc | None = item.loc
            ) -> ir.Expr:
                t = module_temp(e.type, False)
                pre.append(ir.ContAssign(t, e, loc))
                return ir.Ref(e.type, t)

            item.value = _fix(item.value, hoist)
            items.extend(pre)
            items.append(item)
        elif isinstance(item, ir.AlwaysComb | ir.AlwaysFF):
            nested: list[ir.Signal] = []
            item.body = _fix_stmts(item.body, lambda t: module_temp(t, True), nested, 0)
            if isinstance(item, ir.AlwaysComb) and nested:
                # Give temporaries assigned only on some paths a default (no latches).
                defaults: list[ir.Stmt] = [
                    ir.Assign(ir.Ref(t.htype, t), ir.Const(t.htype, 0)) for t in nested
                ]
                item.body = defaults + item.body
            items.append(item)
        else:
            items.append(item)
    m.items = items


def legalize_function(f: ir.Function) -> None:
    used = {f.name} | {a.name for a in f.args} | {s.name for s in f.locals}
    names = _Names(used)

    def temp(t: HWType) -> ir.Signal:
        sig = ir.Signal(names.fresh(), t, ir.SigKind.LOCAL, procedural=True)
        f.locals.append(sig)
        return sig

    f.body = _fix_stmts(f.body, temp, [], 0)


def legalize(design: ir.Design, functions: list[ir.Function]) -> None:
    for f in functions:
        legalize_function(f)
    for m in design.modules:
        legalize_module(m)
