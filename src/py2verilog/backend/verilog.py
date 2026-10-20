"""IR -> Verilog-2005 text.

Expression sizing
-----------------
Verilog evaluates most operators at the width of their *context* (the widest
operand of the enclosing expression, or the assignment target), whereas the IR
gives every node an exact semantic type. ``emit(e, ctx, req)`` prints ``e`` so
that Verilog computes the semantic value, where

* ``ctx`` is the width the surrounding context imposes (0 when the position is
  self-determined: concatenation operands, conditions, shift amounts, ...);
* ``req`` is how many low-order bits of the result actually matter.

Two adjustments may be needed:

* **widening** - the context is narrower than the bits we need (``a + b``
  compared against an 8-bit value would lose its carry): print
  ``(N'd0 + expr)`` so the whole operation is evaluated with ``N`` bits;
* **isolation** - the context is wider than the semantic width of an operation
  whose upper bits depend on width (unsigned ``a - b``, unsigned ``~a``): print
  ``{expr}`` so it is evaluated self-determined and then zero-extended.
"""

from __future__ import annotations

from collections.abc import Iterator

from .. import __version__, ir
from ..hwtypes import HWType, MemType
from ..passes.widths import is_exact, natural_width

INDENT = "    "
EXTERN_MODES = ("omit", "stub", "model")
INIT_PER_LINE = 8
_STUB_LINT = ("UNDRIVEN", "UNUSEDPARAM", "UNUSEDSIGNAL")  # a black box drives nothing


def _range(width: int) -> str:
    return f"[{width - 1}:0] " if width > 1 else ""


def _decl_type(t: HWType) -> str:
    return ("signed " if t.signed else "") + _range(t.width)


def literal(value: int, t: HWType) -> str:
    """A sized Verilog literal of type ``t`` (``value`` must fit ``t``)."""
    w = t.width
    if not t.signed:
        v = value & ((1 << w) - 1)
        if w == 1:
            return f"1'b{v}"
        return f"{w}'d{v}" if w <= 32 else f"{w}'h{v:x}"
    if value >= 0:
        return f"{w}'sd{value}"
    if -value < (1 << (w - 1)) and w <= 32:
        return f"-{w}'sd{-value}"
    return f"{w}'sh{value & ((1 << w) - 1):x}"


class ExprPrinter:
    """Prints expressions for one module (or function) scope."""

    def __init__(self, consts: dict[str, ir.Const]) -> None:
        self.consts = consts

    # ---------------------------------------------------------------- entry

    def assign_rhs(self, e: ir.Expr, target_width: int) -> str:
        if isinstance(e, ir.Ref) and e.sig.htype.width > target_width:
            # Make truncation explicit.
            name = e.sig.name
            return f"{name}[{target_width - 1}:0]" if target_width > 1 else f"{name}[0]"
        return self.emit(e, target_width, target_width)

    def self_determined(self, e: ir.Expr) -> str:
        return self.emit(e, 0, e.type.width)

    def emit(self, e: ir.Expr, ctx: int, req: int) -> str:
        sem = e.type.width
        need = min(req, sem)
        if not is_exact(e) and ctx > sem and req > sem:
            return self._isolate(e)
        eff = max(ctx, natural_width(e))
        if eff < need:
            zero = f"{need}'sd0" if e.type.signed else f"{need}'d0"
            return f"({zero} + {self._node(e, need, req)})"
        return self._node(e, eff, req)

    def _isolate(self, e: ir.Expr) -> str:
        inner = self.emit(e, 0, e.type.width)
        text = f"{{{inner}}}"
        return f"$signed({text})" if e.type.signed else text

    def _exact(self, e: ir.Expr) -> str:
        """Print ``e`` so its self-determined width is exactly its semantic width."""
        return self.emit(e, 0, e.type.width)

    def _sub(self, e: ir.Expr, ctx: int, req: int) -> str:
        """A sub-expression operand, parenthesised unless atomic."""
        text = self.emit(e, ctx, req)
        if _is_atomic(e) or (text.startswith("(") and _balanced_outer(text)):
            return text
        return f"({text})"

    # ---------------------------------------------------------------- nodes

    def _node(self, e: ir.Expr, eff: int, req: int) -> str:
        r = min(req, e.type.width)
        if isinstance(e, ir.Const):
            if (
                e.name
                and self.consts.get(e.name) is not None
                and self.consts[e.name].type == e.type
            ):
                return e.name
            # Verilog would extend the literal to the context width anyway (same
            # signedness by construction); sizing it explicitly reads better.
            width = eff if 0 < eff <= 64 else e.type.width
            return literal(e.value, HWType(max(width, e.type.width), e.type.signed))
        if isinstance(e, ir.Ref):
            return e.sig.name
        if isinstance(e, ir.BinOp):
            if e.op in ("<<", ">>"):
                op = ">>>" if e.op == ">>" and e.type.signed else e.op
                left_req = r if e.op == "<<" else e.a.type.width
                amount = self._sub(e.b, 0, e.b.type.width)
                return f"{self._sub(e.a, eff, left_req)} {op} {amount}"
            if e.op in ("/", "%"):
                return f"{self._sub(e.a, eff, e.a.type.width)} {e.op} {self._sub(e.b, eff, e.b.type.width)}"
            return f"{self._sub(e.a, eff, r)} {e.op} {self._sub(e.b, eff, r)}"
        if isinstance(e, ir.Compare):
            w = max(natural_width(e.a), natural_width(e.b))
            return f"{self._sub(e.a, w, e.a.type.width)} {e.op} {self._sub(e.b, w, e.b.type.width)}"
        if isinstance(e, ir.Logic):
            op = "&&" if e.op == "and" else "||"
            return f"{self._sub(e.a, 0, e.a.type.width)} {op} {self._sub(e.b, 0, e.b.type.width)}"
        if isinstance(e, ir.Unary):
            if e.op == "~":
                return f"~{self._sub(e.a, eff, r)}"
            if e.op == "-":
                return f"-{self._sub(e.a, eff, r)}"
            sym = {"not": "!", "red_or": "|", "red_and": "&", "red_xor": "^"}[e.op]
            return f"{sym}{self._sub(e.a, 0, e.a.type.width)}"
        if isinstance(e, ir.Mux):
            cond = self._sub(e.cond, 0, e.cond.type.width)
            return f"{cond} ? {self._sub(e.a, eff, r)} : {self._sub(e.b, eff, r)}"
        if isinstance(e, ir.Slice):
            assert isinstance(e.base, ir.Ref)
            if e.base.sig.htype.width == 1:
                return e.base.sig.name
            if e.hi == e.lo:
                return f"{e.base.sig.name}[{e.lo}]"
            return f"{e.base.sig.name}[{e.hi}:{e.lo}]"
        if isinstance(e, ir.Index):
            assert isinstance(e.base, ir.Ref)
            if isinstance(e.index, ir.Const):
                return f"{e.base.sig.name}[{e.index.value}]"
            return f"{e.base.sig.name}[{self.self_determined(e.index)}]"
        if isinstance(e, ir.MemRead):
            return f"{e.mem.name}[{self.self_determined(e.addr)}]"
        if isinstance(e, ir.Concat):
            return "{" + ", ".join(self._exact(p) for p in e.parts) + "}"
        if isinstance(e, ir.Repeat):
            return f"{{{e.count}{{{self._exact(e.part)}}}}}"
        if isinstance(e, ir.Cast):
            return self._cast(e, eff, req)
        if isinstance(e, ir.Tristate):
            cond = self._sub(e.enable, 0, 1)
            return f"{cond} ? {self._sub(e.value, eff, r)} : {e.type.width}'bz"
        if isinstance(e, ir.Call):
            args = ", ".join(
                self._arg(a, f.htype) for a, f in zip(e.args, e.func.args, strict=True)
            )
            return f"{e.func.name}({args})"
        raise TypeError(f"cannot print {type(e).__name__}")  # pragma: no cover

    def _arg(self, a: ir.Expr, formal: HWType) -> str:
        # Robust whether the simulator treats arguments as assignments or self-determined.
        if not is_exact(a) and formal.width > a.type.width:
            return self._isolate(a)
        return self.emit(a, 0, formal.width)

    def _cast(self, e: ir.Cast, eff: int, req: int) -> str:
        src, dst = e.a.type, e.type
        if src.plain() == dst.plain():
            return self.emit(e.a, eff, req)
        if dst.width < src.width:
            if isinstance(e.a, ir.Const):  # pragma: no cover - folded by the frontend
                return literal(e.a.value, dst)
            assert isinstance(e.a, ir.Ref), "legalize must hoist truncated expressions"
            text = (
                e.a.sig.name
                if dst.width == e.a.sig.htype.width
                else (
                    f"{e.a.sig.name}[{dst.width - 1}:0]" if dst.width > 1 else f"{e.a.sig.name}[0]"
                )
            )
            return f"$signed({text})" if dst.signed else text
        if dst.width == src.width:
            fn = "$signed" if dst.signed else "$unsigned"
            return f"{fn}({self._exact(e.a)})"
        # Extension.
        if src.signed:
            zero = f"{dst.width}'sd0"
            text = f"({zero} + {self._sub(e.a, dst.width, dst.width)})"
            return text if dst.signed else f"$unsigned{text}"
        pad = dst.width - src.width
        text = f"{{{pad}'d0, {self._exact(e.a)}}}"
        return f"$signed({text})" if dst.signed else text


def _is_atomic(e: ir.Expr) -> bool:
    return isinstance(
        e, ir.Const | ir.Ref | ir.Slice | ir.Index | ir.MemRead | ir.Concat | ir.Repeat | ir.Call
    ) or (isinstance(e, ir.Cast) and e.a.type.plain() != e.type.plain())


def _balanced_outer(text: str) -> bool:
    """True if the whole string is wrapped in one pair of matching parentheses."""
    depth = 0
    for i, ch in enumerate(text):
        if ch == "(":
            depth += 1
        elif ch == ")":
            depth -= 1
            if depth == 0 and i != len(text) - 1:
                return False
    return depth == 0


# ============================================================================
# Modules


def _collect_consts(m: ir.Module, functions: list[ir.Function]) -> dict[str, ir.Const]:
    found: dict[str, ir.Const] = {}
    clash: set[str] = set()

    def visit(e: ir.Expr) -> None:
        for n in ir.walk_expr(e):
            if isinstance(n, ir.Const) and n.name:
                prev = found.get(n.name)
                if prev is None:
                    found[n.name] = n
                elif prev.type != n.type or prev.value != n.value:
                    clash.add(n.name)

    for e in _module_exprs(m):
        visit(e)
    for f in functions:
        for s in ir.walk_stmts(f.body):
            for e in ir.stmt_exprs(s):
                visit(e)
    names = {s.name for s in m.ports} | {s.name for s in m.signals} | {f.name for f in functions}
    return {k: v for k, v in found.items() if k not in clash and k not in names}


def _module_exprs(m: ir.Module) -> Iterator[ir.Expr]:
    for item in m.items:
        if isinstance(item, ir.ContAssign):
            yield item.value
        elif isinstance(item, ir.AlwaysComb | ir.AlwaysFF):
            for body in (item.body, getattr(item, "reset_body", [])):
                for s in ir.walk_stmts(body):
                    yield from ir.stmt_exprs(s)


def used_functions(m: ir.Module) -> list[ir.Function]:
    """Functions called by a module, callees before callers."""
    order: list[ir.Function] = []

    def visit_fn(f: ir.Function) -> None:
        if f in order:
            return
        for s in ir.walk_stmts(f.body):
            for e in ir.stmt_exprs(s):
                visit_expr(e)
        order.append(f)

    def visit_expr(e: ir.Expr) -> None:
        for n in ir.walk_expr(e):
            if isinstance(n, ir.Call):
                visit_fn(n.func)

    for e in _module_exprs(m):
        visit_expr(e)
    return order


class VerilogBackend:
    def __init__(self, line_comments: bool = False, source_name: str = "<input>",
                 externs: str = "omit") -> None:  # fmt: skip
        if externs not in EXTERN_MODES:
            raise ValueError(f"externs must be one of {', '.join(EXTERN_MODES)}")
        self.line_comments = line_comments
        self.source_name = source_name
        self.externs = externs

    def emit_design(self, design: ir.Design) -> str:
        parts = [
            f"// Generated by py2verilog {__version__} from {self.source_name}.",
            "// Do not edit by hand: change the Python source and recompile.",
        ]
        externs = [m for m in design.modules if m.extern]
        if externs and self.externs == "omit":
            names = ", ".join(m.name for m in externs)
            parts.append(
                f"// Extern modules, provided by the vendor library or your own IP: {names}."
            )
        parts += ["", "`default_nettype none", ""]
        for m in design.modules:
            if m.extern:
                if self.externs == "omit":
                    continue
                if self.externs == "stub" or not m.has_model:
                    parts.append(self.emit_stub(m))
                    parts.append("")
                    continue
            parts.append(self.emit_module(m))
            parts.append("")
        parts.append("`default_nettype wire")
        return "\n".join(parts) + "\n"

    def _header(self, m: ir.Module, lines: list[str]) -> None:
        ports = _ordered_ports(m)
        params = [f"parameter {k} = {param_literal(v)}" for k, v in m.params.items()]
        if params:
            lines.append(f"module {m.name} #(")
            lines.extend(f"{INDENT}{d}{',' if i < len(params) - 1 else ''}"
                         for i, d in enumerate(params))  # fmt: skip
            lines.append(") (" if ports else ");")
        elif ports:
            lines.append(f"module {m.name} (")
        else:
            lines.append(f"module {m.name};")
        if ports:
            decls = [self._port_decl(s) for s in ports]
            lines.extend(
                f"{INDENT}{d}{',' if i < len(decls) - 1 else ''}" for i, d in enumerate(decls)
            )
            lines.append(");")

    def emit_stub(self, m: ir.Module) -> str:
        """A black-box declaration of an extern module (for linting and synthesis)."""
        lines = [f"// {m.name}: extern module (black box; the real one comes from your library)"]
        lines += [f"/* verilator lint_off {w} */" for w in _STUB_LINT]
        lines.append("(* blackbox *)")
        saved = {s: s.procedural for s in m.ports}
        for s in m.ports:
            s.procedural = False
        self._header(m, lines)
        for s, v in saved.items():
            s.procedural = v
        lines.append("endmodule")
        lines += [f"/* verilator lint_on {w} */" for w in _STUB_LINT]
        return "\n".join(lines)

    def emit_module(self, m: ir.Module) -> str:
        functions = used_functions(m)
        m.functions = functions
        consts = {k: v for k, v in _collect_consts(m, functions).items() if k not in m.params}
        p = ExprPrinter(consts)
        lines: list[str] = []
        if m.doc:
            lines.extend(f"// {ln}".rstrip() for ln in m.doc.strip().splitlines())
        if m.extern:
            lines.append("// Simulation model of an extern module (not for synthesis).")
        if self.line_comments and m.loc:
            lines.append(f"// {m.loc}")
        self._header(m, lines)

        body: list[str] = []
        if consts:
            for name, c in sorted(consts.items()):
                body.append(f"localparam {_decl_type(c.type)}{name} = {literal(c.value, c.type)};")
            body.append("")
        sigs = [s for s in m.signals]
        if sigs:
            for s in sigs:
                body.append(self._signal_decl(s))
            body.append("")
        for s in sigs:
            if s.init is not None:
                body.extend(self._mem_init(s))
                body.append("")
        for f in functions:
            body.extend(self._function(f))
            body.append("")
        for item in m.items:
            body.extend(self._item(item, p))
        while body and body[-1] == "":
            body.pop()
        lines.extend(f"{INDENT}{ln}" if ln else "" for ln in body)
        lines.append("endmodule")
        return "\n".join(lines)

    # ----------------------------------------------------------- declarations

    def _port_decl(self, s: ir.Signal) -> str:
        t = s.htype
        if s.kind is ir.SigKind.INPUT:
            return f"input  wire {_decl_type(t)}{s.name}"
        if s.kind is ir.SigKind.INOUT:
            return f"inout  wire {_decl_type(t)}{s.name}"
        net = "reg " if s.procedural else "wire"
        return f"output {net} {_decl_type(t)}{s.name}".replace("reg  ", "reg ")

    def _signal_decl(self, s: ir.Signal) -> str:
        if isinstance(s.type, MemType):
            return f"reg {_decl_type(s.type.elem)}{s.name} [0:{s.type.depth - 1}];"
        kw = "reg" if s.procedural else "wire"
        return f"{kw} {_decl_type(s.htype)}{s.name};"

    def _mem_init(self, s: ir.Signal) -> list[str]:
        assert isinstance(s.type, MemType) and s.init is not None
        words = [f"{s.name}[{i}] = {literal(v, s.type.elem)};" for i, v in enumerate(s.init)]
        out = ["initial begin"]
        for i in range(0, len(words), INIT_PER_LINE):
            out.append(INDENT + " ".join(words[i : i + INIT_PER_LINE]))
        out.append("end")
        return out

    # ------------------------------------------------------------------ items

    def _comment(self, loc: ir.SourceLoc | None, label: str | None = None) -> list[str]:
        if not self.line_comments or loc is None:
            return []
        extra = f" ({label})" if label else ""
        return [f"// {loc.filename}:{loc.line}{extra}"]

    def _item(self, item: ir.Item, p: ExprPrinter) -> list[str]:
        if isinstance(item, ir.ContAssign):
            rhs = p.assign_rhs(item.value, item.target.htype.width)
            return [*self._comment(item.loc), f"assign {item.target.name} = {rhs};"]
        if isinstance(item, ir.AlwaysComb):
            out = [*self._comment(item.loc, item.label), "always @(*) begin"]
            out += self._stmts(item.body, p, 1)
            out += ["end", ""]
            return out
        if isinstance(item, ir.AlwaysFF):
            out = self._comment(item.loc, item.label)
            sens = f"{'negedge' if item.negedge else 'posedge'} {item.clock.name}"
            if item.reset is not None and item.async_reset:
                edge = "negedge" if item.reset_active_low else "posedge"
                sens += f" or {edge} {item.reset.name}"
            out.append(f"always @({sens}) begin")
            if item.reset is not None and item.reset_body:
                active = f"!{item.reset.name}" if item.reset_active_low else item.reset.name
                out.append(f"{INDENT}if ({active}) begin")
                out += self._stmts(item.reset_body, p, 2)
                if item.body:
                    out.append(f"{INDENT}end else begin")
                    out += self._stmts(item.body, p, 2)
                out.append(f"{INDENT}end")
            else:
                out += self._stmts(item.body, p, 1)
            out += ["end", ""]
            return out
        if isinstance(item, ir.Instance):
            params = ", ".join(f".{k}({param_literal(v)})" for k, v in item.params.items())
            head = (
                f"{item.module.name} #({params}) {item.name} ("
                if params
                else (f"{item.module.name} {item.name} (")
            )
            out = [*self._comment(item.loc), head]
            conns = [
                f"{INDENT}.{port.name}({p.assign_rhs(item.conns[port.name], port.htype.width)})"
                for port in _ordered_ports(item.module)
            ]
            out += [c + ("," if i < len(conns) - 1 else "") for i, c in enumerate(conns)]
            out += [");", ""]
            return out
        raise TypeError(item)  # pragma: no cover

    # ------------------------------------------------------------- statements

    def _target(self, t: ir.LValue, p: ExprPrinter) -> tuple[str, int]:
        if isinstance(t, ir.Ref):
            return t.sig.name, t.type.width
        if isinstance(t, ir.MemRead):
            return f"{t.mem.name}[{p.self_determined(t.addr)}]", t.type.width
        assert isinstance(t.base, ir.Ref)
        name = t.base.sig.name
        if isinstance(t, ir.Slice):
            if t.base.sig.htype.width == 1:
                return name, 1
            if t.hi == t.lo:
                return f"{name}[{t.lo}]", 1
            return f"{name}[{t.hi}:{t.lo}]", t.hi - t.lo + 1
        idx = t.index
        text = str(idx.value) if isinstance(idx, ir.Const) else p.self_determined(idx)
        return f"{name}[{text}]", 1

    def _stmts(self, stmts: list[ir.Stmt], p: ExprPrinter, depth: int) -> list[str]:
        ind = INDENT * depth
        out: list[str] = []
        for s in stmts:
            if isinstance(s, ir.Assign):
                lhs, w = self._target(s.target, p)
                op = "=" if s.blocking else "<="
                out.append(f"{ind}{lhs} {op} {p.assign_rhs(s.value, w)};")
            elif isinstance(s, ir.If):
                out += self._if(s, p, depth, prefix="if")
            elif isinstance(s, ir.Case):
                out.append(f"{ind}case ({p.self_determined(s.subject)})")
                for item in s.items:
                    labels = ", ".join(p.emit(v, 0, v.type.width) for v in item.values)
                    out += self._labelled(labels, item.body, p, depth + 1)
                out += self._labelled("default", s.default or [], p, depth + 1)
                out.append(f"{ind}endcase")
        return out

    def _labelled(self, label: str, body: list[ir.Stmt], p: ExprPrinter, depth: int) -> list[str]:
        ind = INDENT * depth
        if not body:
            return [f"{ind}{label}: ;"]
        return [f"{ind}{label}: begin", *self._stmts(body, p, depth + 1), f"{ind}end"]

    def _if(self, s: ir.If, p: ExprPrinter, depth: int, prefix: str) -> list[str]:
        ind = INDENT * depth
        cond = p.self_determined(s.cond)
        out = [f"{ind}{prefix} ({cond}) begin", *self._stmts(s.then, p, depth + 1)]
        if len(s.else_) == 1 and isinstance(s.else_[0], ir.If):
            nested = self._if(s.else_[0], p, depth, prefix="end else if")
            return out + nested
        if s.else_:
            out += [f"{ind}end else begin", *self._stmts(s.else_, p, depth + 1)]
        out.append(f"{ind}end")
        return out

    # -------------------------------------------------------------- functions

    def _function(self, f: ir.Function) -> list[str]:
        p = ExprPrinter(
            {}
        )  # functions see module localparams by name only if declared; inline literals
        out: list[str] = []
        if f.doc:
            out.extend(f"// {ln}".rstrip() for ln in f.doc.strip().splitlines())
        out.append(f"function {_decl_type(f.ret_type)}{f.name};")
        if f.table is not None:
            # A ROM: one line per non-zero word.
            (addr,) = f.args
            out.append(f"{INDENT}input {_decl_type(addr.htype)}{addr.name};")
            out.append(f"{INDENT}begin")
            out.append(f"{INDENT * 2}case ({addr.name})")
            for i, v in enumerate(f.table):
                if v:
                    label = literal(i, addr.htype)
                    out.append(f"{INDENT * 3}{label}: {f.name} = {literal(v, f.ret_type)};")
            out.append(f"{INDENT * 3}default: {f.name} = {literal(0, f.ret_type)};")
            out.append(f"{INDENT * 2}endcase")
            out.append(f"{INDENT}end")
            out.append("endfunction")
            return out
        for a in f.args:
            out.append(f"{INDENT}input {_decl_type(a.htype)}{a.name};")
        for s in f.locals:
            out.append(f"{INDENT}reg {_decl_type(s.htype)}{s.name};")
        out.append(f"{INDENT}begin")
        out += self._stmts(f.body, p, 2)
        out.append(f"{INDENT}end")
        out.append("endfunction")
        return out


def _ordered_ports(m: ir.Module) -> list[ir.Signal]:
    clock = [s for s in m.ports if s.role is ir.Role.CLOCK]
    reset = [s for s in m.ports if s.role is ir.Role.RESET]
    rest = [s for s in m.ports if s.role is ir.Role.DATA]
    ins = [s for s in rest if s.kind is ir.SigKind.INPUT]
    outs = [s for s in rest if s.kind is ir.SigKind.OUTPUT]
    inouts = [s for s in rest if s.kind is ir.SigKind.INOUT]
    return clock + reset + ins + outs + inouts


def param_literal(v: ir.ParamValue) -> str:
    """A Verilog parameter value: decimal integer, string or sized literal."""
    if isinstance(v, str):
        return '"' + v.replace("\\", "\\\\").replace('"', '\\"') + '"'
    if isinstance(v, ir.SizedParam):
        return f"{v.width}'h{v.value:x}"
    if isinstance(v, float):
        return repr(v)
    return str(v)


def emit_verilog(design: ir.Design, line_comments: bool = False, source_name: str = "<input>",
                 externs: str = "omit") -> str:  # fmt: skip
    """Print a design. ``externs`` decides what Extern modules become:

    * ``omit`` - nothing (the vendor library / your IP provides them), the default;
    * ``stub`` - ``(* blackbox *)`` declarations, for linting and synthesis checks;
    * ``model`` - their Python simulation models (stubs when there is none).
    """
    return VerilogBackend(line_comments, source_name, externs).emit_design(design)
