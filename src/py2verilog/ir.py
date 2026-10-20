"""The intermediate representation between the Python frontend and the Verilog backend.

Every expression carries its *semantic* type: the exact width and signedness of
the value it denotes. The backend is responsible for making Verilog compute the
same value despite Verilog's context-dependent expression sizing.
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass, field
from enum import Enum

from .errors import SourceLoc
from .hwtypes import HWType, MemType


class SigKind(Enum):
    INPUT = "input"
    OUTPUT = "output"
    INOUT = "inout"  # bidirectional pad (tristate)
    WIRE = "wire"  # module-local net or variable
    MEM = "mem"  # unpacked array
    ARG = "arg"  # function argument
    LOCAL = "local"  # function-local variable / result


class Role(Enum):
    DATA = "data"
    CLOCK = "clock"
    RESET = "reset"


@dataclass(eq=False)
class Signal:
    name: str
    type: HWType | MemType
    kind: SigKind
    role: Role = Role.DATA
    reset: int | None = None  # reset value for registers
    procedural: bool = False  # assigned inside an always block -> declared ``reg``
    loc: SourceLoc | None = None
    init: tuple[int, ...] | None = None  # initial contents of a memory
    async_reset: bool = False  # reset ports: asynchronous ...
    active_low: bool = False  # ... and/or asserted when 0

    @property
    def htype(self) -> HWType:
        assert isinstance(self.type, HWType), f"{self.name} is a memory"
        return self.type

    def __repr__(self) -> str:
        return f"Signal({self.name}: {self.type}, {self.kind.value})"


# ---------------------------------------------------------------------------
# Expressions


@dataclass(frozen=True, eq=False)
class Expr:
    type: HWType

    def children(self) -> tuple[Expr, ...]:
        return ()


@dataclass(frozen=True, eq=False)
class Const(Expr):
    value: int
    name: str | None = None  # symbolic name (enum member / global constant)


@dataclass(frozen=True, eq=False)
class Ref(Expr):
    sig: Signal


ARITH_OPS = {"+", "-", "*", "/", "%"}
BITWISE_OPS = {"&", "|", "^"}
SHIFT_OPS = {"<<", ">>"}
COMPARE_OPS = {"==", "!=", "<", "<=", ">", ">="}


@dataclass(frozen=True, eq=False)
class BinOp(Expr):
    op: str
    a: Expr
    b: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.a, self.b)


@dataclass(frozen=True, eq=False)
class Compare(Expr):
    op: str
    a: Expr
    b: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.a, self.b)


@dataclass(frozen=True, eq=False)
class Logic(Expr):
    """Short-circuit-free logical ``and`` / ``or`` (``&&`` / ``||``)."""

    op: str
    a: Expr
    b: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.a, self.b)


UNARY_OPS = {"~", "-", "not", "red_or", "red_and", "red_xor"}


@dataclass(frozen=True, eq=False)
class Unary(Expr):
    op: str
    a: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.a,)


@dataclass(frozen=True, eq=False)
class Mux(Expr):
    cond: Expr
    a: Expr  # value when cond is true
    b: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.cond, self.a, self.b)


@dataclass(frozen=True, eq=False)
class Slice(Expr):
    base: Expr
    hi: int
    lo: int

    def children(self) -> tuple[Expr, ...]:
        return (self.base,)


@dataclass(frozen=True, eq=False)
class Index(Expr):
    """A single bit ``base[index]``; ``index`` may be dynamic."""

    base: Expr
    index: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.base, self.index)


@dataclass(frozen=True, eq=False)
class MemRead(Expr):
    mem: Signal
    addr: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.addr,)


@dataclass(frozen=True, eq=False)
class Concat(Expr):
    parts: tuple[Expr, ...]  # most significant first

    def children(self) -> tuple[Expr, ...]:
        return self.parts


@dataclass(frozen=True, eq=False)
class Repeat(Expr):
    count: int
    part: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.part,)


@dataclass(frozen=True, eq=False)
class Cast(Expr):
    """Resize and/or reinterpret ``a`` as ``type`` (extension follows ``a``'s signedness)."""

    a: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.a,)


@dataclass(frozen=True, eq=False)
class Call(Expr):
    func: Function
    args: tuple[Expr, ...]

    def children(self) -> tuple[Expr, ...]:
        return self.args


@dataclass(frozen=True, eq=False)
class Tristate(Expr):
    """``enable ? value : 'z`` - only as the whole driver of an ``inout`` port."""

    value: Expr
    enable: Expr

    def children(self) -> tuple[Expr, ...]:
        return (self.value, self.enable)


def walk_expr(e: Expr) -> Iterator[Expr]:
    yield e
    for c in e.children():
        yield from walk_expr(c)


# ---------------------------------------------------------------------------
# Statements (procedural)

LValue = Ref | Slice | Index | MemRead


@dataclass(eq=False)
class Stmt:
    loc: SourceLoc | None = field(default=None, kw_only=True)


@dataclass(eq=False)
class Assign(Stmt):
    target: LValue
    value: Expr
    blocking: bool = True


@dataclass(eq=False)
class If(Stmt):
    cond: Expr
    then: list[Stmt]
    else_: list[Stmt]


@dataclass(eq=False)
class CaseItem:
    values: list[Const]
    body: list[Stmt]


@dataclass(eq=False)
class Case(Stmt):
    subject: Expr
    items: list[CaseItem]
    default: list[Stmt] | None


def target_signal(t: LValue) -> Signal:
    if isinstance(t, Ref):
        return t.sig
    if isinstance(t, MemRead):
        return t.mem
    assert isinstance(t.base, Ref)
    return t.base.sig


def walk_stmts(stmts: list[Stmt]) -> Iterator[Stmt]:
    for s in stmts:
        yield s
        if isinstance(s, If):
            yield from walk_stmts(s.then)
            yield from walk_stmts(s.else_)
        elif isinstance(s, Case):
            for item in s.items:
                yield from walk_stmts(item.body)
            if s.default is not None:
                yield from walk_stmts(s.default)


def stmt_exprs(s: Stmt) -> Iterator[Expr]:
    """Expressions directly owned by a statement (not by nested statements)."""
    if isinstance(s, Assign):
        yield s.value
        if isinstance(s.target, Index):
            yield s.target.index
        elif isinstance(s.target, MemRead):
            yield s.target.addr
    elif isinstance(s, If):
        yield s.cond
    elif isinstance(s, Case):
        yield s.subject
        for item in s.items:
            yield from item.values


# ---------------------------------------------------------------------------
# Module-level items


@dataclass(eq=False)
class ContAssign:
    target: Signal
    value: Expr
    loc: SourceLoc | None = None


@dataclass(eq=False)
class AlwaysComb:
    body: list[Stmt]
    loc: SourceLoc | None = None
    label: str | None = None


@dataclass(eq=False)
class AlwaysFF:
    clock: Signal
    reset: Signal | None
    async_reset: bool
    reset_body: list[Stmt]
    body: list[Stmt]
    loc: SourceLoc | None = None
    label: str | None = None
    negedge: bool = False  # clocked on the falling edge
    reset_active_low: bool = False

    def reset_active(self, value: int) -> bool:
        return (value == 0) if self.reset_active_low else (value != 0)


@dataclass(eq=False)
class Instance:
    name: str
    module: Module
    conns: dict[str, Expr]  # port name -> parent expression (a Ref for outputs)
    loc: SourceLoc | None = None
    params: dict[str, ParamValue] = field(default_factory=dict)  # extern modules: #(...)

    def output_signal(self, port: str) -> Signal:
        ref = self.conns[port]
        assert isinstance(ref, Ref)
        return ref.sig


Item = ContAssign | AlwaysComb | AlwaysFF | Instance


@dataclass(frozen=True)
class SizedParam:
    """A parameter value printed as a sized literal, e.g. ``UInt[64](0x1F)`` -> ``64'h1f``."""

    value: int
    width: int


ParamValue = int | float | str | SizedParam


@dataclass(eq=False)
class Function:
    name: str
    args: list[Signal]
    result: Signal  # the implicit variable named after the function
    locals: list[Signal]
    body: list[Stmt]
    doc: str | None = None
    loc: SourceLoc | None = None
    table: tuple[int, ...] | None = None  # a ROM: result = table[arg] (0 when out of range)

    @property
    def ret_type(self) -> HWType:
        return self.result.htype


@dataclass(eq=False)
class Module:
    name: str
    ports: list[Signal] = field(default_factory=list)
    signals: list[Signal] = field(default_factory=list)
    items: list[Item] = field(default_factory=list)
    functions: list[Function] = field(default_factory=list)
    constants: dict[str, Const] = field(default_factory=dict)  # localparams by name
    doc: str | None = None
    loc: SourceLoc | None = None
    extern: bool = False  # defined outside the design (vendor primitive / IP); body = model
    params: dict[str, ParamValue] = field(default_factory=dict)  # extern parameter defaults
    has_model: bool = False  # an extern with @comb / @seq simulation logic

    @property
    def inputs(self) -> list[Signal]:
        return [p for p in self.ports if p.kind is SigKind.INPUT]

    @property
    def data_inputs(self) -> list[Signal]:
        return [p for p in self.inputs if p.role is Role.DATA]

    @property
    def outputs(self) -> list[Signal]:
        return [p for p in self.ports if p.kind is SigKind.OUTPUT]

    @property
    def inouts(self) -> list[Signal]:
        return [p for p in self.ports if p.kind is SigKind.INOUT]

    @property
    def clocks(self) -> list[Signal]:
        return [p for p in self.ports if p.role is Role.CLOCK]

    @property
    def resets(self) -> list[Signal]:
        return [p for p in self.ports if p.role is Role.RESET]

    @property
    def clock(self) -> Signal | None:
        return next((p for p in self.ports if p.role is Role.CLOCK), None)

    @property
    def reset(self) -> Signal | None:
        return next((p for p in self.ports if p.role is Role.RESET), None)

    def port(self, name: str) -> Signal:
        for p in self.ports:
            if p.name == name:
                return p
        raise KeyError(name)


@dataclass(eq=False)
class Design:
    modules: list[Module]  # dependency order: submodules first
    source: str = "<input>"

    def module(self, name: str) -> Module:
        for m in self.modules:
            if m.name == name:
                return m
        raise KeyError(name)

    @property
    def top(self) -> Module:
        return self.modules[-1]
