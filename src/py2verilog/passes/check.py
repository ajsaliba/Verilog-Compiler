"""Structural checks on a lowered design: every net has exactly one driver.

Tristate drivers (``tristate(value, enable)``) may only drive an ``inout`` pad as a
whole, and each pad has at most one driver: this module or one submodule instance.
"""

from __future__ import annotations

from .. import ir
from ..errors import CompileError, Diagnostics


def _assigned(stmts: list[ir.Stmt]) -> set[ir.Signal]:
    return {ir.target_signal(s.target) for s in ir.walk_stmts(stmts) if isinstance(s, ir.Assign)}


def drivers(m: ir.Module) -> dict[ir.Signal, list[str]]:
    """Signal -> descriptions of the items that drive it."""
    out: dict[ir.Signal, list[str]] = {}

    def add(sig: ir.Signal, what: str) -> None:
        out.setdefault(sig, []).append(what)

    for item in m.items:
        if isinstance(item, ir.ContAssign):
            add(item.target, "a continuous assignment")
        elif isinstance(item, ir.AlwaysComb):
            for sig in _assigned(item.body):
                add(sig, f"@comb logic '{item.label}'")
        elif isinstance(item, ir.AlwaysFF):
            for sig in _assigned(item.body) | _assigned(item.reset_body):
                add(sig, f"@seq logic '{item.label}'")
        elif isinstance(item, ir.Instance):
            for port in item.module.outputs:
                add(item.output_signal(port.name), f"instance '{item.name}'")
            for port in item.module.inouts:
                pad = item.conns[port.name]
                assert isinstance(pad, ir.Ref)
                add(pad.sig, f"instance '{item.name}'")
    return out


def _tristates_ok(m: ir.Module, diag: Diagnostics) -> None:
    def bad(loc: ir.SourceLoc | None) -> CompileError:
        return diag.attach_source(
            CompileError(
                "tristate() can only drive a whole InOut pad from @comb logic, outside if/match",
                loc,
                hint="assign `self.pad = tristate(value, enable)` unconditionally and put the "
                "condition in `enable`",
            )
        )

    def scan(e: ir.Expr, loc: ir.SourceLoc | None) -> None:
        if any(isinstance(n, ir.Tristate) for n in ir.walk_expr(e)):
            raise bad(loc)

    for item in m.items:
        if isinstance(item, ir.ContAssign):
            v = item.value
            if isinstance(v, ir.Tristate):
                if item.target.kind is not ir.SigKind.INOUT:
                    raise bad(item.loc)
                scan(v.value, item.loc)
                scan(v.enable, item.loc)
            else:
                scan(v, item.loc)
        elif isinstance(item, ir.AlwaysComb | ir.AlwaysFF):
            for body in (item.body, getattr(item, "reset_body", [])):
                for st in ir.walk_stmts(body):
                    for e in ir.stmt_exprs(st):
                        scan(e, st.loc or item.loc)
        elif isinstance(item, ir.Instance):
            for e in item.conns.values():
                scan(e, item.loc)


def check_module(m: ir.Module, diag: Diagnostics) -> None:
    if m.extern and not m.has_model:
        return  # a black box: its ports are driven by the real (vendor) implementation
    _tristates_ok(m, diag)
    drv = drivers(m)
    for sig, who in drv.items():
        if sig.kind is ir.SigKind.INPUT:
            raise diag.attach_source(
                CompileError(f"input '{sig.name}' of module '{m.name}' is assigned", sig.loc)
            )
        if len(who) > 1:
            raise diag.attach_source(
                CompileError(
                    f"'{sig.name}' in module '{m.name}' is driven from more than one place "
                    f"({', '.join(sorted(set(who)))})",
                    sig.loc,
                    hint="drive each signal (or InOut pad) from a single @comb method, @seq "
                    "method, assignment or submodule",
                )
            )
    for port in m.outputs:
        if port not in drv:
            raise diag.attach_source(
                CompileError(
                    f"output '{port.name}' of module '{m.name}' is never driven", port.loc or m.loc
                )
            )
    for sig in m.signals:
        if sig.kind is ir.SigKind.WIRE and not sig.procedural and sig not in drv:
            diag.warn(f"'{sig.name}' in module '{m.name}' is never driven (it reads as 0)")


def check(design: ir.Design, diag: Diagnostics) -> None:
    for m in design.modules:
        check_module(m, diag)
