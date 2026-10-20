"""Per-module and per-function state shared by the lowering passes."""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from .. import ir
from ..errors import Warning_
from ..hwtypes import BOOL, HWType, MemType

if TYPE_CHECKING:
    from .modules import Compiler
    from .program import Program

# Every keyword of Verilog-2005 and SystemVerilog (IEEE 1800-2017): tools such as
# Verilator and Yosys -sv read .v files as SystemVerilog, so none may be an identifier.
VERILOG_KEYWORDS = frozenset(
    """
    accept_on alias always always_comb always_ff always_latch and assert assign assume
    automatic before begin bind bins binsof bit break buf bufif0 bufif1 byte case casex casez
    cell chandle checker class clocking cmos config const constraint context continue cover
    covergroup coverpoint cross deassign default defparam design disable dist do edge else end
    endcase endchecker endclass endclocking endconfig endfunction endgenerate endgroup
    endinterface endmodule endpackage endprimitive endprogram endproperty endsequence
    endspecify endtable endtask enum event eventually expect export extends extern final
    first_match for force foreach forever fork forkjoin function generate genvar global highz0
    highz1 if iff ifnone ignore_bins illegal_bins implements implies import incdir include
    initial inout input inside instance int integer interconnect interface intersect join
    join_any join_none large let liblist library local localparam logic longint macromodule
    matches medium modport module nand negedge nettype new nexttime nmos nor noshowcancelled
    not notif0 notif1 null or output package packed parameter pmos posedge primitive priority
    program property protected pull0 pull1 pulldown pullup pulsestyle_ondetect
    pulsestyle_onevent pure rand randc randcase randsequence rcmos real realtime ref reg
    reject_on release repeat restrict return rnmos rpmos rtran rtranif0 rtranif1 s_always
    s_eventually s_nexttime s_until s_until_with scalared sequence shortint shortreal
    showcancelled signed small soft solve specify specparam static string strong strong0
    strong1 struct super supply0 supply1 sync_accept_on sync_reject_on table tagged task this
    throughout time timeprecision timeunit tran tranif0 tranif1 tri tri0 tri1 triand trior
    trireg type typedef union unique unique0 unsigned until until_with untyped use uwire var
    vectored virtual void wait wait_order wand weak weak0 weak1 while wildcard wire with within
    wor xnor xor
    """.split()  # noqa: SIM905 - one readable block of keywords
)

_IDENT = re.compile(r"[^A-Za-z0-9_]")


def sanitize(name: str) -> str:
    name = _IDENT.sub("_", name).strip("_") or "v"
    if name[0].isdigit():
        name = "v_" + name
    if name in VERILOG_KEYWORDS:
        name += "_"
    return name


class Namer:
    """Hands out unique Verilog identifiers within one scope."""

    def __init__(self, reserved: set[str] | None = None) -> None:
        self.used: set[str] = set(reserved or ())

    def fresh(self, base: str) -> str:
        base = sanitize(base)
        name, i = base, 1
        while name in self.used:
            name = f"{base}_{i}"
            i += 1
        self.used.add(name)
        return name

    def claim(self, name: str) -> bool:
        """Reserve an exact name; returns False if it was taken."""
        if name in self.used or sanitize(name) != name:
            return False
        self.used.add(name)
        return True


@dataclass
class ClassInfo:
    """Declared members of a class-based module."""

    signals: dict[str, ir.Signal] = field(default_factory=dict)
    kinds: dict[str, str] = field(default_factory=dict)  # attr -> declaration kind
    params: dict[str, int] = field(default_factory=dict)  # compile-time parameters


@dataclass
class Ctx:
    """What the lowering of one body (method / function module / helper) needs."""

    program: Program
    compiler: Compiler
    unit: ModuleBuilder | None  # None while lowering a helper function
    cls: ClassInfo | None = None
    outputs: list[tuple[str, HWType]] = field(default_factory=list)  # return keys
    where: str = "module"


class ModuleBuilder:
    def __init__(self, name: str, compiler: Compiler, loc: ir.SourceLoc | None = None) -> None:
        self.compiler = compiler
        self.namer = Namer(set(compiler.program.helper_defs) | set(compiler.program.tables))
        self.module = ir.Module(name=name, loc=loc)
        self.extern = False
        self._clock: ir.Signal | None = None
        self._reset: ir.Signal | None = None

    # ---------------------------------------------------------------- signals

    def add_port(self, name: str, t: HWType, kind: ir.SigKind, role: ir.Role = ir.Role.DATA,
                 loc: ir.SourceLoc | None = None) -> ir.Signal:  # fmt: skip
        vname = self.namer.fresh(name)
        if vname != name and loc is not None:
            self.compiler.program.diag.warnings.append(
                Warning_(f"port '{name}' is called '{vname}' in the Verilog ('{name}' is a "
                         "reserved word or already taken)", loc)
            )  # fmt: skip
        sig = ir.Signal(vname, t, kind, role=role, loc=loc)
        self.module.ports.append(sig)
        if role is ir.Role.CLOCK and self._clock is None:
            self._clock = sig  # the first clock / reset declared is the default one
        elif role is ir.Role.RESET and self._reset is None:
            self._reset = sig
        return sig

    def add_signal(self, base: str, t: HWType | MemType, kind: ir.SigKind = ir.SigKind.WIRE,
                   procedural: bool = False, loc: ir.SourceLoc | None = None) -> ir.Signal:  # fmt: skip
        sig = ir.Signal(self.namer.fresh(base), t, kind, procedural=procedural, loc=loc)
        self.module.signals.append(sig)
        return sig

    def adopt(self, sig: ir.Signal) -> ir.Signal:
        """Register a signal created elsewhere (e.g. a region variable)."""
        sig.name = self.namer.fresh(sig.name)
        self.module.signals.append(sig)
        return sig

    def emit(self, item: ir.Item) -> None:
        self.module.items.append(item)

    # --------------------------------------------------------- clock & reset

    @property
    def clock(self) -> ir.Signal | None:
        return self._clock

    @property
    def reset(self) -> ir.Signal | None:
        return self._reset

    def ensure_clock(self) -> ir.Signal:
        if self._clock is None:
            self.add_port("clk", BOOL, ir.SigKind.INPUT, ir.Role.CLOCK)
        assert self._clock is not None
        return self._clock

    def ensure_reset(self, active_low: bool = False) -> ir.Signal:
        """The default reset; created (``rst``, or ``rst_n`` if active low) when missing."""
        if self._reset is None:
            sig = self.add_port(
                "rst_n" if active_low else "rst", BOOL, ir.SigKind.INPUT, ir.Role.RESET
            )
            sig.active_low = active_low
        assert self._reset is not None
        return self._reset

    # -------------------------------------------------------------- instances

    def instantiate(self, sub: ir.Module, args: list[ir.Expr], kwargs: dict[str, ir.Expr],
                    loc: ir.SourceLoc | None, params: dict[str, ir.ParamValue] | None = None,
                    ) -> list[ir.Expr]:  # fmt: skip
        from .lower import LowerError

        ports = sub.data_inputs
        if len(args) > len(ports):
            raise LowerError(
                f"module '{sub.name}' takes {len(ports)} inputs but {len(args)} were given"
            )
        bound: dict[str, ir.Expr] = {p.name: a for p, a in zip(ports, args, strict=False)}
        special = {p.name: p for p in [*sub.clocks, *sub.resets, *sub.inouts]}
        given: dict[str, ir.Expr] = {}
        for name, v in kwargs.items():
            k = sanitize(name)  # Python names map to (keyword-escaped) port names
            if k in special:
                given[k] = v
                continue
            if k not in {p.name for p in ports}:
                raise LowerError(f"module '{sub.name}' has no input or parameter named '{k}'")
            if k in bound:
                raise LowerError(f"input '{k}' of module '{sub.name}' is given twice")
            bound[k] = v
        missing = [p.name for p in ports if p.name not in bound]
        missing += [p.name for p in sub.inouts if p.name not in given]
        if missing:
            raise LowerError(f"module '{sub.name}' is missing inputs: {', '.join(missing)}")

        inst = self.namer.fresh(f"u_{sub.name}")
        conns: dict[str, ir.Expr] = {}
        for p in ports:
            conns[p.name] = self._port_value(inst, p, bound[p.name], loc)
        for p in sub.clocks:
            if p.name in given:
                conns[p.name] = self._one_bit(sub, p, given[p.name], "clock")
            else:
                clk = self.ensure_clock()
                conns[p.name] = ir.Ref(clk.htype, clk)
        for p in sub.resets:
            if p.name in given:
                conns[p.name] = self._one_bit(sub, p, given[p.name], "reset")
                continue
            rst = self.ensure_reset(active_low=p.active_low)
            ref: ir.Expr = ir.Ref(rst.htype, rst)
            if rst.active_low != p.active_low:  # adapt the polarity: rst_n -> !rst_n
                ref = ir.Unary(BOOL, "not", ref)
            conns[p.name] = ref
        for p in sub.inouts:
            pad = given[p.name]
            if not (
                isinstance(pad, ir.Ref)
                and pad.sig.kind is ir.SigKind.INOUT
                and pad.sig.htype.width == p.htype.width
            ):
                raise LowerError(
                    f"inout '{p.name}' of module '{sub.name}' must be connected to an "
                    f"InOut[{p.type}] port of this module (`{p.name}=self.<pad>`)"
                )
            conns[p.name] = pad
        outs: list[ir.Expr] = []
        for p in sub.outputs:
            w = self.add_signal(f"{inst}_{p.name}", p.type, loc=loc)
            ref = ir.Ref(w.htype, w)
            conns[p.name] = ref
            outs.append(ref)
        self.emit(ir.Instance(inst, sub, conns, loc, params=dict(params or {})))
        return outs

    def _port_value(self, inst: str, p: ir.Signal, e: ir.Expr, loc: ir.SourceLoc | None) -> ir.Expr:
        # Simple expressions connect straight to the port; others go through a wire.
        direct = (
            isinstance(e, ir.Ref | ir.Const)
            or (isinstance(e, ir.Slice) and isinstance(e.base, ir.Ref))
            or (
                isinstance(e, ir.Index)
                and isinstance(e.base, ir.Ref)
                and isinstance(e.index, ir.Const)
            )
        )
        if direct and e.type.width == p.htype.width and e.type.signed == p.htype.signed:
            return e
        w = self.add_signal(f"{inst}_{p.name}", p.type, loc=loc)
        self.emit(ir.ContAssign(w, e, loc))
        return ir.Ref(w.htype, w)

    def _one_bit(self, sub: ir.Module, p: ir.Signal, e: ir.Expr, what: str) -> ir.Expr:
        from .lower import LowerError

        if e.type.width != 1:
            raise LowerError(f"{what} '{p.name}' of module '{sub.name}' needs a 1-bit signal")
        if isinstance(e, ir.Ref | ir.Const):
            return e
        w = self.add_signal(f"u_{sub.name}_{p.name}", BOOL)
        self.emit(ir.ContAssign(w, e))
        return ir.Ref(BOOL, w)
