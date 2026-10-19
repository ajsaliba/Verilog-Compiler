"""Source-level rewrites and scans performed before lowering."""

from __future__ import annotations

import ast
import copy
from collections.abc import Callable, Iterator

ErrorFn = Callable[[str, ast.AST], Exception]


def _walk_own(stmts: list[ast.stmt]) -> Iterator[ast.stmt]:
    """All statements nested in ``stmts`` without entering nested definitions."""
    for s in stmts:
        yield s
        if isinstance(s, ast.If | ast.For | ast.While):
            yield from _walk_own(s.body)
            yield from _walk_own(s.orelse)
        elif isinstance(s, ast.Match):
            for c in s.cases:
                yield from _walk_own(c.body)
        elif isinstance(s, ast.With | ast.Try):
            yield from _walk_own(s.body)


def contains(stmts: list[ast.stmt], kinds: tuple[type, ...]) -> bool:
    return any(isinstance(s, kinds) for s in _walk_own(stmts))


def _is_irrefutable(case: ast.match_case) -> bool:
    p = case.pattern
    return case.guard is None and isinstance(p, ast.MatchAs) and p.pattern is None


def always_returns(stmts: list[ast.stmt]) -> bool:
    for s in stmts:
        if isinstance(s, ast.Return):
            return True
        if isinstance(s, ast.If) and always_returns(s.body) and always_returns(s.orelse):
            return True
        if (
            isinstance(s, ast.Match)
            and any(_is_irrefutable(c) for c in s.cases)
            and all(always_returns(c.body) for c in s.cases)
        ):
            return True
    return False


def eliminate_returns(stmts: list[ast.stmt], error: ErrorFn) -> list[ast.stmt]:
    """Rewrite early returns so every ``return`` is the last statement on its path.

    ``if c: return a`` followed by ``rest`` becomes ``if c: return a else: rest``.
    """
    out: list[ast.stmt] = []
    for i, s in enumerate(stmts):
        if isinstance(s, ast.Return):
            out.append(s)
            return out
        if isinstance(s, ast.For | ast.While) and contains(s.body, (ast.Return,)):
            raise error("`return` inside a loop is not supported", s)
        if isinstance(s, ast.If) and contains([s], (ast.Return,)):
            rest = stmts[i + 1 :]
            new = copy.copy(s)
            new.body = eliminate_returns(s.body + ([] if always_returns(s.body) else rest), error)
            new.orelse = eliminate_returns(
                s.orelse + ([] if always_returns(s.orelse) else rest), error
            )
            out.append(new)
            return out
        if isinstance(s, ast.Match) and contains([s], (ast.Return,)):
            rest = stmts[i + 1 :]
            new_m = copy.copy(s)
            cases = []
            for c in s.cases:
                nc = copy.copy(c)
                nc.body = eliminate_returns(
                    c.body + ([] if always_returns(c.body) else rest), error
                )
                cases.append(nc)
            if rest and not any(_is_irrefutable(c) for c in s.cases):
                wildcard = ast.match_case(
                    pattern=ast.copy_location(ast.MatchAs(), s), guard=None, body=list(rest)
                )
                cases.append(wildcard)
            new_m.cases = cases
            out.append(new_m)
            return out
        out.append(s)
    return out


def target_key(t: ast.expr) -> str | None:
    """The variable key a store target writes: ``x``, ``self.x`` (or base of a subscript)."""
    if isinstance(t, ast.Name):
        return t.id
    if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
        return f"self.{t.attr}"
    if isinstance(t, ast.Subscript):
        return target_key(t.value)
    return None


def assigned_keys(stmts: list[ast.stmt]) -> tuple[list[str], dict[str, ast.expr], bool]:
    """Keys assigned anywhere in ``stmts``, their annotations, and whether a return occurs."""
    keys: list[str] = []
    ann: dict[str, ast.expr] = {}
    has_return = False

    def add(t: ast.expr) -> None:
        if isinstance(t, ast.Tuple | ast.List):
            for e in t.elts:
                add(e)
            return
        k = target_key(t)
        if k is not None and k not in keys:
            keys.append(k)

    for s in _walk_own(stmts):
        if isinstance(s, ast.Assign):
            for t in s.targets:
                add(t)
        elif isinstance(s, ast.AugAssign):
            add(s.target)
        elif isinstance(s, ast.AnnAssign):
            k = target_key(s.target)
            if k is not None and isinstance(s.target, ast.Name):
                ann[k] = s.annotation
                if s.value is not None:
                    add(s.target)
        elif isinstance(s, ast.Return):
            has_return = True
    return keys, ann, has_return


def calls_any(stmts: list[ast.stmt], names: set[str]) -> bool:
    for s in _walk_own(stmts):
        for node in ast.walk(s):
            if (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in names
            ):
                return True
    return False
