"""Synthesise (and place and route) every example for real FPGA families.

For each example's top module this runs Yosys' vendor flow (``synth_ice40``,
``synth_ecp5``, ``synth_gowin`` or ``synth_xilinx``) and, for iCE40 and ECP5 when
nextpnr is installed, place and route with unconstrained pins, then prints a
Markdown table of resources and the maximum clock frequency nextpnr reports.

    python scripts/fpga_build.py --family ice40 --out build/fpga
    python scripts/fpga_build.py --family xilinx --summary "$GITHUB_STEP_SUMMARY"

Extern modules become black-box stubs, except for the Xilinx flow where Yosys
knows the real primitives (OBUFDS, BUFG, MMCME2_BASE...). Examples whose top is
built around Xilinx clocking (``XILINX_TOPS``) are built on the other families from
their portable core, with the externs' Python models as logic, since nextpnr cannot
place a Xilinx primitive. The script fails if any synthesis or routing fails;
missing timing (Fmax below a target) is only reported.
"""

from __future__ import annotations

import argparse
import re
import shutil
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))

from py2verilog.compiler import compile_file  # noqa: E402
from py2verilog.verify import find_tool  # noqa: E402

FAMILIES: dict[str, dict[str, object]] = {
    # family: yosys command, nextpnr tool + arguments, cell patterns for LUTs / flip-flops / RAM
    "ice40": {
        "synth": "synth_ice40 -top {top} -json {json}",
        # synth_ice40 targets the HX family by default; the CT256 package has the I/O
        # for the widest examples (register_file needs 59 pins, the UP5K SG48 has 39).
        "pnr": ["nextpnr-ice40", "--hx8k", "--package", "ct256", "--pcf-allow-unconstrained"],
        "lut": r"SB_LUT4",
        "ff": r"SB_DFF\w*",
        "ram": r"SB_RAM40_4K\w*|SB_SPRAM256KA",
        "externs": "stub",
    },
    "ecp5": {
        "synth": "synth_ecp5 -top {top} -json {json}",
        "pnr": ["nextpnr-ecp5", "--25k", "--package", "CABGA381", "--lpf-allow-unconstrained"],
        "lut": r"LUT4|CCU2C",
        "ff": r"TRELLIS_FF",
        "ram": r"DP16KD|TRELLIS_DPR16X4",
        "externs": "stub",
    },
    "gowin": {
        "synth": "synth_gowin -top {top} -json {json}",
        "pnr": None,
        "lut": r"LUT[1-4]|ALU",
        "ff": r"DFF\w*",
        "ram": r"SDPB|DPB\w*|RAM16\w*",
        "externs": "stub",
    },
    "xilinx": {
        "synth": "synth_xilinx -family xc7 -top {top} -json {json}",
        "pnr": None,
        "lut": r"LUT[1-6]|CARRY4",
        "ff": r"FD[RSCP]E?",
        "ram": r"RAMB\w+|RAM\d+\w*",
        "externs": "omit",  # Yosys has the 7-series primitives
    },
}

# example: the portable core of a top that instantiates Xilinx-only primitives
XILINX_TOPS = {"hdmi": "Hdmi"}


@dataclass
class Result:
    example: str
    top: str
    ok: bool = True
    cells: dict[str, int] = field(default_factory=dict)
    fmax: dict[str, float] = field(default_factory=dict)
    note: str = ""


def count(cells: dict[str, int], pattern: str) -> int:
    rx = re.compile(rf"^(?:{pattern})$")
    return sum(n for name, n in cells.items() if rx.match(name.lstrip("\\$")))


def parse_stat(text: str) -> dict[str, int]:
    """Cell counts from the last ``stat`` report of a Yosys log (old and new layouts)."""
    block = text[text.rfind("Printing statistics") :]
    cells: dict[str, int] = {}
    # Yosys >= 0.5x: "      104   SB_LUT4" (cell lines are indented below "192 cells").
    for m in re.finditer(r"^\s+(\d+)\s{2,}(\$?[A-Za-z_][\w$\\]*)\s*$", block, re.M):
        cells[m.group(2)] = cells.get(m.group(2), 0) + int(m.group(1))
    if not cells:  # older releases: "     SB_LUT4      104"
        for m in re.finditer(r"^\s+(\$?[A-Za-z_][\w$\\]*)\s+(\d+)\s*$", block, re.M):
            cells[m.group(1)] = cells.get(m.group(1), 0) + int(m.group(2))
    return cells


def last_line(text: str) -> str:
    lines = text.strip().splitlines()
    return lines[-1] if lines else "(no output)"


def build(src: Path, family: str, out: Path) -> Result:
    cfg = FAMILIES[family]
    if family != "xilinx" and src.stem in XILINX_TOPS:
        result = compile_file(src, top=XILINX_TOPS[src.stem], externs="model")
    else:
        result = compile_file(src, externs=str(cfg["externs"]))
    top = result.design.top.name
    res = Result(src.stem, top)
    work = out / family / src.stem
    work.mkdir(parents=True, exist_ok=True)
    verilog = work / f"{src.stem}.v"
    verilog.write_text(result.verilog, encoding="utf-8", newline="\n")
    json = work / f"{top}.json"
    yosys = find_tool("yosys") or "yosys"
    script = f"read_verilog {verilog.as_posix()}; " + str(cfg["synth"]).format(
        top=top, json=json.as_posix()
    ) + "; stat"  # fmt: skip
    proc = subprocess.run([yosys, "-q", "-l", str(work / "yosys.log"), "-p", script],
                          capture_output=True, text=True)  # fmt: skip
    if proc.returncode != 0:
        res.ok, res.note = False, f"synthesis failed: {last_line(proc.stdout + proc.stderr)}"
        return res
    res.cells = parse_stat((work / "yosys.log").read_text(encoding="utf-8", errors="replace"))
    pnr = cfg["pnr"]
    if pnr is None:
        return res
    assert isinstance(pnr, list)
    tool = find_tool(pnr[0])
    if tool is None:
        res.note = f"{pnr[0]} not installed: synthesis only"
        return res
    route = subprocess.run([tool, *pnr[1:], "--json", str(json), "--timing-allow-fail",
                            "--log", str(work / "nextpnr.log")],
                           capture_output=True, text=True)  # fmt: skip
    text = route.stdout + route.stderr
    if route.returncode != 0:
        res.ok, res.note = False, f"place and route failed: {last_line(text)}"
        return res
    for m in re.finditer(r"Max frequency for clock\s+'([^']+)':\s+([\d.]+) MHz", text):
        res.fmax[m.group(1)] = float(m.group(2))  # the last report (after routing) wins
    return res


def table(results: list[Result], family: str) -> str:
    cfg = FAMILIES[family]
    lines = [
        f"### {family}",
        "",
        "| example | top | LUTs | FFs | RAM | Fmax (MHz) | |",
        "| --- | --- | ---: | ---: | ---: | --- | --- |",
    ]
    for r in results:
        luts = count(r.cells, str(cfg["lut"]))
        ffs = count(r.cells, str(cfg["ff"]))
        ram = count(r.cells, str(cfg["ram"]))
        fmax = ", ".join(f"{v:.0f}" for v in r.fmax.values()) or "-"
        status = "ok" if r.ok else "**FAIL**"
        lines.append(
            f"| {r.example} | {r.top} | {luts} | {ffs} | {ram} | {fmax} | {status} {r.note} |"
        )
    return "\n".join(lines) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--family", choices=sorted(FAMILIES), required=True)
    ap.add_argument("--out", type=Path, default=ROOT / "build" / "fpga")
    ap.add_argument("--summary", type=Path, help="append the Markdown table to this file")
    ap.add_argument("examples", nargs="*", help="example names (default: all)")
    args = ap.parse_args()
    if shutil.which("yosys") is None and find_tool("yosys") is None:
        print("error: yosys not found (set PY2VERILOG_TOOLS or install it)", file=sys.stderr)
        return 2
    names = args.examples or sorted(p.stem for p in (ROOT / "examples").glob("*.py"))
    results = []
    for name in names:
        r = build(ROOT / "examples" / f"{name}.py", args.family, args.out)
        print(f"{'ok  ' if r.ok else 'FAIL'} {name} ({r.top}) {r.note}", flush=True)
        results.append(r)
    md = table(results, args.family)
    print(md)
    if args.summary:
        with args.summary.open("a", encoding="utf-8") as fh:
            fh.write(md + "\n")
    return 0 if all(r.ok for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
