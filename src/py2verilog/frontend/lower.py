"""Lowering of Python expressions and statements to typed IR.

Two statement lowerers cooperate:

* :class:`CombBody` handles the *top level* of a combinational body (a function
  module or a ``@comb`` method). Straight-line assignments are put in SSA form:
  every assignment creates a new signal driven by a continuous ``assign``, so a
  variable can change width as it does in Python (``acc = acc + bit`` grows).
* :class:`ProcLowerer` handles *procedural regions*: control flow (``if`` /
  ``match`` / loops containing control flow) at the top level of a combinational
  body, whole ``@seq`` methods and helper functions. Each variable assigned in a
  region becomes one ``reg``; its width is the join of every value assigned to
  it, found by iterating to a fixed point.
"""

from __future__ import annotations

import ast
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .. import ir
from .. import semantics as sem
from ..errors import CompileError
from ..hwtypes import BOOL, HWType, MemType, const_type, fits, join, wrap
from .context import Ctx
from .rewrite import assigned_keys, calls_any, contains

if TYPE_CHECKING:
    from .program import Program, Table

MAX_UNROLL = 4096
MAX_TYPE_ITERATIONS = 12

_BINOPS = {
    ast.Add: "+",
    ast.Sub: "-",
    ast.Mult: "*",
    ast.FloorDiv: "/",
    ast.Mod: "%",
    ast.BitAnd: "&",
    ast.BitOr: "|",
    ast.BitXor: "^",
    ast.LShift: "<<",
    ast.RShift: ">>",
}
_CMPOPS = {ast.Eq: "==", ast.NotEq: "!=", ast.Lt: "<", ast.LtE: "<=", ast.Gt: ">", ast.GtE: ">="}


class LowerError(Exception):
    """An error raised without a node; the caller attaches the location."""


class Frame:
    """Name resolution for the code being lowered."""

    def read_var(self, name: str, node: ast.AST) -> ir.Expr | None:
        return None

    def read_self(self, attr: str, node: ast.AST) -> ir.Expr:
        raise LowerError("`self` is only available inside Module methods")

    def self_mem(self, attr: str) -> ir.Signal | None:
        return None

    def instantiate(
        self,
        module: str,
        args: list[ir.Expr],
        kwargs: dict[str, ir.Expr],
        node: ast.AST,
        params: dict[str, ir.ParamValue] | None = None,
    ) -> list[ir.Expr]:
        raise LowerError(
            "submodules can only be instantiated at the top level of a function module or "
            "@comb method (not inside if/match, @seq methods or helper functions)"
        )


# ============================================================================
# Expressions


class ExprLowerer:
    def __init__(self, ctx: Ctx, frame: Frame) -> None:
        self.ctx = ctx
        self.p: Program = ctx.program
        self.frame = frame

    def err(self, msg: str, node: ast.AST, hint: str | None = None) -> CompileError:
        return self.p.error(msg, node, hint)

    def lower(self, node: ast.expr) -> ir.Expr:
        method: Callable[[ast.expr], ir.Expr] | None = getattr(
            self, f"_{type(node).__name__}", None
        )
        if method is None:
            raise self.err(f"unsupported expression ({type(node).__name__})", node)
        try:
            return method(node)
        except LowerError as exc:
            raise self.err(str(exc), node) from None

    def lower_multi(self, node: ast.expr) -> list[ir.Expr]:
        """Lower an expression that may produce several values (tuple / multi-output module)."""
        if isinstance(node, ast.Tuple):
            return [self.lower(e) for e in node.elts]
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Name)
            and node.func.id in self.p.module_defs
        ):
            return self._instantiate(node)
        return [self.lower(node)]

    def const_int(self, node: ast.expr, what: str = "value") -> int:
        e = self.lower(node)
        if not isinstance(e, ir.Const):
            raise self.err(f"{what} must be a compile-time constant", node)
        return e.value

    # ------------------------------------------------------------- leaves

    def _Constant(self, node: ast.Constant) -> ir.Expr:
        if isinstance(node.value, bool):
            return ir.Const(BOOL, int(node.value))
        if isinstance(node.value, int):
            return sem.fold(node.value)
        raise self.err(f"{type(node.value).__name__} literals have no hardware meaning", node)

    def _Name(self, node: ast.Name) -> ir.Expr:
        e = self.frame.read_var(node.id, node)
        if e is not None:
            return e
        p = self.p
        if node.id in p.constants:
            v = p.constants[node.id]
            return ir.Const(const_type(v), v, name=node.id)
        if node.id in p.enums:
            raise self.err(f"enum '{node.id}' is a type; use one of its members", node)
        if node.id in p.tables:
            raise self.err(f"table '{node.id}' must be indexed: {node.id}[i]", node,
                           hint="tables are read one element at a time (or iterated in a for loop)")  # fmt: skip
        if node.id in p.module_defs or node.id in p.helper_defs:
            raise self.err(f"'{node.id}' must be called", node)
        if node.id == "self":
            raise self.err("`self` must be followed by an attribute", node)
        raise self.err(f"name '{node.id}' is not defined", node)

    def _Attribute(self, node: ast.Attribute) -> ir.Expr:
        v = node.value
        if isinstance(v, ast.Name) and v.id == "self":
            cls = self.ctx.cls
            if cls is not None and node.attr in cls.params:
                value = cls.params[node.attr]
                return ir.Const(const_type(value), value, name=node.attr)
            return self.frame.read_self(node.attr, node)
        if isinstance(v, ast.Name) and v.id in self.p.enums:
            return self.p.enum_const(v.id, node.attr, node)
        if node.attr == "value" and isinstance(v, ast.Attribute):
            base = self.lower(v)
            return sem.cast(base, base.type.plain())
        raise self.err("unsupported attribute access", node)

    # --------------------------------------------------------- operators

    def _BinOp(self, node: ast.BinOp) -> ir.Expr:
        if isinstance(node.op, ast.Div):
            raise self.err(
                "true division '/' has no hardware meaning", node, hint="use integer division '//'"
            )
        if isinstance(node.op, ast.MatMult):
            raise self.err("'@' is not supported", node)
        a = self.lower(node.left)
        b = self.lower(node.right)
        if isinstance(node.op, ast.Pow):
            if isinstance(a, ir.Const) and isinstance(b, ir.Const):
                if b.value < 0:
                    raise self.err("negative exponents are not supported", node)
                return sem.fold(a.value**b.value)
            if isinstance(a, ir.Const) and a.value == 2:
                return sem.binop("<<", ir.Const(BOOL, 1), b)
            raise self.err("'**' needs constant operands (or base 2)", node)
        op = _BINOPS[type(node.op)]
        try:
            e = sem.binop(op, a, b)
        except (ZeroDivisionError, ValueError) as exc:
            raise self.err(str(exc), node) from None
        if op in ("/", "%") and e.type.signed and not isinstance(e, ir.Const):
            self.p.warn("signed '//' and '%' round toward zero in hardware (Python floors)", node)
        return e

    def _UnaryOp(self, node: ast.UnaryOp) -> ir.Expr:
        a = self.lower(node.operand)
        if isinstance(node.op, ast.UAdd):
            return a
        op = {ast.USub: "-", ast.Invert: "~", ast.Not: "not"}[type(node.op)]
        return sem.unary(op, a)

    def _BoolOp(self, node: ast.BoolOp) -> ir.Expr:
        op = "and" if isinstance(node.op, ast.And) else "or"
        values = [self.lower(v) for v in node.values]
        acc = values[0]
        for v in values[1:]:
            acc = sem.logic(op, acc, v)
        return acc

    def _Compare(self, node: ast.Compare) -> ir.Expr:
        left = self.lower(node.left)
        result: ir.Expr | None = None
        for op, right_node in zip(node.ops, node.comparators, strict=True):
            if isinstance(op, ast.In | ast.NotIn):
                if isinstance(right_node, ast.Tuple | ast.List | ast.Set):
                    opts = [self.lower(e) for e in right_node.elts]
                else:
                    seq = (
                        self.p.const_sequence(right_node) if self._names_table(right_node) else None
                    )
                    if seq is None or any(not isinstance(v, int) for v in seq):
                        raise self.err("'in' needs a tuple of values or a table", right_node)
                    opts = [sem.fold(v) for v in seq]
                if not opts:
                    term: ir.Expr = ir.Const(BOOL, int(isinstance(op, ast.NotIn)))
                elif isinstance(op, ast.In):
                    term = sem.compare("==", left, opts[0])
                    for o in opts[1:]:
                        term = sem.logic("or", term, sem.compare("==", left, o))
                else:
                    term = sem.compare("!=", left, opts[0])
                    for o in opts[1:]:
                        term = sem.logic("and", term, sem.compare("!=", left, o))
                right = left
            elif type(op) in _CMPOPS:
                right = self.lower(right_node)
                term = sem.compare(_CMPOPS[type(op)], left, right)
            else:
                raise self.err("'is' comparisons are not supported; use '=='", node)
            result = term if result is None else sem.logic("and", result, term)
            left = right
        assert result is not None
        return result

    def _IfExp(self, node: ast.IfExp) -> ir.Expr:
        cond = self.lower(node.test)
        if isinstance(cond, ir.Const):
            return self.lower(node.body if cond.value else node.orelse)
        return sem.mux(cond, self.lower(node.body), self.lower(node.orelse))

    # ------------------------------------------------------- subscripts

    def _Subscript(self, node: ast.Subscript) -> ir.Expr:
        chain = self._table_chain(node)
        if chain is not None:
            return self._table_read(chain[0], chain[1], node)
        v = node.value
        if isinstance(v, ast.Attribute) and isinstance(v.value, ast.Name) and v.value.id == "self":
            mem = self.frame.self_mem(v.attr)
            if mem is not None:
                if isinstance(node.slice, ast.Slice):
                    raise self.err("memories are read one word at a time", node)
                addr = self.lower(node.slice)
                assert isinstance(mem.type, MemType)
                return ir.MemRead(mem.type.elem, mem, self._unsigned_index(addr))
        base = self.lower(v)
        return self.subscript(base, node)

    def _table_chain(self, node: ast.Subscript) -> tuple[Table, list[ast.expr]] | None:
        """``T[i][j]`` -> (T, [i, j]) when the innermost base names a table."""
        idx: list[ast.expr] = []
        cur: ast.expr = node
        while isinstance(cur, ast.Subscript):
            idx.append(cur.slice)
            cur = cur.value
        if isinstance(cur, ast.Name) and self.frame.read_var(cur.id, cur) is not None:
            return None  # a local variable shadows the table
        table = self.p.table_ref(cur)
        if table is None:
            return None
        # Subscripts beyond the table's dimensions select bits of the element:
        # leave them to the outer nodes (`T[i][3]` is bit 3 of `T[i]`).
        if len(idx) > _depth(table.values):
            return None
        return table, idx[::-1]

    def _table_read(self, table: Table, idx_nodes: list[ast.expr], node: ast.Subscript) -> ir.Expr:
        """A table element: a constant, or a ROM read for signal indices."""
        if any(isinstance(i, ast.Slice) for i in idx_nodes):
            raise self.err("table slices only exist at compile time (in loops, len(), ...)", node)
        idx = [self.lower(i) for i in idx_nodes]
        shape = table.shape
        if all(isinstance(i, ir.Const) for i in idx):
            value: object = table.values
            for i, n in zip(idx, idx_nodes, strict=True):
                assert isinstance(i, ir.Const)
                if not isinstance(value, tuple):
                    raise self.err(f"table '{table.name}' has fewer dimensions", n)
                k = i.value + (len(value) if i.value < 0 else 0)
                if not 0 <= k < len(value):
                    raise self.err(f"index {i.value} is out of range for {len(value)} elements", n)
                value = value[k]
            if isinstance(value, tuple):
                raise self.err(f"'{table.name}' has more dimensions; index it again", node)
            assert isinstance(value, int)
            return ir.Const(table.elem, value)
        if shape is None:
            raise self.err(f"table '{table.name}' has rows of different lengths and can only "
                           "be indexed with constants", node)  # fmt: skip
        if len(idx) != len(shape):
            raise self.err(
                f"table '{table.name}' has {len(shape)} dimensions; index every one of them", node
            )
        fn = self.ctx.compiler.table_function(table)
        aw = fn.args[0].htype.width
        guards: list[ir.Expr] = []
        addr: ir.Expr | None = None
        stride = len(fn.table or ())
        for e, dim, n in zip(idx, shape, idx_nodes, strict=True):
            stride //= dim
            if isinstance(e, ir.Const):
                k = e.value + (dim if e.value < 0 else 0)
                if not 0 <= k < dim:
                    raise self.err(f"index {e.value} is out of range for {dim} elements", n)
                e = sem.fold(k)
            else:
                e = self._unsigned_index(e)
                if (len(shape) > 1 and e.type.max >= dim) or e.type.width > aw:
                    guards.append(sem.compare("<", e, sem.fold(dim)))
            if stride > 1:
                e = (
                    sem.binop("<<", e, sem.fold(stride.bit_length() - 1))
                    if stride & (stride - 1) == 0
                    else sem.binop("*", e, sem.fold(stride))
                )
            addr = e if addr is None else sem.binop("+", addr, e)
        assert addr is not None
        read: ir.Expr = ir.Call(table.elem, fn, (sem.cast(addr, HWType(aw)),))
        if guards:
            ok = guards[0]
            for g in guards[1:]:
                ok = sem.logic("and", ok, g)
            read = sem.mux(ok, read, ir.Const(table.elem, 0))
        return read

    def _unsigned_index(self, idx: ir.Expr) -> ir.Expr:
        if idx.type.signed and not isinstance(idx, ir.Const):
            return ir.Cast(HWType(idx.type.width), idx)
        return idx

    def bit_range(self, base: ir.Expr, node: ast.Subscript) -> tuple[int, int]:
        """Python ``x[lo:hi]`` (half-open, LSB = 0) -> inclusive ``(hi, lo)``."""
        s = node.slice
        assert isinstance(s, ast.Slice)
        width = base.type.width
        if s.step is not None:
            raise self.err("bit slices cannot have a step", node)
        lo = 0 if s.lower is None else self.const_int(s.lower, "a slice bound")
        hi = width if s.upper is None else self.const_int(s.upper, "a slice bound")
        lo += width if lo < 0 else 0
        hi += width if hi < 0 else 0
        if not 0 <= lo < hi <= width:
            raise self.err(f"slice [{lo}:{hi}] is out of range for a {width}-bit value", node)
        return hi - 1, lo

    def subscript(self, base: ir.Expr, node: ast.Subscript) -> ir.Expr:
        if isinstance(node.slice, ast.Slice):
            hi, lo = self.bit_range(base, node)
            return sem.slice_(base, hi, lo)
        idx = self.lower(node.slice)
        if isinstance(idx, ir.Const):
            i = idx.value + (base.type.width if idx.value < 0 else 0)
            if not 0 <= i < base.type.width:
                raise self.err(
                    f"bit {idx.value} is out of range for a {base.type.width}-bit value", node
                )
            idx = sem.fold(i)
        return sem.index(base, idx)

    # ------------------------------------------------------------- calls

    def _Call(self, node: ast.Call) -> ir.Expr:
        f = node.func
        p = self.p
        if isinstance(f, ast.Subscript) and p.dsl_name(f.value) in ("UInt", "SInt"):
            return self._cast_call(node, p.eval_type(f))
        name = p.dsl_name(f)
        if name is not None:
            return self._dsl_call(name, node)
        if isinstance(f, ast.Name):
            n = f.id
            if n in p.enums:
                return self._cast_call(node, p.enums[n].type)
            if n in p.tables:
                raise self.err(f"table '{n}' is indexed with [], not called", node)
            if n in p.module_defs:
                outs = self._instantiate(node)
                if len(outs) != 1:
                    raise self.err(
                        f"module '{n}' has {len(outs)} outputs; unpack them: `a, b = {n}(...)`",
                        node,
                    )
                return outs[0]
            if n in p.helper_defs:
                return self._helper_call(node, n)
            builtin = getattr(self, f"_builtin_{n}", None)
            if builtin is not None:
                if node.keywords:
                    raise self.err(f"{n}() does not take keyword arguments here", node)
                return builtin(node)
            raise self.err(f"call to unknown function '{n}'", node)
        if isinstance(f, ast.Attribute) and f.attr == "bit_length" and not node.args:
            return sem.fold(self.const_int(f.value).bit_length())
        raise self.err("unsupported call", node)

    def _args(self, node: ast.Call, n: int | None = None) -> list[ir.Expr]:
        if node.keywords:
            raise self.err("keyword arguments are not supported here", node)
        if any(isinstance(a, ast.Starred) for a in node.args):
            raise self.err("star-arguments are not supported", node)
        if n is not None and len(node.args) != n:
            raise self.err(f"expected {n} argument(s), got {len(node.args)}", node)
        return [self.lower(a) for a in node.args]

    def _cast_call(self, node: ast.Call, t: HWType) -> ir.Expr:
        (a,) = self._args(node, 1)
        return sem.cast(a, t)

    def _dsl_call(self, name: str, node: ast.Call) -> ir.Expr:
        if name == "Bool":
            (a,) = self._args(node, 1)
            return sem.truthy(a)
        if name == "cat":
            parts = self._args(node)
            if not parts:
                raise self.err("cat() needs at least one argument", node)
            return sem.concat(parts)
        if name == "rep":
            if len(node.args) != 2:
                raise self.err("rep(value, count) takes two arguments", node)
            part = self.lower(node.args[0])
            count = self.const_int(node.args[1], "the repeat count")
            if count < 1:
                raise self.err("repeat count must be positive", node)
            return sem.repeat(count, part)
        if name in ("reduce_or", "reduce_and", "reduce_xor"):
            (a,) = self._args(node, 1)
            return sem.unary(name.replace("reduce_", "red_"), a)
        if name == "clog2":
            if len(node.args) != 1:
                raise self.err("clog2() takes one argument", node)
            return sem.fold(max(1, (self.const_int(node.args[0]) - 1).bit_length()))
        if name == "popcount":
            (a,) = self._args(node, 1)
            return popcount(a)
        if name == "tristate":
            value, enable = self._args(node, 2)
            if isinstance(value, ir.Tristate) or isinstance(enable, ir.Tristate):
                raise self.err("tristate() cannot be nested", node)
            return ir.Tristate(value.type.plain(), value, sem.truthy(enable))
        raise self.err(f"'{name}' cannot be used in an expression", node)

    def _instantiate(self, node: ast.Call) -> list[ir.Expr]:
        assert isinstance(node.func, ast.Name)
        args = self._args_kw(node)
        mdef = self.p.module_defs[node.func.id]
        kwargs: dict[str, ir.Expr] = {}
        params: dict[str, ir.ParamValue] = {}
        for kw in node.keywords:
            if kw.arg in mdef.params:
                params[kw.arg] = self.param_value(kw.value)
            elif kw.arg:
                kwargs[kw.arg] = self.lower(kw.value)
        try:
            return self.frame.instantiate(node.func.id, args, kwargs, node, params)
        except LowerError as exc:
            raise self.err(str(exc), node) from None

    def param_value(self, node: ast.expr) -> ir.ParamValue:
        """A parameter given at an instantiation (loop variables are constants here)."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str | float):
            return node.value
        table = self.p.table_ref(node)
        if table is not None and table.text is not None:
            return table.text
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Subscript)
            and self.p.dsl_name(node.func.value) in ("UInt", "SInt")
        ):
            e = self.lower(node)
            if isinstance(e, ir.Const):
                return ir.SizedParam(e.value & ((1 << e.type.width) - 1), e.type.width)
        e = self.lower(node)
        if not isinstance(e, ir.Const):
            raise self.err("module parameters must be compile-time constants", node)
        return e.value

    def _args_kw(self, node: ast.Call) -> list[ir.Expr]:
        if any(isinstance(a, ast.Starred) for a in node.args) or any(
            kw.arg is None for kw in node.keywords
        ):
            raise self.err("star-arguments are not supported", node)
        return [self.lower(a) for a in node.args]

    def _helper_call(self, node: ast.Call, name: str) -> ir.Expr:
        func = self.ctx.compiler.function(name, node)
        args = self._args_kw(node)
        params = [a.name for a in func.args]
        by_name = dict(zip(self.ctx.compiler.helper_params(name), func.args, strict=True))
        bound: dict[str, ir.Expr] = {}
        if len(args) > len(params):
            raise self.err(
                f"'{name}' takes {len(params)} arguments but {len(args)} were given", node
            )
        for sig, a in zip(func.args, args, strict=False):
            bound[sig.name] = a
        for kw in node.keywords:
            assert kw.arg is not None
            if kw.arg not in by_name:
                raise self.err(f"'{name}' has no parameter '{kw.arg}'", kw)
            bound[by_name[kw.arg].name] = self.lower(kw.value)
        missing = [pn for pn, sig in by_name.items() if sig.name not in bound]
        if missing:
            raise self.err(f"'{name}' is missing arguments: {', '.join(missing)}", node)
        return ir.Call(func.ret_type, func, tuple(bound[s.name] for s in func.args))

    # ------------------------------------------------------- builtins

    def _builtin_len(self, node: ast.Call) -> ir.Expr:
        if len(node.args) == 1 and self._names_table(node.args[0]):
            seq = self.p.const_sequence(node.args[0])
            if seq is not None:
                return sem.fold(len(seq))
        (a,) = self._args(node, 1)
        return sem.fold(a.type.width)

    def _names_table(self, node: ast.expr) -> bool:
        """Whether an expression is a compile-time sequence rather than a signal."""
        if isinstance(node, ast.Constant):
            return isinstance(node.value, str | bytes)
        if isinstance(node, ast.Tuple | ast.List):
            return True
        while isinstance(node, ast.Subscript):
            node = node.value
        if isinstance(node, ast.Name):
            return self.frame.read_var(node.id, node) is None and node.id in self.p.tables
        return False

    def _builtin_ord(self, node: ast.Call) -> ir.Expr:
        if (
            len(node.args) == 1
            and isinstance(node.args[0], ast.Constant)
            and isinstance(node.args[0].value, str)
            and len(node.args[0].value) == 1
        ):
            return sem.fold(ord(node.args[0].value))
        raise self.err("ord() takes a one-character string literal", node)

    def _builtin_bool(self, node: ast.Call) -> ir.Expr:
        (a,) = self._args(node, 1)
        return sem.truthy(a)

    def _builtin_int(self, node: ast.Call) -> ir.Expr:
        (a,) = self._args(node, 1)
        return sem.cast(a, a.type.plain())

    def _minmax(self, node: ast.Call, op: str) -> ir.Expr:
        args = self._args(node)
        if not args:
            raise self.err("expected at least one argument", node)
        acc = args[0]
        for a in args[1:]:
            acc = sem.mux(sem.compare(op, acc, a), acc, a)
        return acc

    def _builtin_min(self, node: ast.Call) -> ir.Expr:
        return self._minmax(node, "<=")

    def _builtin_max(self, node: ast.Call) -> ir.Expr:
        return self._minmax(node, ">=")

    def _builtin_abs(self, node: ast.Call) -> ir.Expr:
        (a,) = self._args(node, 1)
        if isinstance(a, ir.Const):
            return sem.fold(abs(a.value))
        if not a.type.signed:
            return a
        neg = sem.unary("-", a)
        return sem.cast(sem.mux(sem.compare("<", a, sem.fold(0)), neg, a), HWType(a.type.width))


# ============================================================================
# Procedural regions


@dataclass
class RegionSpec:
    keys: list[str]
    fixed: dict[str, HWType] = field(default_factory=dict)
    incoming: dict[str, ir.Expr] = field(default_factory=dict)


def key_base(key: str) -> str:
    if key.startswith("#"):
        return "tmp"
    return key.removeprefix("self.").removeprefix("@")


def is_temp(key: str) -> bool:
    return key.startswith("#")


class ProcLowerer(Frame):
    """Lowers statements inside an always block or function (one ``reg`` per variable)."""

    def __init__(self, ctx: Ctx, mode: str, spec: RegionSpec, guess: dict[str, HWType | None],
                 outer: Frame) -> None:  # fmt: skip
        self.ctx = ctx
        self.p = ctx.program
        self.mode = mode  # "comb" | "seq" | "func"
        self.spec = spec
        self.outer = outer
        self.local_kind = ir.SigKind.LOCAL if mode == "func" else ir.SigKind.WIRE
        self.slots: dict[str, ir.Signal] = {}
        self.unset: set[str] = set()
        for k in spec.keys:
            t = spec.fixed.get(k) or guess.get(k)
            self.slots[k] = ir.Signal(key_base(k), t or BOOL, self.local_kind, procedural=True)
            if t is None:
                self.unset.add(k)
        self.assigned: dict[str, HWType] = {}
        self.defined: set[str] = set()
        self.read_before_write: set[str] = set()
        self.consts: dict[str, ir.Const] = {}
        self.seq_targets: list[ir.Signal] = []
        self.expr = ExprLowerer(ctx, self)
        self._tmp = 0

    def err(self, msg: str, node: ast.AST, hint: str | None = None) -> CompileError:
        return self.p.error(msg, node, hint)

    # ------------------------------------------------------------ frame

    def read_var(self, name: str, node: ast.AST) -> ir.Expr | None:
        if name in self.consts:
            return self.consts[name]
        if name in self.slots:
            return self._read_slot(name, node)
        return self.outer.read_var(name, node)

    def _read_slot(self, key: str, node: ast.AST) -> ir.Expr:
        sig = self.slots[key]
        if key not in self.defined:
            if key not in self.spec.incoming:
                what = key if not key.startswith("@") else "the return value"
                raise self.err(f"'{what}' is used before it is assigned (on some path)", node)
            self.read_before_write.add(key)
        return ir.Ref(sig.htype, sig)

    def read_self(self, attr: str, node: ast.AST) -> ir.Expr:
        if self.mode == "func":
            raise LowerError("helper functions cannot access `self`")
        key = f"self.{attr}"
        if self.mode == "comb" and key in self.slots:
            return self._read_slot(key, node)
        return self.outer.read_self(attr, node)

    def self_mem(self, attr: str) -> ir.Signal | None:
        return self.outer.self_mem(attr)

    # ------------------------------------------------------- statements

    def block(self, stmts: list[ast.stmt]) -> list[ir.Stmt]:
        out: list[ir.Stmt] = []
        for s in stmts:
            out.extend(self.stmt(s))
        return out

    def stmt(self, s: ast.stmt) -> list[ir.Stmt]:
        if isinstance(s, ast.Assign):
            if len(s.targets) == 1 and isinstance(s.targets[0], ast.Tuple | ast.List):
                return self._tuple_assign(s.targets[0], s.value, s)
            value = self.expr.lower(s.value)
            out: list[ir.Stmt] = []
            for t in s.targets:
                out.extend(self.assign_to(t, value, s))
            return out
        if isinstance(s, ast.AugAssign):
            if isinstance(s.op, ast.Div | ast.Pow | ast.MatMult):
                raise self.err("unsupported augmented assignment", s)
            # The store target doubles as the load: lowering ignores expression contexts.
            value = self.expr.lower(ast.copy_location(ast.BinOp(s.target, s.op, s.value), s))
            return self.assign_to(s.target, value, s)
        if isinstance(s, ast.AnnAssign):
            if s.value is None:
                return []
            return self.assign_to(s.target, self.expr.lower(s.value), s)
        if isinstance(s, ast.If):
            return self._if(s)
        if isinstance(s, ast.Match):
            return self._match(s)
        if isinstance(s, ast.For):
            out = []
            for _ in self.loop(s, self.consts):
                out.extend(self.block(s.body))
            return out
        if isinstance(s, ast.Return):
            return self.do_return(s)
        if isinstance(s, ast.Pass):
            return []
        return check_misc_stmt(self.p, self.expr, s)

    def _tuple_assign(
        self, target: ast.Tuple | ast.List, value: ast.expr, s: ast.stmt
    ) -> list[ir.Stmt]:
        values = self.expr.lower_multi(value)
        if len(values) != len(target.elts):
            raise self.err(f"cannot unpack {len(values)} values into {len(target.elts)} targets", s)
        out: list[ir.Stmt] = []
        # Evaluate every right-hand side before any assignment (Python semantics).
        staged: list[ir.Expr] = []
        for v in values:
            if isinstance(v, ir.Const):
                staged.append(v)
                continue
            self._tmp += 1
            key = f"#tmp{self._tmp}"
            tmp = ir.Signal("tmp", v.type, self.local_kind, procedural=True)
            self.slots[key] = tmp
            self.defined.add(key)
            out.append(ir.Assign(ir.Ref(v.type, tmp), v, loc=self.p.diag.loc(s)))
            staged.append(ir.Ref(v.type, tmp))
        for t, v in zip(target.elts, staged, strict=True):
            out.extend(self.assign_to(t, v, s))
        return out

    def assign_to(self, t: ast.expr, value: ir.Expr, s: ast.stmt) -> list[ir.Stmt]:
        loc = self.p.diag.loc(s)
        if isinstance(t, ast.Name):
            self.consts.pop(t.id, None)
            return [self.write_var(t.id, value, s)]
        if isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self":
            if self.mode == "comb":
                return [self.write_var(f"self.{t.attr}", value, s)]
            if self.mode == "seq":
                sig = self._seq_target(t.attr, s)
                return [ir.Assign(ir.Ref(sig.htype, sig), value, blocking=False, loc=loc)]
            raise self.err("helper functions cannot assign to `self`", s)
        if isinstance(t, ast.Subscript):
            return [self._partial_assign(t, value, s)]
        if isinstance(t, ast.Tuple | ast.List):
            raise self.err("nested tuple assignment is not supported", t)
        raise self.err("unsupported assignment target", t)

    def _seq_target(self, attr: str, s: ast.AST) -> ir.Signal:
        cls = self.ctx.cls
        assert cls is not None
        sig = cls.signals.get(attr)
        kind = cls.kinds.get(attr)
        if sig is None:
            raise self.err(f"'self.{attr}' is not declared in the class body", s)
        if kind not in ("reg", "output"):
            raise self.err(
                f"'self.{attr}' is {_a(kind)} and cannot be assigned in @seq logic",
                s,
                hint="declare it as Reg[...] (or Output[...] for a registered output)",
            )
        if sig not in self.seq_targets:
            self.seq_targets.append(sig)
        return sig

    def write_var(self, key: str, value: ir.Expr, node: ast.AST) -> ir.Stmt:
        if key not in self.slots:
            raise self.err(f"cannot assign to '{key_base(key)}' here", node)
        sig = self.slots[key]
        if key not in self.spec.fixed:
            prev = self.assigned.get(key)
            self.assigned[key] = value.type if prev is None else join(prev, value.type)
            if key in self.unset:
                sig.type = value.type
                self.unset.discard(key)
        self.defined.add(key)
        return ir.Assign(ir.Ref(sig.htype, sig), value, loc=self.p.diag.loc(node))

    def _partial_assign(self, t: ast.Subscript, value: ir.Expr, s: ast.stmt) -> ir.Stmt:
        loc = self.p.diag.loc(s)
        base_node = t.value
        is_self = (
            isinstance(base_node, ast.Attribute)
            and isinstance(base_node.value, ast.Name)
            and base_node.value.id == "self"
        )
        if is_self:
            assert isinstance(base_node, ast.Attribute)
            mem = self.self_mem(base_node.attr)
            if mem is not None:
                if self.mode != "seq":
                    raise self.err("memory writes must happen in @seq logic", s)
                if isinstance(t.slice, ast.Slice):
                    raise self.err("memories are written one word at a time", t)
                assert isinstance(mem.type, MemType)
                addr = self.expr._unsigned_index(self.expr.lower(t.slice))
                return ir.Assign(
                    ir.MemRead(mem.type.elem, mem, addr), value, blocking=False, loc=loc
                )
            if self.mode == "seq":
                sig = self._seq_target(base_node.attr, s)
                base: ir.Expr = ir.Ref(sig.htype, sig)
                return ir.Assign(self._lvalue_part(base, t), value, blocking=False, loc=loc)
            key = f"self.{base_node.attr}"
        elif isinstance(base_node, ast.Name):
            key = base_node.id
        else:
            raise self.err("unsupported assignment target", t)
        if key not in self.slots:
            raise self.err(f"cannot assign to '{key_base(key)}' here", t)
        base = self._read_slot(key, t)
        self.defined.add(key)
        return ir.Assign(self._lvalue_part(base, t), value, loc=loc)

    def _lvalue_part(self, base: ir.Expr, t: ast.Subscript) -> ir.Slice | ir.Index:
        if isinstance(t.slice, ast.Slice):
            hi, lo = self.expr.bit_range(base, t)
            return ir.Slice(HWType(hi - lo + 1), base, hi, lo)
        e = self.expr.subscript(base, t)
        if isinstance(e, ir.Index):
            return e
        # `x[0] = ...` on a 1-bit value
        return ir.Slice(BOOL, base, 0, 0)

    def _if(self, s: ast.If) -> list[ir.Stmt]:
        cond = self.expr.lower(s.test)
        if isinstance(cond, ir.Const):
            return self.block(s.body if cond.value else s.orelse)
        saved = set(self.defined)
        then = self.block(s.body)
        d_then = self.defined
        self.defined = set(saved)
        else_ = self.block(s.orelse)
        self.defined = d_then & self.defined
        return [ir.If(cond, then, else_, loc=self.p.diag.loc(s))]

    def _match(self, s: ast.Match) -> list[ir.Stmt]:
        subject = self.expr.lower(s.subject)
        saved = set(self.defined)
        outcomes: list[set[str]] = []
        items: list[ir.CaseItem] = []
        default: list[ir.Stmt] | None = None
        seen: set[int] = set()
        for case in s.cases:
            if case.guard is not None:
                raise self.err("match guards are not supported", case.guard)
            values = self.patterns(case.pattern, subject)
            self.defined = set(saved)
            body = self.block(case.body)
            outcomes.append(self.defined)
            if values is None:
                default = body
                if case is not s.cases[-1]:
                    self.p.warn("cases after a wildcard `case _:` are unreachable", case.pattern)
                break
            fresh = [v for v in values if v.value not in seen]
            seen.update(v.value for v in values)
            if fresh:
                items.append(ir.CaseItem(fresh, body))
        if default is None and len(seen) < (1 << subject.type.width):
            outcomes.append(saved)
        self.defined = set.intersection(*outcomes) if outcomes else saved
        return [ir.Case(subject, items, default, loc=self.p.diag.loc(s))]

    def patterns(self, pat: ast.pattern, subject: ir.Expr) -> list[ir.Const] | None:
        """Constant values matched by a pattern, or None for a wildcard."""
        if isinstance(pat, ast.MatchAs):
            if pat.pattern is None and pat.name is None:
                return None
            raise self.err("capture patterns are not supported; match constant values", pat)
        if isinstance(pat, ast.MatchOr):
            out: list[ir.Const] = []
            for p in pat.patterns:
                vals = self.patterns(p, subject)
                if vals is None:
                    return None
                out.extend(vals)
            return out
        if isinstance(pat, ast.MatchValue):
            v = self.expr.lower(pat.value)
        elif isinstance(pat, ast.MatchSingleton) and isinstance(pat.value, bool):
            v = ir.Const(BOOL, int(pat.value))
        else:
            raise self.err(
                "only constant patterns (values, enum members, `|`, `_`) are supported", pat
            )
        if not isinstance(v, ir.Const):
            raise self.err("case values must be compile-time constants", pat)
        if not fits(v.value, subject.type.plain()):
            raise self.err(f"case value {v.value} can never match a {subject.type} subject", pat)
        name = v.name if v.type.enum == subject.type.enum else None
        return [ir.Const(subject.type, wrap(v.value, subject.type), name=name)]

    def loop(self, s: ast.For, consts: dict[str, ir.Const]) -> _Rebinder:
        return unroll_values(self.p, self.expr, s, consts)

    def do_return(self, s: ast.Return) -> list[ir.Stmt]:
        outs = self.ctx.outputs
        if not outs:
            raise self.err("`return` is not allowed here", s)
        if s.value is None:
            raise self.err("return a value for every output", s)
        values = self.expr.lower_multi(s.value) if len(outs) > 1 else [self.expr.lower(s.value)]
        if len(values) != len(outs):
            raise self.err(f"expected {len(outs)} return values, got {len(values)}", s)
        return [self.write_var(k, v, s) for (k, _), v in zip(outs, values, strict=True)]


def lower_region(ctx: Ctx, mode: str, stmts: list[ast.stmt], spec: RegionSpec, outer: Frame,
                 node: ast.AST, consts: dict[str, ir.Const] | None = None,
                 ) -> tuple[ProcLowerer, list[ir.Stmt]]:  # fmt: skip
    """Lower a region, iterating until every variable's width is stable."""
    guess: dict[str, HWType | None] = {
        k: v.type for k, v in spec.incoming.items() if k not in spec.fixed
    }
    for _ in range(MAX_TYPE_ITERATIONS):
        pl = ProcLowerer(ctx, mode, spec, guess, outer)
        pl.consts = dict(consts or {})
        body = pl.block(stmts)
        changed = []
        for k, t in pl.assigned.items():
            g = guess.get(k)
            j = t if g is None else join(g, t)
            if j != g:
                guess[k] = j
                changed.append(k)
        if not changed:
            return pl, body
        last = changed
    names = ", ".join(f"'{key_base(k)}'" for k in last)
    raise ctx.program.error(
        f"cannot infer a fixed width for {names}: it keeps growing inside control flow",
        node,
        hint="annotate the variable before the loop/branch, e.g. `acc: UInt[8] = 0`",
    )


def unroll_values(
    p: Program, expr: ExprLowerer, s: ast.For, consts: dict[str, ir.Const]
) -> _Rebinder:
    """The values of an unrolled loop; iterating binds the loop variable in ``consts``."""
    if s.orelse:
        raise p.error("for/else is not supported", s)
    if not isinstance(s.target, ast.Name):
        raise p.error("loop variables must be simple names", s.target)
    if contains(s.body, (ast.Break, ast.Continue)):
        raise p.error(
            "break/continue are not supported in hardware loops",
            s,
            hint="use if/else inside the loop",
        )
    it = s.iter
    if isinstance(it, ast.Call) and isinstance(it.func, ast.Name) and it.func.id == "range":
        bounds = [expr.const_int(a, "a range() bound") for a in it.args]
        if not 1 <= len(bounds) <= 3:
            raise p.error("range() takes 1 to 3 arguments", it)
        if len(bounds) == 3 and bounds[2] == 0:
            raise p.error("range() step must not be zero", it)
        values = list(range(*bounds))
    elif (
        isinstance(it, ast.Call)
        and isinstance(it.func, ast.Name)
        and it.func.id == "reversed"
        and len(it.args) == 1
    ):
        inner = ast.copy_location(
            ast.For(target=s.target, iter=it.args[0], body=s.body, orelse=[]), s
        )
        values = list(reversed(unroll_values(p, expr, inner, consts).values))
    elif isinstance(it, ast.Tuple | ast.List):
        values = [expr.const_int(e, "a loop value") for e in it.elts]
    else:
        seq = (
            p.const_sequence(it) if expr._names_table(it) or not isinstance(it, ast.Name) else None
        )
        if seq is None or any(not isinstance(v, int) for v in seq):
            raise p.error("loops must iterate over range(...), a table or a tuple of constants",
                          it, hint="loops are unrolled at compile time")  # fmt: skip
        values = list(seq)
    if len(values) > MAX_UNROLL:
        raise p.error(f"loop has {len(values)} iterations (limit {MAX_UNROLL})", s)
    return _Rebinder(values, consts, s.target.id)


class _Rebinder:
    """Iterates loop values, binding the loop variable before each body is lowered."""

    def __init__(self, values: list[int], consts: dict[str, ir.Const], name: str) -> None:
        self.values, self.consts, self.name = values, consts, name

    def __iter__(self) -> Iterator[int]:
        for v in self.values:
            self.consts[self.name] = sem.fold(v)
            yield v

    def __len__(self) -> int:
        return len(self.values)


def check_misc_stmt(p: Program, expr: ExprLowerer, s: ast.stmt) -> list[ir.Stmt]:
    """Statements that produce no hardware (docstrings, asserts) or are unsupported."""
    if isinstance(s, ast.Expr):
        if isinstance(s.value, ast.Constant):
            return []
        raise p.error(
            "expression statement has no effect in hardware",
            s,
            hint="assign the result to something",
        )
    if isinstance(s, ast.Assert):
        cond = expr.lower(s.test)
        if isinstance(cond, ir.Const):
            if not cond.value:
                raise p.error("compile-time assertion failed", s)
        else:
            p.warn("ignoring assertion on a run-time value", s)
        return []
    names = {
        ast.While: "while loops (use `for ... in range(N)`)",
        ast.Break: "break",
        ast.Continue: "continue",
        ast.With: "with blocks",
        ast.Try: "try/except",
        ast.Raise: "raise",
        ast.Delete: "del",
        ast.Global: "global",
        ast.Nonlocal: "nonlocal",
        ast.FunctionDef: "nested functions",
        ast.ClassDef: "nested classes",
        ast.Import: "imports inside hardware code",
        ast.ImportFrom: "imports inside hardware code",
    }
    what = names.get(type(s), type(s).__name__)
    raise p.error(f"{what} cannot be compiled to hardware", s)


def _a(kind: str | None) -> str:
    return {"input": "an input", "wire": "a wire", "mem": "a memory", "clock": "a clock",
            "inout": "an inout pad", "reset": "a reset", "async_reset": "a reset",
            "reset_n": "a reset", "async_reset_n": "a reset"}.get(kind or "", "not a register")  # fmt: skip


def _depth(values: object) -> int:
    """How many subscripts reach an element of a (nested) table."""
    depth = 0
    while isinstance(values, tuple) and values:
        values = values[0]
        depth += 1
    return depth


def popcount(a: ir.Expr) -> ir.Expr:
    """The number of set bits of ``a``: a balanced adder tree of its bits."""
    w = a.type.width
    if isinstance(a, ir.Const):
        return sem.fold(bin(a.value & ((1 << w) - 1)).count("1"))
    terms = [sem.index(a, sem.fold(i)) for i in range(w)]
    while len(terms) > 1:
        terms = [
            sem.binop("+", terms[i], terms[i + 1]) if i + 1 < len(terms) else terms[i]
            for i in range(0, len(terms), 2)
        ]
    exact = HWType(w.bit_length())
    return terms[0] if terms[0].type == exact else sem.cast(terms[0], exact)


# ============================================================================
# Top level of combinational bodies


@dataclass
class VarInfo:
    """The current SSA value of a variable: a signal reference or a constant."""

    value: ir.Expr
    defined: bool = True


class CombBody(Frame):
    """Lowers the top level of a function module or ``@comb`` method in SSA form."""

    def __init__(self, ctx: Ctx, assigned_self: set[str], label: str) -> None:
        assert ctx.unit is not None
        self.ctx = ctx
        self.p = ctx.program
        self.unit = ctx.unit
        self.env: dict[str, VarInfo] = {}
        self.fixed: dict[str, HWType] = {k: t for k, t in ctx.outputs}
        self.consts: dict[str, ir.Const] = {}
        self.assigned_self = assigned_self  # self attrs this method writes
        self.label = label
        self.versions: set[ir.Signal] = set()  # signals created for SSA values of this body
        self.expr = ExprLowerer(ctx, self)
        self._regions = 0

    def err(self, msg: str, node: ast.AST, hint: str | None = None) -> CompileError:
        return self.p.error(msg, node, hint)

    # ------------------------------------------------------------ frame

    def read_var(self, name: str, node: ast.AST) -> ir.Expr | None:
        if name in self.consts:
            return self.consts[name]
        info = self.env.get(name)
        if info is None:
            return None
        return self._read_info(name, info, node)

    def _read_info(self, key: str, info: VarInfo, node: ast.AST) -> ir.Expr:
        if not info.defined:
            raise self.err(f"'{key_base(key)}' may be unassigned on some paths", node,
                           hint="assign it on every branch, or give it a value before the if/match")  # fmt: skip
        return info.value

    def read_self(self, attr: str, node: ast.AST) -> ir.Expr:
        cls = self.ctx.cls
        if cls is None:
            raise LowerError("`self` is only available inside Module methods")
        key = f"self.{attr}"
        if cls.kinds.get(attr) == "inout":  # always the pad's value, even while driving it
            pad = cls.signals[attr]
            return ir.Ref(pad.htype, pad)
        if key in self.env:
            return self._read_info(key, self.env[key], node)
        sig = cls.signals.get(attr)
        if sig is None:
            raise LowerError(f"'self.{attr}' is not declared in the class body")
        kind = cls.kinds[attr]
        if kind == "mem":
            raise LowerError(f"memory 'self.{attr}' must be indexed: self.{attr}[addr]")
        if key in self.assigned_self:
            raise LowerError(f"'self.{attr}' is read before this method assigns it")
        return ir.Ref(sig.htype, sig)

    def self_mem(self, attr: str) -> ir.Signal | None:
        cls = self.ctx.cls
        if cls is not None and cls.kinds.get(attr) == "mem":
            return cls.signals[attr]
        return None

    def instantiate(
        self,
        module: str,
        args: list[ir.Expr],
        kwargs: dict[str, ir.Expr],
        node: ast.AST,
        params: dict[str, ir.ParamValue] | None = None,
    ) -> list[ir.Expr]:
        sub = self.ctx.compiler.module(module, node, params)
        outs = self.unit.instantiate(
            sub, args, kwargs, self.p.diag.loc(node), params if sub.extern else None
        )
        for o in outs:
            assert isinstance(o, ir.Ref)
            self.versions.add(o.sig)
        return outs

    # ------------------------------------------------------------- body

    def run(self, stmts: list[ast.stmt]) -> None:
        for s in stmts:
            self.top(s)

    def top(self, s: ast.stmt) -> None:
        if self._needs_region(s):
            self.region([s], s)
            return
        if isinstance(s, ast.Assign):
            if len(s.targets) == 1 and isinstance(s.targets[0], ast.Tuple | ast.List):
                values = self.expr.lower_multi(s.value)
                elts = s.targets[0].elts
                if len(values) != len(elts):
                    raise self.err(
                        f"cannot unpack {len(values)} values into {len(elts)} targets", s
                    )
                for t, v in zip(elts, values, strict=True):
                    self.assign_to(t, v, s)
                return
            value = self.expr.lower(s.value)
            for t in s.targets:
                self.assign_to(t, value, s)
        elif isinstance(s, ast.AugAssign):
            if isinstance(s.op, ast.Div | ast.Pow | ast.MatMult):
                raise self.err("unsupported augmented assignment", s)
            value = self.expr.lower(ast.copy_location(ast.BinOp(s.target, s.op, s.value), s))
            self.assign_to(s.target, value, s)
        elif isinstance(s, ast.AnnAssign):
            if not isinstance(s.target, ast.Name):
                raise self.err("only local variables can be annotated", s)
            self.fixed[s.target.id] = self.p.eval_type(s.annotation, f"'{s.target.id}'")
            if s.value is not None:
                self.assign_to(s.target, self.expr.lower(s.value), s)
        elif isinstance(s, ast.If):
            cond = self.expr.lower(s.test)
            assert isinstance(cond, ir.Const)  # dynamic ifs are regions
            self.run(s.body if cond.value else s.orelse)
        elif isinstance(s, ast.For):
            for _ in unroll_values(self.p, self.expr, s, self.consts):
                self.run(s.body)
        elif isinstance(s, ast.Return):
            outs = self.ctx.outputs
            if not outs:
                raise self.err("`return` is not allowed in @comb methods; assign to outputs", s)
            if s.value is None:
                raise self.err("return a value for every output", s)
            values = self.expr.lower_multi(s.value) if len(outs) > 1 else [self.expr.lower(s.value)]
            if len(values) != len(outs):
                raise self.err(f"expected {len(outs)} return values, got {len(values)}", s)
            for (k, _), v in zip(outs, values, strict=True):
                self.new_version(k, v, s)
        elif isinstance(s, ast.Pass):
            pass
        elif (
            isinstance(s, ast.Expr)
            and isinstance(s.value, ast.Call)
            and isinstance(s.value.func, ast.Name)
            and s.value.func.id in self.p.module_defs
        ):
            self.expr.lower_multi(s.value)  # an instance used only for its pads / side effects
        else:
            check_misc_stmt(self.p, self.expr, s)

    def _needs_region(self, s: ast.stmt) -> bool:
        if isinstance(s, ast.If):
            return not isinstance(self.expr.lower(s.test), ir.Const)
        if isinstance(s, ast.Match):
            return True
        if isinstance(s, ast.For):
            has_flow = contains(s.body, (ast.If, ast.Match)) or self._has_dynamic_partial(s.body)
            return has_flow and not calls_any(s.body, set(self.p.module_defs))
        if isinstance(s, ast.Assign | ast.AugAssign):
            return self._has_dynamic_partial([s])
        return False

    def _has_dynamic_partial(self, stmts: list[ast.stmt]) -> bool:
        from .rewrite import _walk_own

        for st in _walk_own(stmts):
            targets = (
                st.targets
                if isinstance(st, ast.Assign)
                else [st.target]
                if isinstance(st, ast.AugAssign)
                else []
            )
            for t in targets:
                if isinstance(t, ast.Subscript) and not isinstance(t.slice, ast.Slice):
                    try:
                        if not isinstance(self.expr.lower(t.slice), ir.Const):
                            return True
                    except CompileError:
                        return True  # depends on loop variables: treat as dynamic
        return False

    def fixed_type(self, key: str) -> HWType | None:
        if key in self.fixed:
            return self.fixed[key]
        if key.startswith("self.") and self.ctx.cls is not None:
            sig = self.ctx.cls.signals.get(key[5:])
            if sig is not None and isinstance(sig.type, HWType):
                return sig.type
        return None

    def assign_to(self, t: ast.expr, value: ir.Expr, s: ast.stmt) -> None:
        if isinstance(t, ast.Name):
            self.consts.pop(t.id, None)
            self.new_version(t.id, value, s)
        elif (
            isinstance(t, ast.Attribute) and isinstance(t.value, ast.Name) and t.value.id == "self"
        ):
            self.new_version(self.self_key(t.attr, s), value, s)
        elif isinstance(t, ast.Subscript):
            self._splice(t, value, s)
        else:
            raise self.err("unsupported assignment target", t)

    def self_key(self, attr: str, s: ast.AST) -> str:
        cls = self.ctx.cls
        if cls is None:
            raise self.err("`self` is only available inside Module methods", s)
        kind = cls.kinds.get(attr)
        if kind is None:
            raise self.err(f"'self.{attr}' is not declared in the class body", s,
                           hint=f"declare it, e.g. `{attr}: Wire[UInt[8]]`")  # fmt: skip
        if kind == "reg":
            raise self.err(f"register 'self.{attr}' can only be assigned in @seq logic", s)
        if kind == "mem":
            raise self.err("memory writes must happen in @seq logic", s)
        if kind not in ("output", "wire", "inout"):
            raise self.err(f"'self.{attr}' is {_a(kind)} and cannot be assigned", s)
        return f"self.{attr}"

    def _splice(self, t: ast.Subscript, value: ir.Expr, s: ast.stmt) -> None:
        """``x[3] = v`` at the top level: a new SSA version with the bits replaced."""
        base_node = t.value
        if isinstance(base_node, ast.Name):
            key = base_node.id
        elif (
            isinstance(base_node, ast.Attribute)
            and isinstance(base_node.value, ast.Name)
            and base_node.value.id == "self"
        ):
            key = self.self_key(base_node.attr, s)
        else:
            raise self.err("unsupported assignment target", t)
        info = self.env.get(key)
        if info is None:
            raise self.err(f"'{key_base(key)}' must be assigned in full before its bits are set", t,
                           hint=f"e.g. `{key_base(key)}: UInt[8] = 0` first")  # fmt: skip
        old = self._read_info(key, info, t)
        w = old.type.width
        if isinstance(t.slice, ast.Slice):
            hi, lo = self.expr.bit_range(old, t)
        else:
            i = self.expr.const_int(t.slice, "bit index")
            i += w if i < 0 else 0
            if not 0 <= i < w:
                raise self.err(f"bit {i} is out of range for a {w}-bit value", t)
            hi = lo = i
        parts: list[ir.Expr] = []
        if hi < w - 1:
            parts.append(sem.slice_(old, w - 1, hi + 1))
        parts.append(sem.cast(value, HWType(hi - lo + 1)))
        if lo > 0:
            parts.append(sem.slice_(old, lo - 1, 0))
        self.new_version(key, sem.cast(sem.concat(parts), old.type), s)

    def new_version(self, key: str, value: ir.Expr, node: ast.AST) -> None:
        fixed = self.fixed_type(key)
        if isinstance(value, ir.Tristate):
            if fixed is not None:
                value = ir.Tristate(fixed, sem.cast(value.value, fixed), value.enable)
        elif fixed is not None:
            value = sem.cast(value, fixed)
        if isinstance(value, ir.Const | ir.Ref):
            # Constants and plain signals need no new net: bind the name to them.
            self.env[key] = VarInfo(value)
            return
        sig = self.unit.add_signal(key_base(key), value.type, loc=self.p.diag.loc(node))
        self.unit.emit(ir.ContAssign(sig, value, self.p.diag.loc(node)))
        self.versions.add(sig)
        self.env[key] = VarInfo(ir.Ref(sig.htype, sig))

    # ----------------------------------------------------------- regions

    def region(self, stmts: list[ast.stmt], node: ast.stmt) -> None:
        keys, ann, has_return = assigned_keys(stmts)
        if has_return:
            if not self.ctx.outputs:
                raise self.err("`return` is not allowed in @comb methods; assign to outputs", node)
            keys += [k for k, _ in self.ctx.outputs if k not in keys]
        keys = [self.self_key(k[5:], node) if k.startswith("self.") else k for k in keys]
        spec = RegionSpec(keys)
        for k in keys:
            ft = self.fixed_type(k)
            if k in ann:
                at = self.p.eval_type(ann[k], f"'{k}'")
                if ft is not None and ft != at:
                    raise self.err(f"'{k}' is annotated with two different types", node)
                self.fixed[k] = ft = at
            if ft is not None:
                spec.fixed[k] = ft
            if k in self.consts:
                spec.incoming[k] = self.consts[k]
            elif k in self.env and self.env[k].defined:
                spec.incoming[k] = self.env[k].value
        pl, body = lower_region(self.ctx, "comb", stmts, spec, self, node, consts=self.consts)
        self.consts.update(pl.consts)
        defaults: list[ir.Stmt] = []
        for k, sig in pl.slots.items():
            if not _writes(body, sig):
                continue
            if k in pl.read_before_write or k not in pl.defined:
                init = spec.incoming.get(k, ir.Const(sig.htype, 0))
                defaults.append(ir.Assign(ir.Ref(sig.htype, sig), init))
            self.unit.adopt(sig)
            self.versions.add(sig)
            if not is_temp(k):
                self.env[k] = VarInfo(
                    ir.Ref(sig.htype, sig), defined=k in pl.defined or k in spec.incoming
                )
                self.consts.pop(k, None)
        self._regions += 1
        self.unit.emit(ir.AlwaysComb(defaults + body, self.p.diag.loc(node), label=self.label))


def _writes(stmts: list[ir.Stmt], sig: ir.Signal) -> bool:
    return any(
        isinstance(s, ir.Assign) and ir.target_signal(s.target) is sig for s in ir.walk_stmts(stmts)
    )
