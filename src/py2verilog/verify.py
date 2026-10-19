"""Differential verification: IR simulator vs. the generated Verilog under Icarus.

1. Random input vectors are generated for the top module.
2. The IR simulator (:mod:`py2verilog.sim`) produces the expected outputs.
3. A self-checking Verilog testbench applies the same vectors to the generated
   design under ``iverilog``/``vvp`` and reports any mismatch.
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
from .sim import Simulator

Vector = dict[str, int]


@dataclass
class VerifyResult:
    ok: bool
    cycles: int
    mismatches: list[str] = field(default_factory=list)
    log: str = ""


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


def random_vectors(module: ir.Module, cycles: int, seed: int = 0) -> list[Vector]:
    rng = random.Random(seed)
    rst = module.reset
    vectors: list[Vector] = []
    for c in range(cycles):
        v: Vector = {}
        for p in module.data_inputs:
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
        if rst is not None:
            v[rst.name] = 1 if c < 2 or rng.random() < 0.03 else 0
        vectors.append(v)
    return vectors


def expected_outputs(design: ir.Design, top: str, vectors: list[Vector]) -> list[Vector]:
    sim = Simulator(design, top)
    out: list[Vector] = []
    for v in vectors:
        for name, value in v.items():
            sim.poke(name, value)
        out.append(sim.outputs())
        if sim.is_clocked:
            sim.step()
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


def _lit(value: int, width: int) -> str:
    return f"{width}'h{to_bits(value, width):x}"


def make_testbench(module: ir.Module, vectors: list[Vector], expected: list[Vector]) -> str:
    clk = module.clock
    lines = ["`timescale 1ns/1ps", "`default_nettype none", "", "module tb;"]
    for p in module.inputs:
        lines.append(f"    reg {_rng(p.htype.width)}{p.name};")
    for p in module.outputs:
        lines.append(f"    wire {_rng(p.htype.width)}{p.name};")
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
    if clk is not None:
        lines.append(f"        {clk.name} = 1'b0;")
    for path, sig in _registers(module, "dut"):
        if isinstance(sig.type, MemType):
            for i in range(sig.type.depth):
                lines.append(f"        {path}[{i}] = 0;")
        else:
            lines.append(f"        {path} = 0;")
    for c, (vec, exp) in enumerate(zip(vectors, expected, strict=True)):
        assigns = " ".join(f"{k} = {_lit(v, module.port(k).htype.width)};" for k, v in vec.items())
        lines.append(f"        {assigns}")
        lines.append("        #1;")
        for name, value in exp.items():
            w = module.port(name).htype.width
            got = f"{{{1024 - w}'d0, {name}}}" if w < 1024 else name
            lines.append(
                f'        check({c}, "{name}", {got}, {{{1024 - w}\'d0, {_lit(value, w)}}});'
            )
        if clk is not None:
            lines.append(f"        {clk.name} = 1'b1; #1; {clk.name} = 1'b0; #1;")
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
    module = design.module(top) if top else design.top
    vectors = random_vectors(module, cycles, seed)
    expected = expected_outputs(design, module.name, vectors)
    tb = make_testbench(module, vectors, expected)
    ok, log = run_iverilog(verilog, tb, workdir)
    mismatches = [ln for ln in log.splitlines() if ln.startswith("MISMATCH")]
    return VerifyResult(ok, cycles, mismatches, log)
