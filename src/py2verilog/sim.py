"""A cycle-based interpreter for the IR.

The simulator executes a compiled design directly in Python using the same
value semantics the frontend typed it with (:mod:`py2verilog.semantics`). It is
the *reference model*: ``py2verilog verify`` checks that the emitted Verilog,
run under Icarus Verilog, produces the same outputs cycle by cycle.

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
        for s in [*module.ports, *module.signals]:
            if isinstance(s.type, MemType):
                self.mems[s] = [0] * s.type.depth
            else:
                self.values[s] = 0
        self.children: dict[str, ModuleSim] = {
            item.name: ModuleSim(item.module)
            for item in module.items
            if isinstance(item, ir.Instance)
        }
        self._ffs = [i for i in module.items if isinstance(i, ir.AlwaysFF)]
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
        raise SimulationError(f"cannot evaluate {type(e).__name__}")

    def _call(self, e: ir.Call, local: dict[ir.Signal, int] | None) -> int:
        f = e.func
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

    def _async_reset_active(self) -> bool:
        return any(
            ff.async_reset and ff.reset is not None and self.values[ff.reset] for ff in self._ffs
        )

    def settle(self) -> None:
        """Propagate combinational logic until nothing changes."""
        for _ in range(MAX_SETTLE_ITERATIONS):
            before = (dict(self.values), [list(m) for m in self.mems.values()])
            if self._async_reset_active():
                for ff in self._ffs:
                    if ff.async_reset and ff.reset is not None and self.values[ff.reset]:
                        self._exec(ff.reset_body, None, None)
            for item in self.module.items:
                if isinstance(item, ir.ContAssign):
                    self.values[item.target] = wrap(self.eval(item.value), item.target.htype)
                elif isinstance(item, ir.AlwaysComb):
                    self._exec(item.body, None, None)
                elif isinstance(item, ir.Instance):
                    child = self.children[item.name]
                    for port in item.module.inputs:
                        child.values[port] = wrap(self.eval(item.conns[port.name]), port.htype)
                    child.settle()
                    for port in item.module.outputs:
                        sig = item.output_signal(port.name)
                        self.values[sig] = child.values[port]
            after = (self.values, list(self.mems.values()))
            if before[0] == after[0] and before[1] == after[1]:
                return
        raise SimulationError(f"combinational loop in module '{self.module.name}' does not settle")

    # ------------------------------------------------------------------ clock

    def prepare_edge(self) -> None:
        """Compute register updates for a rising clock edge (values not yet visible)."""
        self._pending = []
        for ff in self._ffs:
            local = dict.fromkeys(_blocking_targets(ff.body), 0)
            for sig in local:
                local[sig] = self.values.get(sig, 0)
            if ff.reset is not None and self.values[ff.reset]:
                self._exec(ff.reset_body, local, self._pending)
            else:
                self._exec(ff.body, local, self._pending)
            for sig, v in local.items():  # blocking temporaries stay visible like regs
                self.values[sig] = v
        for child in self.children.values():
            child.prepare_edge()

    def commit_edge(self) -> None:
        for p in self._pending:
            if p.addr is not None:
                mem = self.mems[p.sig]
                if p.addr < len(mem):
                    mem[p.addr] = p.value
            else:
                self.values[p.sig] = _merge(self.values[p.sig], p.value, p.sig.htype, p.hi, p.lo)
        self._pending = []
        for child in self.children.values():
            child.commit_edge()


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


class Simulator:
    """Drive a compiled module by port name."""

    def __init__(self, design: ir.Design, top: str | None = None) -> None:
        module = design.module(top) if top else design.top
        self.module = module
        self.root = ModuleSim(module)
        self._ports = {p.name: p for p in module.ports}
        self.cycle = 0
        self.root.settle()

    @property
    def is_clocked(self) -> bool:
        return self.module.clock is not None

    def _port(self, name: str) -> ir.Signal:
        try:
            return self._ports[name]
        except KeyError:
            raise SimulationError(f"module '{self.module.name}' has no port '{name}'") from None

    def poke(self, name: str, value: int) -> None:
        port = self._port(name)
        if port.kind is not ir.SigKind.INPUT:
            raise SimulationError(f"'{name}' is not an input")
        self.root.values[port] = wrap(value, port.htype)
        self.root.settle()

    def peek(self, name: str) -> int:
        """The current value of a port (signed ports return negative numbers)."""
        return self.root.values[self._port(name)]

    def outputs(self) -> dict[str, int]:
        return {p.name: self.root.values[p] for p in self.module.outputs}

    def step(self, cycles: int = 1) -> None:
        """Apply ``cycles`` rising clock edges."""
        if not self.is_clocked:
            raise SimulationError(f"module '{self.module.name}' has no clock")
        for _ in range(cycles):
            self.root.prepare_edge()
            self.root.commit_edge()
            self.root.settle()
            self.cycle += 1

    def reset(self, cycles: int = 1) -> None:
        rst = self.module.reset
        if rst is None:
            return
        self.poke(rst.name, 1)
        if self.is_clocked:
            self.step(cycles)
        self.poke(rst.name, 0)

    def __call__(self, **inputs: int) -> dict[str, int]:
        """Combinational convenience: set inputs, return all outputs."""
        for k, v in inputs.items():
            self.poke(k, v)
        return self.outputs()
