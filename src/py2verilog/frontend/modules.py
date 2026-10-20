"""Building IR modules and functions from module definitions and helper functions."""

from __future__ import annotations

import ast

from .. import ir
from ..errors import CompileError
from ..hwtypes import HWType, MemType, fits, wrap
from ..passes.subst import substitute
from .context import ClassInfo, Ctx, ModuleBuilder, Namer, sanitize
from .lower import CombBody, Frame, LowerError, RegionSpec, VarInfo, _writes, is_temp, lower_region
from .program import RESET_KINDS, ModuleDef, Program, Table
from .rewrite import assigned_keys, contains, eliminate_returns


def _strip_doc(body: list[ast.stmt]) -> list[ast.stmt]:
    if (
        body
        and isinstance(body[0], ast.Expr)
        and isinstance(body[0].value, ast.Constant)
        and isinstance(body[0].value.value, str)
    ):
        return body[1:]
    return body


class _ArgsFrame(Frame):
    def __init__(self, args: dict[str, ir.Signal]) -> None:
        self.args = args

    def read_var(self, name: str, node: ast.AST) -> ir.Expr | None:
        sig = self.args.get(name)
        return ir.Ref(sig.htype, sig) if sig is not None else None


class _SeqFrame(Frame):
    """Outer scope of a ``@seq`` method: the class members."""

    def __init__(self, cls: ClassInfo) -> None:
        self.cls = cls

    def read_self(self, attr: str, node: ast.AST) -> ir.Expr:
        sig = self.cls.signals.get(attr)
        if sig is None:
            raise LowerError(f"'self.{attr}' is not declared in the class body")
        if self.cls.kinds[attr] == "mem":
            raise LowerError(f"memory 'self.{attr}' must be indexed: self.{attr}[addr]")
        return ir.Ref(sig.htype, sig)

    def self_mem(self, attr: str) -> ir.Signal | None:
        if self.cls.kinds.get(attr) == "mem":
            return self.cls.signals[attr]
        return None


class Compiler:
    """Compiles module definitions on demand (submodules first)."""

    def __init__(self, program: Program) -> None:
        self.program = program
        self.modules: dict[str, ir.Module] = {}  # by Verilog name (specialisations included)
        self.order: list[ir.Module] = []
        self.functions: dict[str, ir.Function] = {}
        self.tables: dict[str, ir.Function] = {}
        self._building: list[str] = []
        self._fn_building: list[str] = []

    # ---------------------------------------------------------------- API

    def module(self, name: str, node: ast.AST | None = None,
               overrides: dict[str, ir.ParamValue] | None = None) -> ir.Module:  # fmt: skip
        """The module ``name``, specialised for ``overrides`` of its parameters.

        Parameters of an :class:`Extern` do not specialise it: they are printed on the
        instance (``#(...)``) instead, so the module is built once with its defaults.
        """
        mdef = self.program.module_defs[name]
        if mdef.extern:
            self.param_values(mdef, dict(overrides or {}), node)  # validate the names
        given = {} if mdef.extern else dict(overrides or {})
        defaults = self.param_values(mdef, {}, node)
        values = self.param_values(mdef, given, node)
        changed = {k: given[k] for k in mdef.params if k in given and given[k] != defaults[k]}
        vname = name + "".join(f"_{k}_{_param_suffix(v)}" for k, v in changed.items())
        if vname in self.modules:
            return self.modules[vname]
        if name in self._building:
            cycle = " -> ".join([*self._building[self._building.index(name) :], name])
            raise self.program.error(f"recursive module instantiation: {cycle}", node)
        self._building.append(name)
        p = self.program
        saved = p.constants
        p.constants = {**p.global_constants}
        p.constants.update({k: v for k, v in values.items() if isinstance(v, int)})
        try:
            if mdef.is_class:
                assert isinstance(mdef.node, ast.ClassDef)
                mod = self._build_class(mdef.node, mdef, values, vname)
            else:
                assert isinstance(mdef.node, ast.FunctionDef)
                mod = self._build_function_module(mdef.node)
        finally:
            p.constants = saved
            self._building.pop()
        self.modules[vname] = mod
        self.order.append(mod)
        return mod

    def param_values(self, mdef: ModuleDef, overrides: dict[str, ir.ParamValue],
                     node: ast.AST | None) -> dict[str, ir.ParamValue]:  # fmt: skip
        """Every parameter of a module: its default (or override), in declaration order."""
        p = self.program
        for k in overrides:
            if k not in mdef.params:
                raise p.error(f"module '{mdef.name}' has no parameter '{k}'", node)
        values: dict[str, ir.ParamValue] = {}
        scope: dict[str, object] = {}
        for k, stmt in mdef.params.items():
            assert stmt.value is not None
            v = overrides[k] if k in overrides else p.param_value(stmt.value, scope)
            if not mdef.extern and not isinstance(v, int):
                raise p.error(
                    f"parameter '{k}' of module '{mdef.name}' must be an integer "
                    "(strings and sized values are for Extern modules)",
                    node if k in overrides else stmt.value,
                )
            values[k] = v
            if isinstance(v, int):
                scope[k] = v
        return values

    def table_function(self, table: Table) -> ir.Function:
        """The ROM function reading a table (all dimensions flattened, row-major)."""
        if table.name in self.tables:
            return self.tables[table.name]
        flat = table.flat
        aw = max(1, (len(flat) - 1).bit_length())
        name = sanitize(table.name)
        addr = ir.Signal("addr", HWType(aw), ir.SigKind.ARG)
        result = ir.Signal(name, table.elem, ir.SigKind.LOCAL, procedural=True)

        def word(v: int) -> ir.Stmt:
            return ir.Assign(ir.Ref(table.elem, result), ir.Const(table.elem, v))

        items = [ir.CaseItem([ir.Const(addr.htype, i)], [word(v)]) for i, v in enumerate(flat) if v]
        body: list[ir.Stmt] = [ir.Case(ir.Ref(addr.htype, addr), items, [word(0)])]
        shape = "x".join(str(d) for d in (table.shape or (len(flat),)))
        doc = f"ROM {table.name}: {shape} words of {table.elem} (0 outside the table)"
        fn = ir.Function(name, [addr], result, [], body, doc, self.program.diag.loc(table.node),
                         table=flat)  # fmt: skip
        self.tables[table.name] = fn
        return fn

    def helper_params(self, name: str) -> list[str]:
        return [a.arg for a in self.program.helper_defs[name].args.args]

    def function(self, name: str, node: ast.AST | None = None) -> ir.Function:
        if name in self.functions:
            return self.functions[name]
        if name in self._fn_building:
            raise self.program.error(f"recursive function '{name}' cannot be synthesized", node)
        self._fn_building.append(name)
        p = self.program
        saved = p.constants
        p.constants = p.global_constants  # helpers are shared: they only see globals
        try:
            fn = self._build_function(self.program.helper_defs[name])
        finally:
            p.constants = saved
            self._fn_building.pop()
        self.functions[name] = fn
        return fn

    # ------------------------------------------------------------ helpers

    def _err(self, msg: str, node: ast.AST | None, hint: str | None = None) -> CompileError:
        return self.program.error(msg, node, hint)

    def _check_signature(self, fn: ast.FunctionDef, what: str) -> None:
        a = fn.args
        if a.vararg or a.kwarg or a.kwonlyargs or a.posonlyargs:
            raise self._err(f"{what} '{fn.name}' must use plain positional parameters", fn)
        if a.defaults:
            raise self._err(f"{what} parameters cannot have default values", a.defaults[0],
                            hint="use a global constant for compile-time parameters")  # fmt: skip

    def _connect(self, unit: ModuleBuilder, value: ir.Expr, port: ir.Signal, versions: set[ir.Signal],
                 replaced: dict[ir.Signal, ir.Signal]) -> None:  # fmt: skip
        """Make ``port`` carry the final value of a variable.

        When the value is a net created for this body (an SSA version), that net is
        renamed to the port instead of adding ``assign port = net``.
        """
        if isinstance(value, ir.Ref):
            sig = replaced.get(value.sig, value.sig)
            if sig is port:
                return
            if (
                sig in versions
                and sig in unit.module.signals
                and sig.type == port.type
                and not (port.kind is ir.SigKind.INOUT and sig.procedural)
            ):
                port.procedural = sig.procedural
                substitute(unit.module, {sig: port})
                replaced[sig] = port
                return
            value = ir.Ref(sig.htype, sig)
        unit.emit(ir.ContAssign(port, value, port.loc))

    # ------------------------------------------------------ function modules

    def _build_function_module(self, fn: ast.FunctionDef) -> ir.Module:
        p = self.program
        self._check_signature(fn, "module")
        unit = ModuleBuilder(fn.name, self, p.diag.loc(fn))
        unit.module.doc = ast.get_docstring(fn)
        ctx = Ctx(p, self, unit, where=f"module '{fn.name}'")
        inputs: dict[str, ir.Signal] = {}
        for a in fn.args.args:
            if a.arg == "self":
                raise self._err("function modules do not take `self`", a)
            t = p.eval_type(a.annotation, f"input '{a.arg}'")
            inputs[a.arg] = unit.add_port(a.arg, t, ir.SigKind.INPUT, loc=p.diag.loc(a))
        outs: list[tuple[str, ir.Signal]] = []
        for oname, t in p.eval_returns(fn.returns, fn.name):
            if oname in inputs:
                raise self._err(f"output '{oname}' has the same name as an input", fn.returns)
            port = unit.add_port(oname, t, ir.SigKind.OUTPUT, loc=p.diag.loc(fn.returns))
            outs.append((f"@{oname}", port))
        ctx.outputs = [(k, port.htype) for k, port in outs]

        body = eliminate_returns(_strip_doc(fn.body), lambda m, n: self._err(m, n))
        cb = CombBody(ctx, set(), label=fn.name)
        for name, sig in inputs.items():
            cb.env[name] = VarInfo(ir.Ref(sig.htype, sig))
        cb.run(body)

        replaced: dict[ir.Signal, ir.Signal] = {}
        for key, port in outs:
            info = cb.env.get(key)
            if info is None or not info.defined:
                what = "a value" if info is None else "a value on every path"
                raise self._err(f"module '{fn.name}' does not return {what}", fn,
                                hint="every path through the function must end in `return`")  # fmt: skip
            self._connect(unit, info.value, port, cb.versions, replaced)
        return unit.module

    # ---------------------------------------------------------- class modules

    def _build_class(self, node: ast.ClassDef, mdef: ModuleDef,
                     params: dict[str, ir.ParamValue], vname: str) -> ir.Module:  # fmt: skip
        p = self.program
        unit = ModuleBuilder(vname, self, p.diag.loc(node))
        unit.module.doc = ast.get_docstring(node)
        unit.module.extern = mdef.extern
        unit.extern = mdef.extern
        if mdef.extern:
            unit.module.params = dict(params)
        cls = ClassInfo(params={k: v for k, v in params.items() if isinstance(v, int)})
        methods: list[tuple[str, ast.FunctionDef]] = []
        for stmt in _strip_doc(node.body):
            if isinstance(stmt, ast.AnnAssign) and isinstance(stmt.target, ast.Name):
                if stmt.target.id in mdef.params:
                    continue
                self._declare(unit, cls, stmt)
            elif isinstance(stmt, ast.FunctionDef):
                kinds = {p.dsl_or_name(d) for d in stmt.decorator_list}
                kind = "comb" if "comb" in kinds else "seq" if "seq" in kinds else None
                if kind is None or len(kinds) != 1:
                    raise self._err(
                        f"method '{stmt.name}' must be decorated with exactly one of @comb / @seq",
                        stmt,
                    )
                if [a.arg for a in stmt.args.args] != ["self"]:
                    raise self._err(f"@{kind} methods take only `self`", stmt)
                methods.append((kind, stmt))
            elif isinstance(stmt, ast.Pass):
                continue
            elif isinstance(stmt, ast.Assign):
                raise self._err(
                    "declare module members with an annotation, e.g. `count: Reg[UInt[8]] = 0`",
                    stmt,
                )
            else:
                raise self._err("unsupported statement in a Module class body", stmt)
        if mdef.extern:
            unit.module.has_model = bool(methods)
        elif not methods:
            p.warn(f"module '{node.name}' has no @comb or @seq methods", node)

        ctx = Ctx(p, self, unit, cls=cls, where=f"module '{node.name}'")
        replaced: dict[ir.Signal, ir.Signal] = {}
        seq_written: set[ir.Signal] = set()
        for kind, fn in methods:
            if kind == "comb":
                self._comb_method(ctx, fn, replaced)
            else:
                seq_written |= self._seq_method(ctx, fn)
        for attr, k in cls.kinds.items():
            if k == "reg" and cls.signals[attr] not in seq_written:
                p.warn(f"register 'self.{attr}' is never assigned", node)
        return unit.module

    def _declare(self, unit: ModuleBuilder, cls: ClassInfo, stmt: ast.AnnAssign) -> None:
        p = self.program
        assert isinstance(stmt.target, ast.Name)
        attr = stmt.target.id
        if attr in cls.signals:
            raise self._err(f"'{attr}' is declared twice", stmt)
        decl = p.eval_decl(stmt.annotation)
        loc = p.diag.loc(stmt)
        reset: int | None = None
        init: tuple[int, ...] | None = None
        if stmt.value is not None and decl.kind == "mem":
            init = self._mem_init(attr, decl.type, stmt.value)  # type: ignore[arg-type]
        elif stmt.value is not None:
            if decl.kind not in ("reg", "output"):
                raise self._err(
                    f"only registers and outputs can have a reset value, not {decl.kind}s",
                    stmt.value,
                )
            assert isinstance(decl.type, HWType)
            reset = p.const_eval(stmt.value)
            if not fits(reset, decl.type):
                p.warn(
                    f"reset value {reset} does not fit {decl.type}; it will be truncated",
                    stmt.value,
                )
            reset = wrap(reset, decl.type)
        if decl.kind == "clock":
            sig = unit.add_port(attr, decl.type, ir.SigKind.INPUT, ir.Role.CLOCK, loc)  # type: ignore[arg-type]
        elif decl.kind in RESET_KINDS:
            sig = unit.add_port(attr, decl.type, ir.SigKind.INPUT, ir.Role.RESET, loc)  # type: ignore[arg-type]
            sig.async_reset = decl.kind.startswith("async")
            sig.active_low = decl.kind.endswith("_n")
        elif decl.kind == "input":
            sig = unit.add_port(attr, decl.type, ir.SigKind.INPUT, loc=loc)  # type: ignore[arg-type]
        elif decl.kind == "output":
            sig = unit.add_port(attr, decl.type, ir.SigKind.OUTPUT, loc=loc)  # type: ignore[arg-type]
        elif decl.kind == "inout":
            sig = unit.add_port(attr, decl.type, ir.SigKind.INOUT, loc=loc)  # type: ignore[arg-type]
        elif decl.kind == "mem":
            assert isinstance(decl.type, MemType)
            sig = unit.add_signal(attr, decl.type, ir.SigKind.MEM, procedural=True, loc=loc)
        elif decl.kind == "param":  # pragma: no cover - collected by the Program
            raise self._err("parameters are declared as `NAME: Param = default`", stmt)
        else:  # reg / wire
            sig = unit.add_signal(attr, decl.type, procedural=decl.kind == "reg", loc=loc)
        sig.reset = reset
        sig.init = init
        if unit.extern and sig.name != attr:
            raise self._err(f"'{attr}' is not a valid port name for an extern module", stmt)
        cls.signals[attr] = sig
        cls.kinds[attr] = decl.kind

    def _mem_init(self, attr: str, t: MemType, node: ast.expr) -> tuple[int, ...]:
        """Initial contents of a memory: a table, tuple or string, padded with zeros."""
        p = self.program
        seq = p.const_sequence(node)
        if seq is None or any(not isinstance(v, int) for v in seq):
            raise self._err(
                f"the initial contents of memory '{attr}' must be a tuple of integers or a string",
                node,
            )
        if len(seq) > t.depth:
            raise self._err(
                f"memory '{attr}' has {t.depth} words but {len(seq)} initial values", node
            )
        for v in seq:
            if not fits(v, t.elem):
                raise self._err(f"initial value {v} does not fit {t.elem}", node)
        return tuple(wrap(v, t.elem) for v in seq) + (0,) * (t.depth - len(seq))

    def _comb_method(
        self, ctx: Ctx, fn: ast.FunctionDef, replaced: dict[ir.Signal, ir.Signal]
    ) -> None:
        assert ctx.unit is not None and ctx.cls is not None
        body = _strip_doc(fn.body)
        if contains(body, (ast.Return,)):
            raise self._err("@comb methods drive outputs by assignment, not `return`", fn)
        keys, _, _ = assigned_keys(body)
        cb = CombBody(ctx, {k for k in keys if k.startswith("self.")}, label=fn.name)
        cb.run(body)
        for key, info in cb.env.items():
            if not key.startswith("self."):
                continue
            attr = key[5:]
            if not info.defined:
                raise self._err(f"'self.{attr}' is not assigned on every path through '{fn.name}' (this would infer a latch)",
                                fn, hint="assign a default value at the start of the method")  # fmt: skip
            self._connect(ctx.unit, info.value, ctx.cls.signals[attr], cb.versions, replaced)

    def _seq_method(self, ctx: Ctx, fn: ast.FunctionDef) -> set[ir.Signal]:
        p = self.program
        unit, cls = ctx.unit, ctx.cls
        assert unit is not None and cls is not None
        body = _strip_doc(fn.body)
        if contains(body, (ast.Return,)):
            raise self._err("@seq methods update registers by assignment, not `return`", fn)
        keys, ann, _ = assigned_keys(body)
        local = [k for k in keys if not k.startswith("self.")]
        spec = RegionSpec(local, fixed={k: p.eval_type(a, f"'{k}'") for k, a in ann.items()})
        pl, stmts = lower_region(ctx, "seq", body, spec, _SeqFrame(cls), fn)
        defaults: list[ir.Stmt] = []
        for k, sig in pl.slots.items():
            if not _writes(stmts, sig):
                continue
            if k not in pl.defined and not is_temp(k):
                defaults.append(ir.Assign(ir.Ref(sig.htype, sig), ir.Const(sig.htype, 0)))
            unit.adopt(sig)
        targets = pl.seq_targets
        for sig in targets:
            sig.procedural = True
        reset_body: list[ir.Stmt] = [
            ir.Assign(ir.Ref(s.htype, s), ir.Const(s.htype, s.reset), blocking=False)
            for s in targets
            if s.reset is not None
        ]
        clock, reset, negedge = self._seq_options(unit, cls, fn, bool(reset_body))
        unit.emit(ir.AlwaysFF(clock, reset, reset.async_reset if reset else False, reset_body,
                              defaults + stmts, p.diag.loc(fn), label=fn.name, negedge=negedge,
                              reset_active_low=reset.active_low if reset else False))  # fmt: skip
        written = set(targets)
        for s in ir.walk_stmts(stmts):
            if isinstance(s, ir.Assign) and not s.blocking:
                written.add(ir.target_signal(s.target))
        return written

    def _seq_options(self, unit: ModuleBuilder, cls: ClassInfo, fn: ast.FunctionDef,
                     needs_reset: bool) -> tuple[ir.Signal, ir.Signal | None, bool]:  # fmt: skip
        """Clock, reset and edge of ``@seq`` / ``@seq(clock=..., reset=..., edge=...)``."""
        p = self.program
        opts: dict[str, ast.expr] = {}
        for d in fn.decorator_list:
            if isinstance(d, ast.Call):
                if d.args:
                    raise self._err("@seq options are keywords: clock=, reset=, edge=", d)
                for kw in d.keywords:
                    if kw.arg not in ("clock", "reset", "edge"):
                        raise self._err(f"unknown @seq option '{kw.arg}'", kw.value,
                                        hint="@seq accepts clock=, reset= and edge=")  # fmt: skip
                    opts[kw.arg] = kw.value

        def named(key: str, kinds: set[str], what: str) -> ir.Signal | None:
            node = opts.get(key)
            if node is None:
                return None
            if isinstance(node, ast.Attribute) and isinstance(node.value, ast.Name):
                name = node.attr  # clock=self.pix_clk
            elif isinstance(node, ast.Constant) and isinstance(node.value, str):
                name = node.value  # clock="pix_clk"
            else:
                raise self._err(f'{key}= names a {what}: {key}="name" or {key}=self.name', node)
            if cls.kinds.get(name) not in kinds:
                raise self._err(f"'{name}' is not a declared {what} of this module", node,
                                hint=f"declare it in the class body, e.g. `{name}: {what.title()}`")  # fmt: skip
            sig = cls.signals[name]
            if sig.htype.width != 1:
                raise self._err(f"{what} '{name}' must be one bit wide", node)
            return sig

        clock = named("clock", {"clock", "input", "wire"}, "clock")
        reset = named("reset", set(RESET_KINDS), "reset")
        negedge = False
        if "edge" in opts:
            e = opts["edge"]
            if not (isinstance(e, ast.Constant) and e.value in ("rising", "falling")):
                raise self._err('edge= is "rising" or "falling"', e)
            negedge = e.value == "falling"
        if unit.extern and (clock is None and unit.clock is None):
            raise self._err("extern models must declare their clock (`clk: Clock`)", fn)
        if clock is None:
            clock = unit.ensure_clock()
        if reset is None and needs_reset:
            if unit.extern and unit.reset is None:
                raise self._err("extern models must declare their reset", fn)
            reset = unit.ensure_reset()
        if not needs_reset and "reset" in opts:
            p.warn(f"'{fn.name}' has no registers with reset values; reset= is unused", fn)
            reset = None
        return clock, reset, negedge

    # ------------------------------------------------------- helper functions

    def _build_function(self, fn: ast.FunctionDef) -> ir.Function:
        p = self.program
        self._check_signature(fn, "function")
        vname = sanitize(fn.name)
        namer = Namer({vname})
        args: dict[str, ir.Signal] = {}
        for a in fn.args.args:
            t = p.eval_type(a.annotation, f"parameter '{a.arg}' of '{fn.name}'")
            args[a.arg] = ir.Signal(namer.fresh(a.arg), t, ir.SigKind.ARG, loc=p.diag.loc(a))
        if not args:
            raise self._err(
                f"function '{fn.name}' needs at least one parameter (Verilog requirement)", fn
            )
        ret_t = p.eval_type(fn.returns, f"the return value of '{fn.name}'")
        body = eliminate_returns(_strip_doc(fn.body), lambda m, n: self._err(m, n))
        keys, ann, _ = assigned_keys(body)
        for k in keys:
            if k.startswith("self."):
                raise self._err("helper functions cannot access `self`", fn)
        spec = RegionSpec([*keys, "@ret"], fixed={"@ret": ret_t})
        for k, annotation in ann.items():
            spec.fixed[k] = p.eval_type(annotation, f"'{k}'")
        for k in keys:
            if k in args:
                spec.incoming[k] = ir.Ref(args[k].htype, args[k])
        ctx = Ctx(p, self, None, outputs=[("@ret", ret_t)], where=f"function '{fn.name}'")
        pl, stmts = lower_region(ctx, "func", body, spec, _ArgsFrame(args), fn)
        if "@ret" not in pl.defined:
            raise self._err(f"function '{fn.name}' does not return a value on every path", fn)
        result = pl.slots["@ret"]
        result.name = vname
        local: list[ir.Signal] = []
        defaults: list[ir.Stmt] = []
        for k, sig in pl.slots.items():
            if k == "@ret" or not _writes(stmts, sig):
                continue
            if k in pl.read_before_write or k not in pl.defined:
                init = spec.incoming.get(k, ir.Const(sig.htype, 0))
                defaults.append(ir.Assign(ir.Ref(sig.htype, sig), init))
            sig.name = namer.fresh(sig.name)
            local.append(sig)
        return ir.Function(vname, list(args.values()), result, local, defaults + stmts,
                           ast.get_docstring(fn), p.diag.loc(fn))  # fmt: skip


def _param_suffix(v: ir.ParamValue) -> str:
    """A readable, identifier-safe rendering of a parameter value for a module name."""
    if isinstance(v, int):
        return str(v) if v >= 0 else f"m{-v}"
    return sanitize(str(v))
