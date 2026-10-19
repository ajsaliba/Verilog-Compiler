"""Generic IR rewriting: rebuild expressions and replace signals."""

from __future__ import annotations

import dataclasses
from collections.abc import Callable

from .. import ir

ExprFn = Callable[[ir.Expr], ir.Expr]


def map_expr(e: ir.Expr, fn: ExprFn, sigmap: dict[ir.Signal, ir.Signal] | None = None) -> ir.Expr:
    """Rebuild ``e`` bottom-up, applying ``fn`` to every node after its children."""
    changes: dict[str, object] = {}
    for f in dataclasses.fields(e):
        v = getattr(e, f.name)
        if isinstance(v, ir.Expr):
            nv = map_expr(v, fn, sigmap)
            if nv is not v:
                changes[f.name] = nv
        elif isinstance(v, tuple) and v and isinstance(v[0], ir.Expr):
            nt = tuple(map_expr(x, fn, sigmap) for x in v)
            if any(a is not b for a, b in zip(nt, v, strict=True)):
                changes[f.name] = nt
        elif isinstance(v, ir.Signal) and sigmap and v in sigmap:
            changes[f.name] = sigmap[v]
    if changes:
        e = dataclasses.replace(e, **changes)  # type: ignore[arg-type]
    return fn(e)


def map_stmts(
    stmts: list[ir.Stmt], fn: ExprFn, sigmap: dict[ir.Signal, ir.Signal] | None = None
) -> None:
    """Rewrite every expression of a statement list in place."""
    for s in stmts:
        if isinstance(s, ir.Assign):
            s.target = map_expr(s.target, fn, sigmap)  # type: ignore[assignment]
            s.value = map_expr(s.value, fn, sigmap)
        elif isinstance(s, ir.If):
            s.cond = map_expr(s.cond, fn, sigmap)
            map_stmts(s.then, fn, sigmap)
            map_stmts(s.else_, fn, sigmap)
        elif isinstance(s, ir.Case):
            s.subject = map_expr(s.subject, fn, sigmap)
            for item in s.items:
                map_stmts(item.body, fn, sigmap)
            if s.default is not None:
                map_stmts(s.default, fn, sigmap)


def _identity(e: ir.Expr) -> ir.Expr:
    return e


def substitute(module: ir.Module, sigmap: dict[ir.Signal, ir.Signal]) -> None:
    """Replace signals throughout a module (references, drivers and connections)."""
    if not sigmap:
        return
    for item in module.items:
        if isinstance(item, ir.ContAssign):
            item.target = sigmap.get(item.target, item.target)
            item.value = map_expr(item.value, _identity, sigmap)
        elif isinstance(item, ir.AlwaysComb):
            map_stmts(item.body, _identity, sigmap)
        elif isinstance(item, ir.AlwaysFF):
            map_stmts(item.body, _identity, sigmap)
            map_stmts(item.reset_body, _identity, sigmap)
        elif isinstance(item, ir.Instance):
            item.conns = {k: map_expr(v, _identity, sigmap) for k, v in item.conns.items()}
    module.signals = [s for s in module.signals if s not in sigmap]
