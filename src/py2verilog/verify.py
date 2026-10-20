"""Differential verification: IR simulator vs. the generated Verilog under Icarus.

1. Random input vectors are generated for the top module.
2. The IR simulator (:mod:`py2verilog.sim`) produces the expected outputs.
3. A self-checking Verilog testbench applies the same vectors to the generated
   design under ``iverilog``/``vvp`` and reports any mismatch.

Each cycle the data inputs (and resets, and the values the outside world drives
onto inout pads) change first and the outputs are compared; then every secondary
clock takes a random level while the main clock rises, and the main clock falls.
Extern modules are simulated with their Python models; a design that uses an
extern without one cannot be verified and is reported as skipped.
"""

from __future__ import annotations

import os
import random
import shutil
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from . import ir
from .hwtypes import MemType, to_bits
from .sim import Simulator, blackboxes

Vector = dict[str, int]


@dataclass
class VerifyResult:
    ok: bool
    cycles: int
    mismatches: list[str] = field(default_factory=list)
    log: str = ""
    skipped: str | None = None  # why the module could not be verified


def find_tool(name: str) -> str | None:
    """Locate an executable on PATH or in ``$PY2VERILOG_TOOLS``."""
    extra = os.environ.get("PY2VERILOG_TOOLS")
    if extra:
        for d in extra.split(os.pathsep):
            for cand in (Path(d) / name, Path(d) / f"{name}.exe"):
                if cand.is_file():
                    return str(cand)
    return shutil.which(name)


def iverilog_available() -> bool:
    return find_tool("iverilog") is not None and find_tool("vvp") is not None


def secondary_clocks(module: ir.Module) -> list[ir.Signal]:
    return [c for c in module.clocks if c is not module.clock]


def random_vectors(module: ir.Module, cycles: int, seed: int = 0) -> list[Vector]:
    """Random inputs per cycle: data, resets, inout pads and secondary clock levels."""
    rng = random.Random(seed)
    vectors: list[Vector] = []
    for c in range(cycles):
        v: Vector = {}
        for p in [*module.data_inputs, *module.inouts]:
            t = p.htype
            # Bias towards edge values, which find more bugs than uniform noise.
            pick = rng.random()
            if pick < 0.1:
                v[p.name] = t.min
            elif pick < 0.2:
                v[p.name] = t.max
            elif pick < 0.25:
                v[p.name] = 0
            else:
                v[p.name] = rng.randint(t.min, t.max)
        for rst in module.resets:
            asserted = c < 2 or rng.random() < 0.03
            v[rst.name] = int(asserted != rst.active_low)
        for clk in secondary_clocks(module):
            v[clk.name] = rng.randint(0, 1)
        vectors.append(v)
    return vectors


def _split(module: ir.Module, v: Vector) -> tuple[Vector, Vector]:
    """(values applied at the start of the cycle, secondary clock levels)."""
    clocks = {c.name for c in secondary_clocks(module)}
    return {k: x for k, x in v.items() if k not in clocks}, {
        k: x for k, x in v.items() if k in clocks
    }


def expected_outputs(design: ir.Design, top: str, vectors: list[Vector]) -> list[Vector]:
    sim = Simulator(design, top)
    clk = sim.module.clock
    out: list[Vector] = []
    for v in vectors:
        data, clocks = _split(sim.module, v)
        sim.poke_many(data)
        out.append(sim.outputs())
        if clk is not None:
            sim.poke_many({**clocks, clk.name: 1})
            sim.poke(clk.name, 0)
    return out


def _registers(module: ir.Module, path: str) -> list[tuple[str, ir.Signal]]:
    """Every flip-flop and memory, by hierarchical path.

    The simulator starts all state at zero; the testbench does the same so the
    cycles before the first reset edge are comparable (Verilog would start at x).
    """
    regs: list[tuple[str, ir.Signal]] = []
    state: list[ir.Signal] = []
    for item in module.items:
        if isinstance(item, ir.AlwaysFF):
            for s in ir.walk_stmts(item.body + item.reset_body):
                if isinstance(s, ir.Assign) and ir.target_signal(s.target) not in state:
                    state.append(ir.target_signal(s.target))
        elif isinstance(item, ir.Instance):
            regs += _registers(item.module, f"{path}.{item.name}")
    for sig in module.signals:
        if sig.kind is ir.SigKind.MEM and sig not in state:
            state.append(sig)
    return regs + [(f"{path}.{sig.name}", sig) for sig in state]


def _pad(p: ir.Signal) -> str:
    return f"{p.name}_ext"


def _lit(value: int, width: int) -> str:
    return f"{width}'h{to_bits(value, width):x}"


def make_testbench(module: ir.Module, vectors: list[Vector], expected: list[Vector]) -> str:
    clk = module.clock
    lines = ["`timescale 1ns/1ps", "`default_nettype none", "", "module tb;"]
    for p in module.inputs:
        # Clocks start low without an x -> 0 event (that would be a falling edge).
        init = " = 1'b0" if p.role is ir.Role.CLOCK else ""
        lines.append(f"    reg {_rng(p.htype.width)}{p.name}{init};")
    for p in module.outputs:
        lines.append(f"    wire {_rng(p.htype.width)}{p.name};")
    for p in module.inouts:
        # The outside world drives each pad weakly; the design's own driver wins.
        lines.append(f"    wire {_rng(p.htype.width)}{p.name};")
        lines.append(f"    reg {_rng(p.htype.width)}{_pad(p)} = 0;")
        lines.append(f"    assign (weak0, weak1) {p.name} = {_pad(p)};")
    lines.append("    integer errors = 0;")
    lines.append("")
    conns = ", ".join(f".{p.name}({p.name})" for p in module.ports)
    lines.append(f"    {module.name} dut ({conns});")
    lines.append("")
    lines.append("    task check;")
    lines.append("        input integer cycle;")
    lines.append("        input [8*32-1:0] name;")
    lines.append("        input [1023:0] got;")
    lines.append("        input [1023:0] want;")
    lines.append("        begin")
    lines.append("            if (got !== want) begin")
    lines.append(
        '                $display("MISMATCH cycle %0d %0s: got %h expected %h", cycle, name, got, want);'
    )
    lines.append("                errors = errors + 1;")
    lines.append("            end")
    lines.append("        end")
    lines.append("    endtask")
    lines.append("")
    lines.append("    initial begin")
    for path, sig in _registers(module, "dut"):
        if isinstance(sig.type, MemType):
            contents = sig.init or (0,) * sig.type.depth
            w = sig.type.elem.width
            for i in range(0, sig.type.depth, 8):
                words = " ".join(f"{path}[{j}] = {_lit(contents[j], w)};"
                                 for j in range(i, min(i + 8, sig.type.depth)))  # fmt: skip
                lines.append(f"        {words}")
        else:
            lines.append(f"        {path} = 0;")

    def target(name: str) -> str:
        port = module.port(name)
        return _pad(port) if port.kind is ir.SigKind.INOUT else name

    for c, (vec, exp) in enumerate(zip(vectors, expected, strict=True)):
        data, clocks = _split(module, vec)
        assigns = " ".join(
            f"{target(k)} = {_lit(v, module.port(k).htype.width)};" for k, v in data.items()
        )
        lines.append(f"        {assigns}")
        lines.append("        #1;")
        for name, value in exp.items():
            w = module.port(name).htype.width
            got = f"{{{1024 - w}'d0, {name}}}" if w < 1024 else name
            lines.append(
                f'        check({c}, "{name}", {got}, {{{1024 - w}\'d0, {_lit(value, w)}}});'
            )
        if clk is not None:
            others = "".join(f"{k} = 1'b{v}; " for k, v in clocks.items())
            lines.append(f"        {others}{clk.name} = 1'b1; #1; {clk.name} = 1'b0; #1;")
    lines.append(
        '        if (errors == 0) $display("PASS"); else $display("FAIL: %0d mismatches", errors);'
    )
    lines.append("        $finish;")
    lines.append("    end")
    lines.append("endmodule")
    return "\n".join(lines) + "\n"


def _rng(width: int) -> str:
    return f"[{width - 1}:0] " if width > 1 else ""


def run_iverilog(verilog: str, testbench: str, workdir: Path | None = None) -> tuple[bool, str]:
    iverilog, vvp = find_tool("iverilog"), find_tool("vvp")
    if not iverilog or not vvp:
        raise FileNotFoundError("Icarus Verilog (iverilog, vvp) not found on PATH")
    # iverilog launches helper programs (ivlpp, ivl) that need the tool directory's
    # shared libraries, so make sure it is on PATH for the child processes.
    env = dict(os.environ)
    env["PATH"] = os.pathsep.join([str(Path(iverilog).parent), env.get("PATH", "")])
    with tempfile.TemporaryDirectory(prefix="py2v_") as tmp:
        d = Path(workdir or tmp)
        d.mkdir(parents=True, exist_ok=True)
        (d / "design.v").write_text(verilog, encoding="utf-8")
        (d / "tb.v").write_text(testbench, encoding="utf-8")
        build = subprocess.run(
            [
                iverilog,
                "-g2005",
                "-Wall",
                "-o",
                str(d / "sim.vvp"),
                str(d / "tb.v"),
                str(d / "design.v"),
            ],
            capture_output=True,
            text=True,
            env=env,
        )
        if build.returncode != 0:
            return False, f"iverilog failed ({build.returncode}):\n{build.stdout}{build.stderr}"
        run = subprocess.run(
            [vvp, "-n", str(d / "sim.vvp")], capture_output=True, text=True, timeout=600, env=env
        )
        out = build.stderr + run.stdout + run.stderr
        if run.returncode != 0:
            out = f"vvp failed ({run.returncode}):\n{out}"
        return run.returncode == 0 and "PASS" in run.stdout and "MISMATCH" not in run.stdout, out


def verify(design: ir.Design, verilog: str, top: str | None = None, cycles: int = 200, seed: int = 0,
           workdir: Path | None = None) -> VerifyResult:  # fmt: skip
    """Check one module (default: the top) against the reference model.

    ``verilog`` is the compiled design; when the design contains Extern modules it is
    re-emitted with their simulation models so Icarus can run it.
    """
    module = design.module(top) if top else design.top
    if module.extern:
        return VerifyResult(True, 0, skipped=f"'{module.name}' is an extern module")
    missing = blackboxes(module)
    if missing:
        return VerifyResult(
            True, 0, skipped=f"uses extern modules without a simulation model: {', '.join(missing)}"
        )
    if any(m.extern for m in design.modules):
        from .backend.verilog import emit_verilog

        verilog = emit_verilog(design, externs="model")
    vectors = random_vectors(module, cycles, seed)
    expected = expected_outputs(design, module.name, vectors)
    tb = make_testbench(module, vectors, expected)
    ok, log = run_iverilog(verilog, tb, workdir)
    mismatches = [ln for ln in log.splitlines() if ln.startswith("MISMATCH")]
    return VerifyResult(ok, cycles, mismatches, log)
