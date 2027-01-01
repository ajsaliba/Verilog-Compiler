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
from ..hwtypes import BOOL, HWType, MemType, fits, signed_bits, unsigned_bits

DSL_MODULES = {"py2verilog", "py2verilog.hdl"}
DSL_NAMES = {
    "UInt", "SInt", "Bool", "Input", "Output", "InOut", "Reg", "Wire", "Mem", "Rom", "Clock",
    "Reset", "AsyncReset", "ResetN", "AsyncResetN", "Param", "module", "Module", "Extern",
    "comb", "seq", "cat", "rep", "reduce_or", "reduce_and", "reduce_xor", "clog2", "popcount",
    "tristate", "pin",
}  # fmt: skip
ENUM_BASES = {"Enum", "IntEnum"}
RESET_KINDS = {"reset", "async_reset", "reset_n", "async_reset_n"}
MAX_TABLE = 1 << 20  # elements a compile-time table / comprehension may hold

Value = Any  # a compile-time value: int, str or a (nested) tuple of them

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
    extern: bool = False
    params: dict[str, ast.AnnAssign] = field(default_factory=dict)  # ``NAME: Param = default``


@dataclass
class Table:
    """A global tuple / string constant: a lookup table (ROM) when indexed by a signal."""

    name: str
    values: tuple[Any, ...]  # ints, or tuples of equal length for a 2-D table
    elem: HWType
    node: ast.AST
    text: str | None = None  # the original string, for string constants
    raw: Any = None  # the Python value (strings kept) seen by constant expressions

    @property
    def shape(self) -> tuple[int, ...] | None:
        """Dimensions of a rectangular table (None if its rows differ in length)."""
        return _shape(self.values)

    @property
    def flat(self) -> tuple[int, ...]:
        return tuple(_leaves(self.values))


@dataclass
class SignalDecl:
    """A parsed declaration annotation such as ``Input[UInt[8]]``."""

    kind: str  # input | output | inout | reg | wire | mem | clock | param | <RESET_KINDS>
    type: HWType | MemType


@dataclass
class Program:
    filename: str
    source: str
    tree: ast.Module = field(init=False)
    diag: Diagnostics = field(init=False)
    constants: dict[str, int] = field(default_factory=dict)  # globals + current module params
    global_constants: dict[str, int] = field(default_factory=dict)
    tables: dict[str, Table] = field(default_factory=dict)
    enums: dict[str, EnumDef] = field(default_factory=dict)
    module_defs: dict[str, ModuleDef] = field(default_factory=dict)
    helper_defs: dict[str, ast.FunctionDef] = field(default_factory=dict)
    aliases: dict[str, str] = field(default_factory=dict)  # local name -> DSL name
    module_aliases: set[str] = field(default_factory=set)  # e.g. ``import py2verilog as hw``
    pins_node: ast.Dict | None = None  # the ``PINS = {...}`` board constraints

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
        self.global_constants = dict(self.constants)

    def _check_name(self, name: str, node: ast.AST) -> None:
        if (
            name in self.constants
            or name in self.tables
            or name in self.enums
            or name in self.module_defs
            or name in self.helper_defs
        ):
            raise self.error(f"'{name}' is defined more than once", node)

    def _collect_constant(self, stmt: ast.Assign | ast.AnnAssign) -> None:
        targets = stmt.targets if isinstance(stmt, ast.Assign) else [stmt.target]
        if (
            stmt.value is not None
            and len(targets) == 1
            and isinstance(targets[0], ast.Tuple)
            and all(isinstance(e, ast.Name) for e in targets[0].elts)
        ):
            self._collect_unpacking(targets[0], stmt.value, stmt)
            return
        if stmt.value is None or len(targets) != 1 or not isinstance(targets[0], ast.Name):
            self.warn("ignoring top-level assignment that is not `NAME = <integer>`", stmt)
            return
        name = targets[0].id
        if name == "PINS" and isinstance(stmt.value, ast.Dict):
            self.pins_node = stmt.value
            return
        rom_type: HWType | None = None
        if (
            isinstance(stmt, ast.AnnAssign)
            and isinstance(stmt.annotation, ast.Subscript)
            and self.dsl_name(stmt.annotation.value) == "Rom"
        ):
            rom_type = self.eval_type(stmt.annotation.slice, f"the elements of '{name}'")
        try:
            value = self.const_value(stmt.value)
        except CompileError:
            if rom_type is not None:
                raise
            self.warn(f"ignoring global '{name}': its value is not a compile-time integer", stmt)
            return
        self._check_name(name, stmt)
        if isinstance(value, int) and rom_type is None:
            self.constants[name] = value
            return
        if isinstance(value, int):
            raise self.error(f"table '{name}' must be a tuple, list or string", stmt.value)
        self.tables[name] = self.make_table(name, value, stmt.value, rom_type)

    def _collect_unpacking(self, target: ast.Tuple, value_node: ast.expr, stmt: ast.stmt) -> None:
        """``A, B, C = range(3)`` / ``LO, HI = 10, 20``: several global constants at once."""
        try:
            values = self.const_value(value_node)
        except CompileError:
            self.warn(
                "ignoring top-level unpacking: its value is not a compile-time sequence", stmt
            )
            return
        if not isinstance(values, tuple | str) or len(values) != len(target.elts):
            raise self.error(f"cannot unpack this value into {len(target.elts)} names", stmt)
        for name_node, value in zip(target.elts, values, strict=True):
            assert isinstance(name_node, ast.Name)
            self._check_name(name_node.id, name_node)
            if isinstance(value, int):
                self.constants[name_node.id] = value
            else:
                self.tables[name_node.id] = self.make_table(name_node.id, value, name_node)

    def make_table(
        self, name: str, value: Value, node: ast.AST, elem: HWType | None = None
    ) -> Table:
        """Check a compile-time sequence and give its elements a hardware type."""
        text = value if isinstance(value, str) else None
        values = _codes(value)
        if not values:
            raise self.error(f"table '{name}' is empty", node)
        leaves = list(_leaves(values))
        if any(not isinstance(v, int) for v in leaves):
            raise self.error(f"table '{name}' may only contain integers", node)
        lo, hi = min(leaves), max(leaves)
        if elem is None:
            elem = (
                HWType(max(signed_bits(lo), signed_bits(hi)), True)
                if lo < 0
                else HWType(unsigned_bits(hi))
            )
        elif not (fits(lo, elem) and fits(hi, elem)):
            bad = lo if not fits(lo, elem) else hi
            raise self.error(f"table '{name}' holds {bad}, which does not fit {elem}", node)
        return Table(name, values, elem, node, text, raw=value)

    def _collect_class(self, node: ast.ClassDef) -> None:
        bases = {self.base_name(b) for b in node.bases}
        if bases & ENUM_BASES:
            self._check_name(node.name, node)
            self.enums[node.name] = self._collect_enum(node)
        elif "Module" in bases or "Extern" in bases:
            self._check_name(node.name, node)
            mdef = ModuleDef(node.name, node, is_class=True, extern="Extern" in bases)
            for stmt in node.body:
                if (
                    isinstance(stmt, ast.AnnAssign)
                    and isinstance(stmt.target, ast.Name)
                    and self._is_param(stmt.annotation)
                ):
                    if stmt.value is None:
                        raise self.error(
                            f"parameter '{stmt.target.id}' needs a default value", stmt
                        )
                    mdef.params[stmt.target.id] = stmt
            self.module_defs[node.name] = mdef
        else:
            self.warn(
                f"ignoring class '{node.name}': only `Module` subclasses and `IntEnum`s are hardware",
                node,
            )

    def _is_param(self, node: ast.expr) -> bool:
        if isinstance(node, ast.Subscript):
            node = node.value
        return self.dsl_name(node) == "Param"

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
        elif (
            isinstance(node, ast.Attribute)
            and isinstance(node.value, ast.Name)
            and node.value.id in self.module_aliases
        ):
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

    def const_eval(self, node: ast.expr, local: dict[str, Value] | None = None) -> int:
        """Evaluate a compile-time integer expression."""
        value = self._const(node, local or {})
        if isinstance(value, bool):
            return int(value)
        if not isinstance(value, int):
            raise self.error("expected a compile-time integer", node)
        return value

    def const_value(self, node: ast.expr, local: dict[str, Value] | None = None) -> Value:
        """Evaluate a compile-time value: an integer, a string or a (nested) tuple."""
        value = self._const(node, local or {})
        return int(value) if isinstance(value, bool) else value

    def const_sequence(self, node: ast.expr) -> tuple[Any, ...] | None:
        """The value of ``node`` if it is a compile-time sequence (strings become codes)."""
        try:
            value = self.const_value(node)
        except CompileError:
            return None
        return _codes(value) if isinstance(value, str | tuple) else None

    def table_ref(self, node: ast.expr) -> Table | None:
        if isinstance(node, ast.Name) and node.id in self.tables and node.id not in self.constants:
            return self.tables[node.id]
        return None

    def _iterate(self, node: ast.expr, local: dict[str, Value]) -> tuple[Any, ...]:
        value = self._const(node, local)
        if isinstance(value, str):
            return tuple(value)
        if not isinstance(value, tuple):
            raise self.error("expected a compile-time sequence (range, tuple or string)", node)
        return value

    def _comprehension(
        self, gens: list[ast.comprehension], elt: ast.expr, local: dict[str, Value]
    ) -> tuple[Any, ...]:
        out: list[Any] = []

        def run(i: int, scope: dict[str, Value]) -> None:
            if i == len(gens):
                out.append(self._const(elt, scope))
                if len(out) > MAX_TABLE:
                    raise self.error(f"comprehension has more than {MAX_TABLE} elements", elt)
                return
            g = gens[i]
            if g.is_async:
                raise self.error("async comprehensions are not supported", g.iter)
            names = _target_names(g.target)
            if names is None:
                raise self.error("comprehension variables must be names", g.target)
            for item in self._iterate(g.iter, scope):
                inner = dict(scope)
                if len(names) == 1:
                    inner[names[0]] = item
                else:
                    if not isinstance(item, tuple) or len(item) != len(names):
                        raise self.error("cannot unpack this value", g.target)
                    inner.update(zip(names, item, strict=True))
                if all(self._const(c, inner) for c in g.ifs):
                    run(i + 1, inner)

        run(0, local)
        return tuple(out)

    def _const(self, node: ast.expr, local: dict[str, Value]) -> Any:
        if isinstance(node, ast.Constant):
            if isinstance(node.value, bool | int | str):
                return node.value
            if isinstance(node.value, bytes):
                return tuple(node.value)
            raise self.error(f"{type(node.value).__name__} values have no hardware meaning", node)
        if isinstance(node, ast.Name):
            if node.id in local:
                return local[node.id]
            if node.id in self.constants:
                return self.constants[node.id]
            if node.id in self.tables:
                return self.tables[node.id].raw
            raise self.error(f"'{node.id}' is not a compile-time constant", node)
        if isinstance(node, ast.Tuple | ast.List):
            if any(isinstance(e, ast.Starred) for e in node.elts):
                out: list[Any] = []
                for e in node.elts:
                    if isinstance(e, ast.Starred):
                        out.extend(self._iterate(e.value, local))
                    else:
                        out.append(self._const(e, local))
                return tuple(out)
            return tuple(self._const(e, local) for e in node.elts)
        if isinstance(node, ast.ListComp | ast.GeneratorExp):
            return self._comprehension(node.generators, node.elt, local)
        if isinstance(node, ast.Subscript):
            base = self._const(node.value, local)
            if isinstance(base, tuple | str):
                if isinstance(node.slice, ast.Slice):
                    parts = [
                        None if b is None else self.const_eval(b, local)
                        for b in (node.slice.lower, node.slice.upper, node.slice.step)
                    ]
                    return base[parts[0] : parts[1] : parts[2]]
                i = self.const_eval(node.slice, local)
                if not -len(base) <= i < len(base):
                    raise self.error(f"index {i} is out of range for {len(base)} elements", node)
                return base[i]
            raise self.error("only tables and strings can be indexed at compile time", node)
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
            if not isinstance(v, int):
                raise self.error("unary operators need an integer operand", node)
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
                r = _BINOPS[type(node.op)](a, b)
            except (ZeroDivisionError, ValueError, TypeError) as exc:
                raise self.error(f"constant expression failed: {exc}", node) from None
            if isinstance(r, tuple | str) and len(r) > MAX_TABLE:
                raise self.error(f"sequence has more than {MAX_TABLE} elements", node)
            return r
        if isinstance(node, ast.Compare):
            left = self._const(node.left, local)
            for op, right_node in zip(node.ops, node.comparators, strict=True):
                right = self._const(right_node, local)
                if isinstance(op, ast.In | ast.NotIn):
                    if not isinstance(right, tuple | str):
                        raise self.error("'in' needs a sequence", right_node)
                    ok = (left in right) == isinstance(op, ast.In)
                elif type(op) in _CMPOPS:
                    try:
                        ok = _CMPOPS[type(op)](left, right)
                    except TypeError as exc:
                        raise self.error(f"constant comparison failed: {exc}", node) from None
                else:
                    break
                if not ok:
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
            return self._const_call(node, local)
        raise self.error("expected a compile-time integer expression", node)

    def _const_call(self, node: ast.Call, local: dict[str, Value]) -> Any:
        fname = self.dsl_or_name(node.func)
        if node.keywords:
            raise self.error("keyword arguments are not supported in constant expressions", node)
        if (
            isinstance(node.func, ast.Attribute)
            and node.func.attr == "bit_length"
            and not node.args
        ):
            return int(self._const(node.func.value, local)).bit_length()
        if fname == "len" and len(node.args) == 1:
            try:
                seq = self._const(node.args[0], local)
            except CompileError:
                return self.type_of_len_arg(node.args[0])
            if isinstance(seq, tuple | str):
                return len(seq)
            raise self.error("len() needs a sequence or a signal", node)
        if fname in ("tuple", "list") and len(node.args) <= 1:
            return self._iterate(node.args[0], local) if node.args else ()
        if (
            fname in ("sum", "min", "max", "reversed", "sorted", "any", "all")
            and len(node.args) == 1
        ):
            first = self._const(node.args[0], local)
            if isinstance(first, tuple | str):
                seq = tuple(first)
                if not seq and fname in ("min", "max"):
                    raise self.error(f"{fname}() of an empty sequence", node)
                if fname == "reversed":
                    return tuple(reversed(seq))
                if fname == "sorted":
                    return tuple(sorted(seq))
                if fname in ("any", "all"):
                    return int(any(seq) if fname == "any" else all(seq))
                if fname == "sum":
                    return sum(seq)
                return min(seq) if fname == "min" else max(seq)
        args = [self._const(a, local) for a in node.args]
        if fname == "range" and 1 <= len(args) <= 3 and all(isinstance(a, int) for a in args):
            if len(args) == 3 and args[2] == 0:
                raise self.error("range() step must not be zero", node)
            r = range(*args)
            if len(r) > MAX_TABLE:
                raise self.error(f"range has more than {MAX_TABLE} elements", node)
            return tuple(r)
        if fname == "ord" and len(args) == 1 and isinstance(args[0], str) and len(args[0]) == 1:
            return ord(args[0])
        if fname == "chr" and len(args) == 1 and isinstance(args[0], int):
            return chr(args[0])
        if any(not isinstance(a, int) for a in args):
            raise self.error("expected integer arguments", node)
        if fname == "clog2" and len(args) == 1:
            return max(1, (args[0] - 1).bit_length())
        if fname in ("min", "max") and args:
            return min(args) if fname == "min" else max(args)
        if fname == "abs" and len(args) == 1:
            return abs(args[0])
        if fname in ("int", "bool") and len(args) == 1:
            return int(args[0]) if fname == "int" else int(bool(args[0]))
        raise self.error("expected a compile-time integer expression", node)

    def param_value(self, node: ast.expr, local: dict[str, Value] | None = None) -> ir.ParamValue:
        """A module parameter: an integer, a string (externs) or a sized ``UInt[n](v)``."""
        if isinstance(node, ast.Constant) and isinstance(node.value, str | float):
            return node.value
        table = self.table_ref(node)
        if table is not None and table.text is not None:
            return table.text
        if (
            isinstance(node, ast.Call)
            and isinstance(node.func, ast.Subscript)
            and self.dsl_name(node.func.value) in ("UInt", "SInt")
            and len(node.args) == 1
        ):
            t = self.eval_type(node.func)
            return ir.SizedParam(
                self.const_eval(node.args[0], local) & ((1 << t.width) - 1), t.width
            )
        return self.const_eval(node, local)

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
        if simple in ("Reset", "AsyncReset", "ResetN", "AsyncResetN"):
            kind = {"Reset": "reset", "AsyncReset": "async_reset", "ResetN": "reset_n"}
            return SignalDecl(kind.get(simple, "async_reset_n"), BOOL)
        if self._is_param(node):
            return SignalDecl("param", BOOL)
        if isinstance(node, ast.Subscript):
            wrapper = self.dsl_name(node.value)
            if wrapper in ("Input", "Output", "InOut", "Reg", "Wire"):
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
            hint="declare Input[T], Output[T], InOut[T], Reg[T], Wire[T], Mem[T, depth], Param, "
            "Clock, Reset, AsyncReset, ResetN or AsyncResetN",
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


def _codes(value: Value) -> Any:
    """Strings become tuples of character codes (recursively)."""
    if isinstance(value, str):
        return tuple(ord(c) for c in value)
    if isinstance(value, tuple):
        return tuple(_codes(v) for v in value)
    return value


def _leaves(values: Any) -> Any:
    if isinstance(values, tuple):
        for v in values:
            yield from _leaves(v)
    else:
        yield values


def _shape(values: Any) -> tuple[int, ...] | None:
    if not isinstance(values, tuple):
        return ()
    if not values:
        return None
    inner = {_shape(v) for v in values}
    if len(inner) != 1:
        return None
    (sub,) = inner
    return None if sub is None else (len(values), *sub)


def _target_names(t: ast.expr) -> list[str] | None:
    if isinstance(t, ast.Name):
        return [t.id]
    if isinstance(t, ast.Tuple) and all(isinstance(e, ast.Name) for e in t.elts):
        return [e.id for e in t.elts]  # type: ignore[attr-defined]
    return None
