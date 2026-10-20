"""Extract a schematic (cells and the nets between them) from a compiled module.

The schematic is built from the legalised IR, the same structure the Verilog
backend prints, so every named net is a Verilog signal of the generated module.

* Ports become ``input`` / ``output`` cells.
* Each operator of a continuous assignment becomes a cell (adder, comparator,
  mux, concatenation, function call, memory read port...). Constants are tied to
  the pin they feed instead of getting their own cell, and constant bit selects
  and casts are shown as annotations on the net rather than as cells.
* An ``always @(*)`` block is one ``comb`` cell, reading the signals it reads and
  driving the signals it assigns; its body is kept as detail text.
* An ``always @(posedge clk)`` block is a ``seq`` cell (the next-state logic)
  feeding one ``reg`` cell per register it writes; the clock and reset are wired
  to every register. Memories are ``mem`` cells written by the ``seq`` cell.
* A submodule instance is an ``instance`` cell whose pins are the child's ports.
  Extern modules (vendor primitives) are ``extern`` instance cells.
* An ``inout`` pad is drawn twice: an ``input`` cell for the value read from the
  pad and an ``output`` cell for its driver (a ``tristate`` buffer or a submodule).
"""

from __future__ import annotations

from dataclasses import dataclass, field

from .. import ir
from ..hwtypes import HWType
from ..irdump import stmts_str, table_preview

_OP_LABELS = {"and": "&&", "or": "||", "not": "!", "red_or": "|", "red_and": "&", "red_xor": "^"}
_OP_TITLES = {
    "+": "adder",
    "-": "subtractor",
    "*": "multiplier",
    "/": "divider",
    "%": "modulo",
    "&": "AND",
    "|": "OR",
    "^": "XOR",
    "<<": "shift left",
    ">>": "shift right",
    "==": "equal",
    "!=": "not equal",
    "<": "less than",
    "<=": "less or equal",
    ">": "greater than",
    ">=": "greater or equal",
    "and": "logical AND",
    "or": "logical OR",
    "~": "NOT",
    "not": "logical NOT",
    "red_or": "OR reduction",
    "red_and": "AND reduction",
    "red_xor": "XOR reduction",
    "tristate": "tristate buffer",
}


@dataclass
class Pin:
    name: str
    width: int
    const: str | None = None  # a constant tied to this (input) pin instead of a net


@dataclass
class Cell:
    id: str
    kind: (
        str  # input output op mux concat repeat index call memread mem reg comb seq instance const
    )
    label: str
    inputs: list[Pin] = field(default_factory=list)
    outputs: list[Pin] = field(default_factory=list)
    title: str = ""  # one-line description
    detail: str = ""  # multi-line body (procedural code, function body...)
    target: str | None = None  # instance: the child module's name
    line: int | None = None  # Python source line


@dataclass
class Edge:
    src: str  # cell id
    src_pin: int
    dst: str
    dst_pin: int
    width: int
    net: str = ""  # Verilog name of the net ("" for an anonymous operator output)
    select: str = ""  # constant bit/part select applied on the way, e.g. "[3:0]"
    kind: str = "data"  # data | clock | reset

    @property
    def key(self) -> str:
        """Edges with the same key carry the same signal (one net, fanned out)."""
        return f"{self.src}.{self.src_pin}"


@dataclass
class Schematic:
    module: str
    cells: list[Cell]
    edges: list[Edge]
    doc: str | None = None

    def cell(self, cid: str) -> Cell:
        for c in self.cells:
            if c.id == cid:
                return c
        raise KeyError(cid)

    def instances(self) -> list[Cell]:
        return [c for c in self.cells if c.kind == "instance"]


# Values produced while walking expressions.


@dataclass(frozen=True)
class _Src:  # an output pin of a cell
    cell: str
    pin: int
    width: int
    net: str = ""
    select: str = ""
    kind: str = "data"


@dataclass(frozen=True)
class _Const:
    text: str


@dataclass(frozen=True)
class _SigRef:  # a reference to a signal whose driver is resolved later
    sig: ir.Signal
    select: str = ""


_Val = _Src | _Const | _SigRef


def _width(t: object) -> int:
    return t.width if isinstance(t, HWType) else getattr(t, "elem", HWType(1)).width


def _line(loc: object) -> int | None:
    return getattr(loc, "line", None)


def _bits(hi: int, lo: int) -> str:
    return f"[{lo}]" if hi == lo else f"[{hi}:{lo}]"


class _Builder:
    def __init__(self, m: ir.Module) -> None:
        self.m = m
        self.cells: list[Cell] = []
        self.by_id: dict[str, Cell] = {}
        self.edges: list[Edge] = []
        self.drivers: dict[ir.Signal, _Val] = {}
        self.pending: list[tuple[_SigRef, str, int]] = []
        self.mem_cells: dict[ir.Signal, Cell] = {}
        self.counter = 0

    # ------------------------------------------------------------- helpers

    def new(self, kind: str, label: str, **kw: object) -> Cell:
        self.counter += 1
        cell = Cell(f"c{self.counter}", kind, label, **kw)  # type: ignore[arg-type]
        self.cells.append(cell)
        self.by_id[cell.id] = cell
        return cell

    def connect(self, val: _Val, cell: Cell, pin: int) -> None:
        if isinstance(val, _Const):
            cell.inputs[pin].const = val.text
        elif isinstance(val, _SigRef):
            self.pending.append((val, cell.id, pin))
        else:
            self.edges.append(
                Edge(
                    val.cell,
                    val.pin,
                    cell.id,
                    pin,
                    cell.inputs[pin].width,
                    val.net,
                    val.select,
                    val.kind,
                )
            )

    def resolve(self, ref: _SigRef, seen: frozenset[ir.Signal] = frozenset()) -> _Src | _Const:
        sig = ref.sig
        drv = self.drivers.get(sig)
        if drv is None or sig in seen:
            # Undriven (cannot happen after `check`) or a combinational alias loop.
            cell = self.new(
                "input",
                sig.name,
                outputs=[Pin(sig.name, _width(sig.type))],
                title=f"undriven net {sig.name}",
            )
            drv = self.drivers[sig] = _Src(cell.id, 0, _width(sig.type))
        if isinstance(drv, _SigRef):
            inner = self.resolve(drv, seen | {sig})
            if isinstance(inner, _Const):
                return inner
            # `inner` already includes the alias's own select (drv.select).
            return _Src(
                inner.cell, inner.pin, inner.width, sig.name, inner.select + ref.select, inner.kind
            )
        if isinstance(drv, _Const):
            return _Const(drv.text + ref.select)
        return _Src(drv.cell, drv.pin, drv.width, sig.name, drv.select + ref.select, drv.kind)

    # ------------------------------------------------------------- expressions

    def expr(self, e: ir.Expr) -> _Val:
        w = e.type.width
        if isinstance(e, ir.Const):
            return _Const(e.name or str(e.value))
        if isinstance(e, ir.Ref):
            return _SigRef(e.sig)
        if isinstance(e, ir.Cast):
            return self.expr(e.a)
        if isinstance(e, ir.Slice | ir.Index) and (
            isinstance(e, ir.Slice) or isinstance(e.index, ir.Const)
        ):
            base = self.expr(e.base)
            sel = _bits(e.hi, e.lo) if isinstance(e, ir.Slice) else f"[{e.index.value}]"  # type: ignore[attr-defined]
            if isinstance(base, _Const):
                return _Const(base.text + sel)
            if isinstance(base, _SigRef):
                return _SigRef(base.sig, base.select + sel)
            return _Src(base.cell, base.pin, base.width, base.net, base.select + sel, base.kind)
        if isinstance(e, ir.Index):
            return self.cell_of(
                e, "index", "[ ]", ["bits", "idx"], [e.base, e.index], "dynamic bit select"
            )
        if isinstance(e, ir.BinOp | ir.Compare | ir.Logic):
            label = _OP_LABELS.get(e.op, e.op)
            return self.cell_of(
                e,
                "op",
                label,
                ["a", "b"],
                [e.a, e.b],
                f"{_OP_TITLES.get(e.op, e.op)}, {w}-bit result",
            )
        if isinstance(e, ir.Unary):
            label = _OP_LABELS.get(e.op, e.op)
            return self.cell_of(
                e, "op", label, ["a"], [e.a], f"{_OP_TITLES.get(e.op, e.op)}, {w}-bit result"
            )
        if isinstance(e, ir.Mux):
            return self.cell_of(
                e, "mux", "MUX", ["sel", "1", "0"], [e.cond, e.a, e.b], f"{w}-bit 2:1 multiplexer"
            )
        if isinstance(e, ir.Concat):
            names = [""] * len(e.parts)
            return self.cell_of(
                e,
                "concat",
                "{ }",
                names,
                list(e.parts),
                f"concatenation, {w} bits (most significant first)",
            )
        if isinstance(e, ir.Repeat):
            return self.cell_of(
                e, "repeat", f"{{{e.count}{{ }}}}", [""], [e.part], f"replicate {e.count} times"
            )
        if isinstance(e, ir.MemRead):
            cell = self.new(
                "memread",
                f"{e.mem.name}[ ]",
                inputs=[Pin("mem", _width(e.mem.type)), Pin("addr", e.addr.type.width)],
                outputs=[Pin("", w)],
                title=f"read port of memory {e.mem.name}",
            )
            self.connect(_SigRef(e.mem), cell, 0)
            self.connect(self.expr(e.addr), cell, 1)
            return _Src(cell.id, 0, w)
        if isinstance(e, ir.Tristate):
            return self.cell_of(
                e, "op", "TRI", ["d", "en"], [e.value, e.enable], f"tristate buffer, {w} bits"
            )
        if isinstance(e, ir.Call):
            f = e.func
            if f.table is not None:
                src = self.cell_of(e, "call", f"{f.name}[ ]", ["addr"], list(e.args),
                                   f"ROM {f.name}: {len(f.table)} words of {f.ret_type}")  # fmt: skip
                self.by_id[src.cell].detail = _function_text(f)
                return src
            src = self.cell_of(
                e,
                "call",
                f"{f.name}()",
                [a.name for a in f.args],
                list(e.args),
                f"function {f.name} -> {f.ret_type}",
            )
            self.by_id[src.cell].detail = _function_text(f)
            return src
        raise TypeError(f"cannot draw {type(e).__name__}")  # pragma: no cover

    def cell_of(
        self,
        e: ir.Expr,
        kind: str,
        label: str,
        names: list[str],
        operands: list[ir.Expr],
        title: str,
    ) -> _Src:
        cell = self.new(
            kind,
            label,
            inputs=[Pin(n, o.type.width) for n, o in zip(names, operands, strict=True)],
            outputs=[Pin("", e.type.width)],
            title=title,
        )
        for i, o in enumerate(operands):
            self.connect(self.expr(o), cell, i)
        return _Src(cell.id, 0, e.type.width)

    # ------------------------------------------------------------- items

    def build(self) -> Schematic:
        m = self.m
        outputs: list[tuple[ir.Signal, Cell]] = []
        for p in m.ports:
            if p.kind in (ir.SigKind.INPUT, ir.SigKind.INOUT):
                role = "" if p.role is ir.Role.DATA else f" ({p.role.value})"
                if p.kind is ir.SigKind.INOUT:
                    role = " (inout pad, value read)"
                cell = self.new(
                    "input",
                    p.name,
                    outputs=[Pin(p.name, p.htype.width)],
                    title=f"input {p.name}: {p.type}{role}",
                    line=_line(p.loc),
                )
                kind = {ir.Role.CLOCK: "clock", ir.Role.RESET: "reset"}.get(p.role, "data")
                self.drivers[p] = _Src(cell.id, 0, p.htype.width, kind=kind)
        for s in m.signals:
            if s.kind is ir.SigKind.MEM:
                cell = self.new(
                    "mem",
                    s.name,
                    outputs=[Pin("data", _width(s.type))],
                    title=f"memory {s.name}: {s.type}",
                    line=_line(s.loc),
                )
                self.mem_cells[s] = cell
                self.drivers[s] = _Src(cell.id, 0, _width(s.type))
        for item in m.items:
            if isinstance(item, ir.ContAssign) and item.target.kind is ir.SigKind.INOUT:
                self.pad_driver(item.target, self.expr(item.value), item.loc)
            elif isinstance(item, ir.ContAssign):
                self.drivers[item.target] = self.expr(item.value)
            elif isinstance(item, ir.AlwaysComb):
                self.always_comb(item)
            elif isinstance(item, ir.AlwaysFF):
                self.always_ff(item)
            else:
                self.instance(item)
        for p in m.ports:
            if p.kind is ir.SigKind.OUTPUT:
                cell = self.new(
                    "output",
                    p.name,
                    inputs=[Pin(p.name, p.htype.width)],
                    title=f"output {p.name}: {p.type}",
                    line=_line(p.loc),
                )
                outputs.append((p, cell))
                self.connect(_SigRef(p), cell, 0)
        for ref, cid, pin in self.pending:
            dst = self.by_id[cid]
            val = self.resolve(ref)
            if isinstance(val, _Const):
                dst.inputs[pin].const = val.text
            else:
                self.edges.append(
                    Edge(
                        val.cell,
                        val.pin,
                        cid,
                        pin,
                        dst.inputs[pin].width,
                        val.net,
                        val.select,
                        val.kind,
                    )
                )
        return Schematic(m.name, self.cells, self.edges, m.doc)

    def _reads(self, stmts: list[ir.Stmt], exclude: set[ir.Signal]) -> list[ir.Signal]:
        seen: dict[ir.Signal, None] = {}
        for s in ir.walk_stmts(stmts):
            for e in ir.stmt_exprs(s):
                for sub in ir.walk_expr(e):
                    sig = sub.sig if isinstance(sub, ir.Ref) else getattr(sub, "mem", None)
                    if isinstance(sig, ir.Signal) and sig not in exclude:
                        seen.setdefault(sig, None)
        return list(seen)

    def _writes(self, stmts: list[ir.Stmt]) -> list[ir.Signal]:
        seen: dict[ir.Signal, None] = {}
        for s in ir.walk_stmts(stmts):
            if isinstance(s, ir.Assign):
                seen.setdefault(ir.target_signal(s.target), None)
        return list(seen)

    def always_comb(self, blk: ir.AlwaysComb) -> None:
        writes = self._writes(blk.body)
        reads = self._reads(blk.body, set(writes))
        label = blk.label or "comb"
        cell = self.new(
            "comb",
            label,
            inputs=[Pin(s.name, _width(s.type)) for s in reads],
            outputs=[Pin(s.name, _width(s.type)) for s in writes],
            title="always @(*) - combinational logic",
            detail="\n".join(stmts_str(blk.body, 0)),
            line=_line(blk.loc),
        )
        for i, s in enumerate(reads):
            self.connect(_SigRef(s), cell, i)
        for i, s in enumerate(writes):
            self.drivers[s] = _Src(cell.id, i, _width(s.type))

    def always_ff(self, blk: ir.AlwaysFF) -> None:
        writes = self._writes(blk.reset_body + blk.body)
        reads = self._reads(blk.body, {blk.clock} | ({blk.reset} if blk.reset else set()))
        reads += [s for s in self._reads(blk.reset_body, set()) if s not in reads]
        edge = f"{'negedge' if blk.negedge else 'posedge'} {blk.clock.name}"
        if blk.reset is not None and blk.async_reset:
            edge += f" or {'negedge' if blk.reset_active_low else 'posedge'} {blk.reset.name}"
        detail = stmts_str(blk.body, 0)
        if blk.reset is not None and blk.reset_body:
            detail = [
                f"if {blk.reset.name}:",
                *stmts_str(blk.reset_body, 1),
                "else:",
                *("  " + d for d in detail),
            ]
        label = blk.label or "seq"
        nxt = self.new(
            "seq",
            label,
            inputs=[Pin(s.name, _width(s.type)) for s in reads],
            outputs=[Pin(s.name, _width(s.type)) for s in writes],
            title=f"next-state logic of always @({edge})",
            detail="\n".join(detail),
            line=_line(blk.loc),
        )
        for i, s in enumerate(reads):
            self.connect(_SigRef(s), nxt, i)
        for i, s in enumerate(writes):
            w = _width(s.type)
            d = _Src(nxt.id, i, w)
            if s in self.mem_cells:
                mem = self.mem_cells[s]
                mem.inputs = [Pin("write", w), Pin("clk", 1)]
                self.connect(d, mem, 0)
                self.connect(_SigRef(blk.clock), mem, 1)
                continue
            pins = [Pin("D", w), Pin("clk", 1)]
            if blk.reset is not None and s.reset is not None:
                pins.append(Pin("rst", 1))
            kind = "async" if blk.async_reset else "sync"
            reset = f", {kind} reset to {s.reset}" if s.reset is not None and blk.reset else ""
            reg = self.new(
                "reg",
                s.name,
                inputs=pins,
                outputs=[Pin("Q", w)],
                title=f"register {s.name}: {s.type}{reset}",
                line=_line(s.loc),
            )
            self.connect(d, reg, 0)
            self.connect(_SigRef(blk.clock), reg, 1)
            if len(pins) == 3:
                assert blk.reset is not None
                self.connect(_SigRef(blk.reset), reg, 2)
            self.drivers[s] = _Src(reg.id, 0, w)

    def pad_driver(self, pad: ir.Signal, val: _Val, loc: object) -> None:
        cell = self.new(
            "output",
            pad.name,
            inputs=[Pin(pad.name, pad.htype.width)],
            title=f"inout {pad.name}: {pad.type} (pad driver)",
            line=_line(loc),
        )
        self.connect(val, cell, 0)

    def instance(self, inst: ir.Instance) -> None:
        child = inst.module
        ins, outs, pads = child.inputs, child.outputs, child.inouts
        params = ", ".join(f"{k}={v!r}" for k, v in inst.params.items())
        title = (
            f"extern module {child.name}" + (f" #({params})" if params else "")
            if child.extern
            else f"instance of module {child.name}"
        )
        black_box = child.extern and not child.has_model  # no schematic to open
        cell = self.new(
            "instance",
            f"{inst.name} : {child.name}" if black_box else inst.name,
            inputs=[Pin(p.name, p.htype.width) for p in ins],
            outputs=[Pin(p.name, p.htype.width) for p in [*outs, *pads]],
            target=None if black_box else child.name,
            title=title,
            line=_line(inst.loc),
        )
        for i, p in enumerate(ins):
            if p.name in inst.conns:
                self.connect(self.expr(inst.conns[p.name]), cell, i)
        for i, p in enumerate(outs):
            if p.name in inst.conns:
                self.drivers[inst.output_signal(p.name)] = _Src(cell.id, i, p.htype.width)
        for i, p in enumerate(pads, start=len(outs)):
            pad = inst.conns[p.name]
            assert isinstance(pad, ir.Ref)
            self.pad_driver(pad.sig, _Src(cell.id, i, p.htype.width), inst.loc)


def _function_text(f: ir.Function) -> str:
    args = ", ".join(f"{a.name}: {a.type}" for a in f.args)
    if f.table is not None:
        return "\n".join([f"ROM {f.name}[{args}] -> {f.ret_type}",
                          f"  {len(f.table)} words: {table_preview(f.table, 64)}"])  # fmt: skip
    return "\n".join([f"def {f.name}({args}) -> {f.ret_type}:", *stmts_str(f.body, 1)])


def build_schematic(m: ir.Module) -> Schematic:
    """The schematic of one module (instances are not flattened)."""
    return _Builder(m).build()


def build_schematics(design: ir.Design) -> list[Schematic]:
    """One schematic per module, top module first, then its submodules.

    Extern modules have a schematic only when they carry a simulation model.
    """
    return [build_schematic(m) for m in reversed(design.modules) if not m.extern or m.has_model]


__all__ = ["Cell", "Edge", "Pin", "Schematic", "build_schematic", "build_schematics"]
