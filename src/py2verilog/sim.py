"""A cycle-based interpreter for the IR.

The simulator executes a compiled design directly in Python using the same
value semantics the frontend typed it with (:mod:`py2verilog.semantics`). It is
the *reference model*: ``py2verilog verify`` checks that the emitted Verilog,
run under Icarus Verilog, produces the same outputs cycle by cycle.

Clocks are ordinary signals. Whenever inputs change, combinational logic is
settled and every ``@seq`` block whose clock went through its active edge
(rising, or falling for ``edge="falling"``) fires; the blocks triggered by the
same change all read the old register values, like Verilog non-blocking
assignments. Several clock domains, derived clocks and clocks produced by
submodules (a PLL model) therefore just work.

Example::

    sim = Simulator(result.design, "Counter")
    sim.reset()
    sim.poke("en", 1)
    sim.step()
    assert sim.peek("count") == 1
"""

from __future__ import annotations

from . import ir
from .hwtypes import HWType, MemType, wrap
from .semantics import eval_binop, eval_compare, eval_unary

MAX_SETTLE_ITERATIONS = 10_000
MAX_EDGE_ROUNDS = 1_000


class SimulationError(Exception):
    pass


class _Pending:
    """A non-blocking update waiting for the clock edge to complete."""

    __slots__ = ("addr", "hi", "lo", "sig", "value")

    def __init__(
        self, sig: ir.Signal, value: int, hi: int | None, lo: int | None, addr: int | None
    ) -> None:
        self.sig, self.value, self.hi, self.lo, self.addr = sig, value, hi, lo, addr


class ModuleSim:
    def __init__(self, module: ir.Module) -> None:
        self.module = module
        self.values: dict[ir.Signal, int] = {}
        self.mems: dict[ir.Signal, list[int]] = {}
        self.ext: dict[ir.Signal, int] = {p: 0 for p in module.inouts}  # driven from outside
        for s in [*module.ports, *module.signals]:
            if isinstance(s.type, MemType):
                self.mems[s] = list(s.init) if s.init is not None else [0] * s.type.depth
            else:
                self.values[s] = 0
        self.children: dict[str, ModuleSim] = {
            item.name: ModuleSim(item.module)
            for item in module.items
            if isinstance(item, ir.Instance)
        }
        self._ffs = [i for i in module.items if isinstance(i, ir.AlwaysFF)]
        self._last_clock: dict[int, int] = {}
        self._pending: list[_Pending] = []

    # ------------------------------------------------------------ evaluation

    def eval(self, e: ir.Expr, local: dict[ir.Signal, int] | None = None) -> int:
        if isinstance(e, ir.Const):
            return e.value
        if isinstance(e, ir.Ref):
            if local is not None and e.sig in local:
                return local[e.sig]
            return self.values[e.sig]
        if isinstance(e, ir.BinOp):
            return eval_binop(e.op, self.eval(e.a, local), self.eval(e.b, local), e.type)
        if isinstance(e, ir.Compare):
            return eval_compare(e.op, self.eval(e.a, local), self.eval(e.b, local))
        if isinstance(e, ir.Logic):
            a, b = self.eval(e.a, local) != 0, self.eval(e.b, local) != 0
            return int(a and b) if e.op == "and" else int(a or b)
        if isinstance(e, ir.Unary):
            return eval_unary(e.op, self.eval(e.a, local), e.a.type, e.type)
        if isinstance(e, ir.Mux):
            v = self.eval(e.a, local) if self.eval(e.cond, local) else self.eval(e.b, local)
            return wrap(v, e.type)
        if isinstance(e, ir.Slice):
            v = self.eval(e.base, local)
            return (v >> e.lo) & ((1 << (e.hi - e.lo + 1)) - 1)
        if isinstance(e, ir.Index):
            i = self.eval(e.index, local)
            if i >= e.base.type.width:
                return 0
            return (self.eval(e.base, local) >> i) & 1
        if isinstance(e, ir.MemRead):
            addr = self.eval(e.addr, local)
            mem = self.mems[e.mem]
            return mem[addr] if addr < len(mem) else 0
        if isinstance(e, ir.Concat):
            acc = 0
            for p in e.parts:
                w = p.type.width
                acc = (acc << w) | (self.eval(p, local) & ((1 << w) - 1))
            return acc
        if isinstance(e, ir.Repeat):
            w = e.part.type.width
            bits = self.eval(e.part, local) & ((1 << w) - 1)
            acc = 0
            for _ in range(e.count):
                acc = (acc << w) | bits
            return acc
        if isinstance(e, ir.Cast):
            return wrap(self.eval(e.a, local), e.type)
        if isinstance(e, ir.Call):
            return self._call(e, local)
        if isinstance(e, ir.Tristate):  # only reached for a pad driven by a submodule
            return wrap(self.eval(e.value, local), e.type)
        raise SimulationError(f"cannot evaluate {type(e).__name__}")

    def _call(self, e: ir.Call, local: dict[ir.Signal, int] | None) -> int:
        f = e.func
        if f.table is not None:  # ROM: direct lookup
            addr = wrap(self.eval(e.args[0], local), f.args[0].htype)
            return f.table[addr] if addr < len(f.table) else 0
        frame: dict[ir.Signal, int] = {}
        for formal, actual in zip(f.args, e.args, strict=True):
            frame[formal] = wrap(self.eval(actual, local), formal.htype)
        for s in [f.result, *f.locals]:
            frame[s] = 0
        self._exec(f.body, frame, None)
        return frame[f.result]

    # ------------------------------------------------------------- execution

    def _write(self, target: ir.LValue, value: int, local: dict[ir.Signal, int] | None,
               pending: list[_Pending] | None) -> None:  # fmt: skip
        if isinstance(target, ir.MemRead):
            addr = self.eval(target.addr, local)
            if pending is not None:
                pending.append(_Pending(target.mem, wrap(value, target.type), None, None, addr))
            elif addr < len(self.mems[target.mem]):
                self.mems[target.mem][addr] = wrap(value, target.type)
            return
        sig = ir.target_signal(target)
        if isinstance(target, ir.Ref):
            hi = lo = None
        elif isinstance(target, ir.Slice):
            hi, lo = target.hi, target.lo
        else:
            lo = hi = self.eval(target.index, local)
            if lo >= sig.htype.width:
                return
        if pending is not None:
            pending.append(_Pending(sig, value, hi, lo, None))
            return
        store = local if local is not None and sig in local else self.values
        store[sig] = _merge(store[sig], value, sig.htype, hi, lo)

    def _exec(self, stmts: list[ir.Stmt], local: dict[ir.Signal, int] | None,
              pending: list[_Pending] | None) -> None:  # fmt: skip
        for s in stmts:
            if isinstance(s, ir.Assign):
                value = self.eval(s.value, local)
                self._write(s.target, value, local, None if s.blocking else pending)
            elif isinstance(s, ir.If):
                self._exec(s.then if self.eval(s.cond, local) else s.else_, local, pending)
            elif isinstance(s, ir.Case):
                subject = wrap(self.eval(s.subject, local), s.subject.type)
                for item in s.items:
                    if any(wrap(v.value, s.subject.type) == subject for v in item.values):
                        self._exec(item.body, local, pending)
                        break
                else:
                    if s.default is not None:
                        self._exec(s.default, local, pending)

    # ----------------------------------------------------------------- comb

    def _in_reset(self, ff: ir.AlwaysFF) -> bool:
        return ff.reset is not None and ff.reset_active(self.values[ff.reset])

    def settle(self) -> None:
        """Propagate combinational logic until nothing changes."""
        for _ in range(MAX_SETTLE_ITERATIONS):
            before = (dict(self.values), [list(m) for m in self.mems.values()])
            for ff in self._ffs:
                if ff.async_reset and self._in_reset(ff):
                    self._exec(ff.reset_body, None, None)
            for p in self.ext:
                self.values[p] = self.ext[p]  # undriven pads read their external value
            for item in self.module.items:
                if isinstance(item, ir.ContAssign):
                    self._assign(item)
                elif isinstance(item, ir.AlwaysComb):
                    self._exec(item.body, None, None)
                elif isinstance(item, ir.Instance):
                    self._settle_child(item)
            after = (self.values, list(self.mems.values()))
            if before[0] == after[0] and before[1] == after[1]:
                return
        raise SimulationError(f"combinational loop in module '{self.module.name}' does not settle")

    def _assign(self, item: ir.ContAssign) -> None:
        t = item.target
        v = item.value
        if isinstance(v, ir.Tristate):
            # A pad reads what this module drives, or the outside world when released.
            if self.eval(v.enable):
                self.values[t] = wrap(self.eval(v.value), t.htype)
            else:
                self.values[t] = self.ext.get(t, 0)
            return
        self.values[t] = wrap(self.eval(v), t.htype)

    def _settle_child(self, item: ir.Instance) -> None:
        child = self.children[item.name]
        for port in item.module.inputs:
            child.values[port] = wrap(self.eval(item.conns[port.name]), port.htype)
        for port in item.module.inouts:
            pad = item.conns[port.name]
            assert isinstance(pad, ir.Ref)
            child.ext[port] = self.ext.get(pad.sig, 0)
        child.settle()
        for port in item.module.outputs:
            self.values[item.output_signal(port.name)] = child.values[port]
        for port in item.module.inouts:
            pad = item.conns[port.name]
            assert isinstance(pad, ir.Ref)
            self.values[pad.sig] = child.values[port]

    # ------------------------------------------------------------------ clock

    def mark_clocks(self) -> None:
        """Remember the current clock levels (no edges are pending afterwards)."""
        for ff in self._ffs:
            self._last_clock[id(ff)] = self.values[ff.clock]
        for child in self.children.values():
            child.mark_clocks()

    def triggered(self) -> list[tuple[ModuleSim, ir.AlwaysFF]]:
        """Blocks (here and below) whose clock had its active edge since the last look."""
        out: list[tuple[ModuleSim, ir.AlwaysFF]] = []
        for ff in self._ffs:
            now = self.values[ff.clock] & 1
            before = self._last_clock.get(id(ff), now)
            self._last_clock[id(ff)] = now
            if (before, now) == ((1, 0) if ff.negedge else (0, 1)):
                out.append((self, ff))
        for child in self.children.values():
            out.extend(child.triggered())
        return out

    def fire(self, ff: ir.AlwaysFF, pending: list[tuple[ModuleSim, _Pending]]) -> None:
        """Compute a block's register updates for its clock edge (not yet visible)."""
        local = dict.fromkeys(_blocking_targets(ff.body), 0)
        for sig in local:
            local[sig] = self.values.get(sig, 0)
        updates: list[_Pending] = []
        self._exec(ff.reset_body if self._in_reset(ff) else ff.body, local, updates)
        for sig, v in local.items():  # blocking temporaries stay visible like regs
            self.values[sig] = v
        pending.extend((self, u) for u in updates)

    def commit(self, p: _Pending) -> None:
        if p.addr is not None:
            mem = self.mems[p.sig]
            if p.addr < len(mem):
                mem[p.addr] = p.value
        else:
            self.values[p.sig] = _merge(self.values[p.sig], p.value, p.sig.htype, p.hi, p.lo)


def _blocking_targets(stmts: list[ir.Stmt]) -> list[ir.Signal]:
    out: list[ir.Signal] = []
    for s in ir.walk_stmts(stmts):
        if isinstance(s, ir.Assign) and s.blocking:
            sig = ir.target_signal(s.target)
            if sig not in out:
                out.append(sig)
    return out


def _merge(old: int, value: int, t: HWType, hi: int | None, lo: int | None) -> int:
    if hi is None or lo is None:
        return wrap(value, t)
    width = hi - lo + 1
    mask = ((1 << width) - 1) << lo
    bits = (old & ((1 << t.width) - 1) & ~mask) | ((value << lo) & mask)
    return wrap(bits, t)


def blackboxes(module: ir.Module) -> list[str]:
    """Extern modules without a simulation model used (transitively) by ``module``."""
    found: list[str] = []
    for item in module.items:
        if isinstance(item, ir.Instance):
            m = item.module
            if m.extern and not m.has_model:
                if m.name not in found:
                    found.append(m.name)
            else:
                found += [n for n in blackboxes(m) if n not in found]
    return found


class Simulator:
    """Drive a compiled module by port name."""

    def __init__(self, design: ir.Design, top: str | None = None) -> None:
        module = design.module(top) if top else design.top
        self.module = module
        self.root = ModuleSim(module)
        self._ports = {p.name: p for p in module.ports}
        self.cycle = 0
        self.root.settle()
        self.root.mark_clocks()

    @property
    def is_clocked(self) -> bool:
        return self.module.clock is not None

    def _port(self, name: str) -> ir.Signal:
        try:
            return self._ports[name]
        except KeyError:
            raise SimulationError(f"module '{self.module.name}' has no port '{name}'") from None

    def set(self, name: str, value: int) -> None:
        """Change an input (or the external value of an inout pad) without propagating."""
        port = self._port(name)
        if port.kind is ir.SigKind.INOUT:
            self.root.ext[port] = wrap(value, port.htype)
        elif port.kind is ir.SigKind.INPUT:
            self.root.values[port] = wrap(value, port.htype)
        else:
            raise SimulationError(f"'{name}' is not an input")

    def propagate(self) -> None:
        """Settle combinational logic and run every clock edge that results."""
        for _ in range(MAX_EDGE_ROUNDS):
            self.root.settle()
            fired = self.root.triggered()
            if not fired:
                return
            pending: list[tuple[ModuleSim, _Pending]] = []
            for msim, ff in fired:
                msim.fire(ff, pending)
            for msim, p in pending:
                msim.commit(p)
        raise SimulationError("clock edges keep triggering each other (a clock loop?)")

    def poke(self, name: str, value: int) -> None:
        self.set(name, value)
        self.propagate()

    def poke_many(self, values: dict[str, int]) -> None:
        """Change several inputs at once, then propagate (simultaneous changes)."""
        for k, v in values.items():
            self.set(k, v)
        self.propagate()

    def peek(self, name: str) -> int:
        """The current value of a port (signed ports return negative numbers)."""
        return self.root.values[self._port(name)]

    def outputs(self) -> dict[str, int]:
        """Every output, and the value seen on every inout pad."""
        return {
            p.name: self.root.values[p]
            for p in self.module.ports
            if p.kind in (ir.SigKind.OUTPUT, ir.SigKind.INOUT)
        }

    def step(self, cycles: int = 1, clock: str | None = None) -> None:
        """Apply ``cycles`` clock periods (rising then falling edge) to ``clock``."""
        clk = self._port(clock) if clock else self.module.clock
        if clk is None:
            raise SimulationError(f"module '{self.module.name}' has no clock")
        for _ in range(cycles):
            self.poke(clk.name, 1)
            self.poke(clk.name, 0)
            self.cycle += 1

    def reset(self, cycles: int = 1) -> None:
        """Assert every reset for ``cycles`` clock periods, then release them."""
        resets = self.module.resets
        if not resets:
            return
        self.poke_many({r.name: 0 if r.active_low else 1 for r in resets})
        if self.is_clocked:
            self.step(cycles)
        self.poke_many({r.name: 1 if r.active_low else 0 for r in resets})

    def __call__(self, **inputs: int) -> dict[str, int]:
        """Combinational convenience: set inputs, return all outputs."""
        self.poke_many(inputs)
        return self.outputs()
