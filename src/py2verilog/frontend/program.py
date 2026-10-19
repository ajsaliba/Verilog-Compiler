"""Whole-script view: global constants, enums, modules and helper functions.

The script is parsed with :mod:`ast` and never executed. Top-level statements are
classified here; module bodies are lowered on demand by :mod:`.modules`.
"""

from __future__ import annotations

import ast
import operator
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from .. import ir
from ..errors import CompileError, Diagnostics
from ..hwtypes import BOOL, HWType, MemType, unsigned_bits

DSL_MODULES = {"py2verilog", "py2verilog.hdl"}
DSL_NAMES = {
    "UInt", "SInt", "Bool", "Input", "Output", "Reg", "Wire", "Mem", "Clock", "Reset",
    "AsyncReset", "module", "Module", "comb", "seq", "cat", "rep", "reduce_or",
    "reduce_and", "reduce_xor", "clog2",
}  # fmt: skip
ENUM_BASES = {"Enum", "IntEnum"}

_BINOPS: dict[type, Callable[[int, int], int]] = {
    ast.Add: operator.add,
    ast.Sub: operator.sub,
    ast.Mult: operator.mul,
    ast.FloorDiv: operator.floordiv,
    ast.Mod: operator.mod,
    ast.Pow: operator.pow,
    ast.LShift: operator.lshift,
    ast.RShift: operator.rshift,
    ast.BitAnd: operator.and_,
    ast.BitOr: operator.or_,
    ast.BitXor: operator.xor,
}
_CMPOPS: dict[type, Callable[[int, int], bool]] = {
    ast.Eq: operator.eq,
    ast.NotEq: operator.ne,
    ast.Lt: operator.lt,
    ast.LtE: operator.le,
    ast.Gt: operator.gt,
    ast.GtE: operator.ge,
}


@dataclass
class EnumDef:
    name: str
    members: dict[str, int]
    type: HWType
    node: ast.ClassDef


@dataclass
class ModuleDef:
    name: str
    node: ast.FunctionDef | ast.ClassDef
    is_class: bool


@dataclass
class SignalDecl:
    """A parsed declaration annotation such as ``Input[UInt[8]]``."""

    kind: str  # input | output | reg | wire | mem | clock | reset | async_reset
    type: HWType | MemType


@dataclass
class Program:
    filename: str
    source: str
    tree: ast.Module = field(init=False)
    diag: Diagnostics = field(init=False)
    constants: dict[str, int] = field(default_factory=dict)
    enums: dict[str, EnumDef] = field(default_factory=dict)
    module_defs: dict[str, ModuleDef] = field(default_factory=dict)
    helper_defs: dict[str, ast.FunctionDef] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)  # local name -> DSL name
    module_aliases: set[str] = field(default_factory=set)  # e.g. ``import py2verilog as hw``

    def __post_init__(self) -> None:
        self.diag = Diagnostics(self.filename, self.source)
        try:
            self.tree = ast.parse(self.source, filename=self.filename)
        except SyntaxError as exc:
            raise self.diag.attach_source(
                CompileError(
                    f"invalid Python syntax: {exc.msg}",
                    self.diag.loc(_FakeNode(exc.lineno or 1, (exc.offset or 1) - 1)),
                )
            ) from None
        self._collect()

    # ------------------------------------------------------------------ errors

    def error(
        self, message: str, node: ast.AST | None = None, hint: str | None = None
    ) -> CompileError:
        return self.diag.error(message, node, hint)

    def warn(self, message: str, node: ast.AST | None = None) -> None:
        self.diag.warn(message, node)

    # ------------------------------------------------------------- collection

    def _collect(self) -> None:
        for stmt in self.tree.body:
            if isinstance(stmt, ast.ImportFrom):
                if stmt.module in DSL_MODULES:
                    for alias in stmt.names:
                        if alias.name == "*":
                            continue
                        self.aliases[alias.asname or alias.name] = alias.name
            elif isinstance(stmt, ast.Import):
                for alias in stmt.names:
                    if alias.name in DSL_MODULES:
                        self.module_aliases.add(alias.asname or alias.name)
            elif isinstance(stmt, ast.Assign | ast.AnnAssign):
                self._collect_constant(stmt)
            elif isinstance(stmt, ast.ClassDef):
                self._collect_class(stmt)
            elif isinstance(stmt, ast.FunctionDef):
                self._collect_function(stmt)
            elif isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                continue  # docstring
            elif isinstance(stmt, ast.If) and _is_main_guard(stmt):
                continue
            elif isinstance(stmt, ast.AsyncFunctionDef):
                raise self.error("async functions cannot be compiled to hardware", stmt)
            else:
                self.warn(f"ignoring top-level statement ({type(stmt).__name__})", stmt)

    def _check_name(self, name: str, node: ast.AST) -> None:
        if (
            name in self.constants
            or name in self.enums
            or name in self.module_defs
            or name in self.helper_defs
        ):
            raise self.error(f"'{name}' is defined more than once", node)

    def _collect_constant(self, stmt: ast.Assign | ast.AnnAssign) -> None:
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        if stmt.value is None or len(targets) != 1 or not isinstance(targets[0], ast.Name):
            self.warn("ignoring top-level assignment that is not `NAME = <integer>`", stmt)
            return
        name = targets[0].id
        try:
            value = self.const_eval(stmt.value)
        except CompileError:
            self.warn(f"ignoring global '{name}': its value is not a compile-time integer", stmt)
            return
        self._check_name(name, stmt)
        self.constants[name] = value

    def _collect_class(self, node: ast.ClassDef) -> None:
        bases = {self.base_name(b) for b in node.bases}
        if bases & ENUM_BASES:
            self._check_name(node.name, node)
            self.enums[node.name] = self._collect_enum(node)
        elif "Module" in bases:
            self._check_name(node.name, node)
            self.module_defs[node.name] = ModuleDef(node.name, node, is_class=True)
        else:
            self.warn(
                f"ignoring class '{node.name}': only `Module` subclasses and `IntEnum`s are hardware",
                node,
            )

    def _collect_enum(self, node: ast.ClassDef) -> EnumDef:
        members: dict[str, int] = {}
        next_value = 0
        for stmt in node.body:
            if isinstance(stmt, ast.Expr) and isinstance(stmt.value, ast.Constant):
                continue
            if not (
                isinstance(stmt, ast.Assign)
                and len(stmt.targets) == 1
                and isinstance(stmt.targets[0], ast.Name)
            ):
                raise self.error("enum bodies may only contain `NAME = value` members", stmt)
            value_node = stmt.value
            if isinstance(value_node, ast.Call) and self.dsl_or_name(value_node.func) == "auto":
                value = next_value
            else:
                value = self.const_eval(value_node)
            if value < 0:
                raise self.error("enum values must be non-negative", stmt)
            members[stmt.targets[0].id] = value
            next_value = value + 1
        if not members:
            raise self.error(f"enum '{node.name}' has no members", node)
        width = unsigned_bits(max(members.values()))
        return EnumDef(node.name, members, HWType(width, False, enum=node.name), node)

    def _collect_function(self, node: ast.FunctionDef) -> None:
        decorators = [self.dsl_or_name(d) for d in node.decorator_list]
        self._check_name(node.name, node)
        if "module" in decorators:
            self.module_defs[node.name] = ModuleDef(node.name, node, is_class=False)
        elif decorators:
            raise self.error(f"unsupported decorator on '{node.name}'", node.decorator_list[0])
        else:
            self.helper_defs[node.name] = node

    # ----------------------------------------------------------- name lookup

    def dsl_name(self, node: ast.expr) -> str | None:
        """The DSL primitive a node refers to (``UInt``, ``cat``, ...), if any."""
        if isinstance(node, ast.Name):
            if node.id in self.aliases:
                return self.aliases[node.id]
            if node.id in DSL_NAMES and node.id not in self.constants:
                return node.id
        elif isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            if node.value.id in self.module_aliases:
                return node.attr
        return None

    def dsl_or_name(self, node: ast.expr) -> str | None:
        name = self.dsl_name(node)
        if name:
            return name
        if isinstance(node, ast.Name):
            return node.id
        if isinstance(node, ast.Attribute):
            return node.attr
        if isinstance(node, ast.Call):
            return self.dsl_or_name(node.func)
        return None

    def base_name(self, node: ast.expr) -> str | None:
        return self.dsl_or_name(node)

    # ----------------------------------------------------- constant folding

    def const_eval(self, node: ast.expr, local: dict[str, int] | None = None) -> int:
        """Evaluate a compile-time integer expression."""
        value = self._const(node, local or {})
        if isinstance(value, bool):
            return int(value)
        if not isinstance(value, int):
            raise self.error("expected a compile-time integer", node)
        return value

    def _const(self, node: ast.expr, local: dict[str, int]) -> Any:
        if isinstance(node, ast.Constant) and isinstance(node.value, int):
            return node.value
        if isinstance(node, ast.Name):
            if node.id in local:
                return local[node.id]
            if node.id in self.constants:
                return self.constants[node.id]
            raise self.error(f"'{node.id}' is not a compile-time constant", node)
        if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
            enum = self.enums.get(node.value.id)
            if enum and node.attr in enum.members:
                return enum.members[node.attr]
            if node.attr == "value" and isinstance(node.value, ast.Attribute):
                return self._const(node.value, local)
        if isinstance(node, ast.Attribute) and node.attr == "value":
            return self._const(node.value, local)
        if isinstance(node, ast.UnaryOp):
            v = self._const(node.operand, local)
            if isinstance(node.op, ast.USub):
                return -v
            if isinstance(node.op, ast.UAdd):
                return +v
            if isinstance(node.op, ast.Invert):
                return ~v
            if isinstance(node.op, ast.Not):
                return int(not v)
        if isinstance(node, ast.BinOp) and type(node.op) in _BINOPS:
            a, b = self._const(node.left, local), self._const(node.right, local)
            try:
                return _BINOPS[type(node.op)](a, b)
            except (ZeroDivisionError, ValueError) as exc:
                raise self.error(f"constant expression failed: {exc}", node) from None
        if isinstance(node, ast.Compare):
            left = self._const(node.left, local)
            for op, right_node in zip(node.ops, node.comparators, strict=True):
                if type(op) not in _CMPOPS:
                    break
                right = self._const(right_node, local)
                if not _CMPOPS[type(op)](left, right):
                    return 0
                left = right
            else:
                return 1
        if isinstance(node, ast.BoolOp):
            values = [self._const(v, local) for v in node.values]
            return int(all(values) if isinstance(node.op, ast.And) else any(values))
        if isinstance(node, ast.IfExp):
            return self._const(node.body if self._const(node.test, local) else node.orelse, local)
        if isinstance(node, ast.Call):
            fname = self.dsl_or_name(node.func)
            args = [self._const(a, local) for a in node.args]
            if isinstance(node.func, ast.Attribute) and node.func.attr == "bit_length" and not args:
                return int(self._const(node.func.value, local)).bit_length()
            if fname == "clog2" and len(args) == 1:
                return max(1, (args[0] - 1).bit_length())
            if fname in ("min", "max") and args:
                return min(args) if fname == "min" else max(args)
            if fname == "abs" and len(args) == 1:
                return abs(args[0])
            if fname == "int" and len(args) == 1:
                return int(args[0])
            if fname == "len" and len(node.args) == 1:
                return self.type_of_len_arg(node.args[0])
        raise self.error("expected a compile-time integer expression", node)

    def type_of_len_arg(self, node: ast.expr) -> int:
        raise self.error("len() of a signal is only available inside module bodies", node)

    # ----------------------------------------------------------- annotations

    def eval_type(self, node: ast.expr | None, what: str = "value") -> HWType:
        """Evaluate a value type: ``UInt[8]``, ``SInt[W]``, ``Bool`` or an enum."""
        if node is None:
            raise self.error(f"missing type annotation for {what}")
        name = self.dsl_name(node)
        if name == "Bool" or (isinstance(node, ast.Name) and node.id == "bool"):
            return BOOL
        if isinstance(node, ast.Subscript):
            family = self.dsl_name(node.value)
            if family in ("UInt", "SInt"):
                width = self.const_eval(node.slice)
                if width < 1:
                    raise self.error(f"bit width must be at least 1, got {width}", node)
                return HWType(width, family == "SInt")
        if isinstance(node, ast.Name) and node.id in self.enums:
            return self.enums[node.id].type
        if isinstance(node, ast.Constant) and node.value is None:
            raise self.error(f"{what} has no hardware type (annotated as None)", node)
        raise self.error(
            f"unsupported type annotation for {what}",
            node,
            hint="use UInt[n], SInt[n], Bool or an IntEnum",
        )

    def eval_decl(self, node: ast.expr) -> SignalDecl:
        """Evaluate a class-level declaration annotation (``Input[UInt[8]]``, ``Clock``...)."""
        simple = self.dsl_name(node)
        if simple == "Clock":
            return SignalDecl("clock", BOOL)
        if simple == "Reset":
            return SignalDecl("reset", BOOL)
        if simple == "AsyncReset":
            return SignalDecl("async_reset", BOOL)
        if isinstance(node, ast.Subscript):
            wrapper = self.dsl_name(node.value)
            if wrapper in ("Input", "Output", "Reg", "Wire"):
                return SignalDecl(wrapper.lower(), self.eval_type(node.slice, f"{wrapper}[...]"))
            if wrapper == "Mem":
                if not (isinstance(node.slice, ast.Tuple) and len(node.slice.elts) == 2):
                    raise self.error("memories are declared as Mem[<type>, <depth>]", node)
                elem = self.eval_type(node.slice.elts[0], "memory word")
                depth = self.const_eval(node.slice.elts[1])
                if depth < 1:
                    raise self.error("memory depth must be positive", node)
                return SignalDecl("mem", MemType(elem, depth))
        raise self.error(
            "unsupported declaration",
            node,
            hint="declare Input[T], Output[T], Reg[T], Wire[T], Mem[T, depth], Clock, Reset or AsyncReset",
        )

    def eval_returns(self, node: ast.expr | None, fname: str) -> list[tuple[str, HWType]]:
        """Output ports of a function module from its return annotation."""
        if node is None:
            raise self.error(f"module '{fname}' needs a return annotation describing its outputs")
        if isinstance(node, ast.Dict):
            outs: list[tuple[str, HWType]] = []
            for k, v in zip(node.keys, node.values, strict=True):
                if not (isinstance(k, ast.Constant) and isinstance(k.value, str)):
                    raise self.error("output names must be string literals", k or node)
                outs.append((k.value, self.eval_type(v, f"output '{k.value}'")))
            if not outs:
                raise self.error("a module needs at least one output", node)
            return outs
        if (
            isinstance(node, ast.Subscript)
            and isinstance(node.value, ast.Name)
            and node.value.id in ("tuple", "Tuple")
        ):
            elts = node.slice.elts if isinstance(node.slice, ast.Tuple) else [node.slice]
            return [(f"out{i}", self.eval_type(e, f"output {i}")) for i, e in enumerate(elts)]
        return [("out", self.eval_type(node, "the return value"))]

    # --------------------------------------------------------------- enums

    def enum_const(self, enum: str, member: str, node: ast.AST) -> ir.Const:
        e = self.enums[enum]
        if member not in e.members:
            raise self.error(f"enum '{enum}' has no member '{member}'", node)
        return ir.Const(e.type, e.members[member], name=f"{enum}_{member}")


class _FakeNode(ast.AST):
    def __init__(self, lineno: int, col: int) -> None:
        super().__init__()
        self.lineno = lineno
        self.col_offset = max(0, col)


def _is_main_guard(stmt: ast.If) -> bool:
    t = stmt.test
    return (
        isinstance(t, ast.Compare)
        and isinstance(t.left, ast.Name)
        and t.left.id == "__name__"
        and len(t.comparators) == 1
        and isinstance(t.comparators[0], ast.Constant)
        and t.comparators[0].value == "__main__"
    )
