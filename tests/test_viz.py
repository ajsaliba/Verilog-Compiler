import json
import re
import shutil
import subprocess
from itertools import pairwise

import pytest

from py2verilog.cli import main
from py2verilog.compiler import compile_file
from py2verilog.errors import CompileError
from py2verilog.viz import build_schematic, build_schematics, layout, render
from py2verilog.viz.html import split_verilog

from conftest import EXAMPLES, FIXTURES, example

SOURCES = sorted(EXAMPLES.glob("*.py")) + sorted(FIXTURES.glob("*.py"))


def kinds(s):
    return [c.kind for c in s.cells]


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.stem)
def test_every_pin_is_wired_exactly_once(path):
    """Every input pin of every cell is fed by one net or tied to a constant."""
    for s in build_schematics(compile_file(path).design):
        cells = {c.id: c for c in s.cells}
        fed: dict[tuple[str, int], int] = {}
        for e in s.edges:
            assert e.src in cells and e.dst in cells
            assert e.src_pin < len(cells[e.src].outputs)
            assert e.dst_pin < len(cells[e.dst].inputs)
            fed[(e.dst, e.dst_pin)] = fed.get((e.dst, e.dst_pin), 0) + 1
        for c in s.cells:
            for i, p in enumerate(c.inputs):
                n = fed.get((c.id, i), 0)
                assert n + (p.const is not None) == 1, f"{s.module}: {c.label}.{p.name or i}"
        assert not [c for c in s.cells if c.title.startswith("undriven")]


@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.stem)
def test_layout_places_cells_without_overlap(path):
    for s in build_schematics(compile_file(path).design):
        lay = layout(s)
        assert len(lay.routes) == len(s.edges)
        boxes = list(lay.boxes.values())
        for i, a in enumerate(boxes):
            assert a.x >= 0 and a.y >= 0
            assert a.x + a.w <= lay.width and a.y + a.h <= lay.height
            for b in boxes[i + 1 :]:
                apart = a.x + a.w <= b.x or b.x + b.w <= a.x or a.y + a.h <= b.y or b.y + b.h <= a.y
                assert apart, f"{s.module}: cells overlap"
        for e, r in zip(s.edges, lay.routes, strict=True):
            assert r.points[0] == lay.boxes[e.src].out_pin(e.src_pin)
            assert r.points[-1] == lay.boxes[e.dst].in_pin(e.dst_pin)


def test_inputs_left_outputs_right():
    s = build_schematic(example("adder").design.module("add_sub"))
    lay = layout(s)
    xs = {c.kind: [] for c in s.cells}
    for c in s.cells:
        xs[c.kind].append(lay.boxes[c.id].x)
    assert max(xs["input"]) < min(xs["op"]) and max(xs["op"]) < min(xs["output"])


def test_combinational_cells_and_constants():
    s = build_schematic(example("counter").design.top)
    eq = [c for c in s.cells if c.kind == "op" and c.label == "=="]
    assert sorted(c.inputs[1].const for c in eq) == ["0", "255"]
    assert {c.label for c in s.cells if c.kind == "op"} == {"&&", "||", "!", "=="}


def test_registers_get_clock_reset_and_feedback():
    s = build_schematic(example("counter").design.top)
    (reg,) = [c for c in s.cells if c.kind == "reg"]
    (nxt,) = [c for c in s.cells if c.kind == "seq"]
    assert reg.label == "state" and [p.name for p in reg.inputs] == ["D", "clk", "rst"]
    assert "reset to 0" in reg.title
    into = {e.dst_pin: e for e in s.edges if e.dst == reg.id}
    assert into[0].src == nxt.id
    assert (into[1].kind, into[1].net) == ("clock", "clk")
    assert (into[2].kind, into[2].net) == ("reset", "rst")
    # Q feeds back into the next-state logic and is drawn as a loop.
    lay = layout(s)
    back = [
        r for e, r in zip(s.edges, lay.routes, strict=True) if e.src == reg.id and e.dst == nxt.id
    ]
    assert len(back) == 1 and back[0].back
    assert "state <= value" in nxt.detail and nxt.line is not None


def test_async_reset_and_enum_constants():
    s = build_schematic(example("traffic_light").design.top)
    regs = {c.label: c for c in s.cells if c.kind == "reg"}
    assert set(regs) == {"state", "timer"}
    assert "async reset" in regs["state"].title
    consts = [p.const for c in s.cells for p in c.inputs if p.const]
    assert "Light_RED" in consts


def test_memories_and_read_ports():
    s = build_schematic(example("register_file").design.top)
    (mem,) = [c for c in s.cells if c.kind == "mem"]
    reads = [c for c in s.cells if c.kind == "memread"]
    assert mem.label == "regs" and [p.name for p in mem.inputs] == ["write", "clk"]
    assert len(reads) == 2
    assert all(any(e.src == mem.id and e.dst == r.id for e in s.edges) for r in reads)
    # rdata_a is both an output and read internally: one net, two sinks.
    (out_a,) = [c for c in s.cells if c.label == "rdata_a"]
    (drv,) = [e for e in s.edges if e.dst == out_a.id]
    assert sum(e.key == drv.key for e in s.edges) == 2


def test_hierarchy_instances_and_bit_selects():
    d = example("ripple_carry").design
    top, child = build_schematics(d)
    assert (top.module, child.module) == ("ripple_carry_adder", "full_adder")
    insts = top.instances()
    assert [c.target for c in insts] == ["full_adder"] * 4
    assert [p.name for p in insts[0].inputs] == ["a", "b", "cin"]
    # carry chain: cout of each adder feeds cin of the next
    for a, b in pairwise(insts):
        assert any(
            e.src == a.id and e.src_pin == 1 and e.dst == b.id and e.dst_pin == 2 for e in top.edges
        )
    selects = {e.select for e in top.edges if e.dst == insts[2].id}
    assert "[2]" in selects


def test_function_calls_carry_their_body():
    d = example("bit_tricks").design
    s = build_schematic(d.module("bit_reverse"))
    (call,) = [c for c in s.cells if c.kind == "call"]
    assert call.label == "parity()" and call.detail.startswith("def parity(")
    (blk,) = [c for c in s.cells if c.kind == "comb"]
    assert blk.title.startswith("always @(*)")


def test_selects_are_not_duplicated_through_aliases():
    for s in build_schematics(compile_file(FIXTURES / "width_torture.py").design):
        for e in s.edges:
            assert not re.search(r"(\[[^\]]+\])\1", e.select), e.select


def test_render_formats_are_deterministic():
    result = example("ripple_carry")
    for fmt in ("html", "svg", "dot", "json"):
        assert render(result, fmt) == render(example("ripple_carry"), fmt)


def test_render_svg_is_wellformed():
    import xml.etree.ElementTree as ET

    svg = render(example("traffic_light"), "svg")
    root = ET.fromstring(svg)
    assert root.tag.endswith("svg") and root.get("data-module") == "TrafficLight"
    assert "prefers-color-scheme: dark" in svg


def test_render_json_and_module_filter():
    data = json.loads(render(example("bit_tricks"), "json"))
    assert data["top"] == data["modules"][0]["module"]
    assert {m["module"] for m in data["modules"]} >= {"popcount", "gray_code"}
    one = json.loads(render(example("bit_tricks"), "json", module="gray_code"))
    assert [m["module"] for m in one["modules"]] == ["gray_code"]


def test_render_unknown_module_and_format():
    with pytest.raises(CompileError, match="module 'nope' not found"):
        render(example("adder"), "html", module="nope")
    with pytest.raises(ValueError, match="unknown format"):
        render(example("adder"), "png")


def test_html_embeds_every_module_and_its_verilog():
    result = example("ripple_carry")
    page = render(result, "html")
    assert (
        page.startswith("<!doctype html>") and "<title>ripple_carry_adder schematic</title>" in page
    )
    payload = re.search(r'<script id="data" type="application/json">(.*?)</script>', page, re.S)
    data = json.loads(payload.group(1))
    assert set(data["modules"]) == {"ripple_carry_adder", "full_adder"}
    assert data["modules"]["full_adder"]["verilog"].startswith("module full_adder")
    assert "http://" not in page.replace("http://www.w3.org", "")  # works offline


def test_split_verilog_keeps_doc_comments():
    parts = split_verilog(example("ripple_carry").verilog)
    assert list(parts) == ["full_adder", "ripple_carry_adder"]
    assert parts["ripple_carry_adder"].startswith("// N full adders")
    assert parts["full_adder"].rstrip().endswith("endmodule")


def test_dot_output():
    dot = render(example("counter"), "dot")
    assert dot.startswith('digraph "Counter" {') and dot.count("{") == dot.count("}")
    assert "rankdir=LR" in dot and 'style=dashed, color="#cf222e"' in dot


@pytest.mark.skipif(shutil.which("dot") is None, reason="Graphviz not installed")
@pytest.mark.parametrize("path", SOURCES, ids=lambda p: p.stem)
def test_dot_renders_with_graphviz(path):
    dot = render(compile_file(path), "dot")
    proc = subprocess.run(["dot", "-Tsvg"], input=dot, capture_output=True, text=True)
    assert proc.returncode == 0, proc.stderr


# --------------------------------------------------------------------- CLI


def test_cli_viz_writes_html_by_default(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["viz", str(EXAMPLES / "counter.py")]) == 0
    assert (tmp_path / "counter_schematic.html").read_text(encoding="utf-8").startswith("<!doctype")
    assert "wrote counter_schematic.html" in capsys.readouterr().err


def test_cli_viz_format_from_extension(tmp_path):
    out = tmp_path / "rc.svg"
    assert (
        main(["viz", str(EXAMPLES / "ripple_carry.py"), "-o", str(out), "--module", "full_adder"])
        == 0
    )
    assert 'data-module="full_adder"' in out.read_text(encoding="utf-8")


def test_cli_viz_stdout_formats(capsys):
    assert main(["viz", str(EXAMPLES / "adder.py"), "-f", "dot"]) == 0
    assert capsys.readouterr().out.startswith('digraph "add_sub"')
    assert main(["viz", str(EXAMPLES / "adder.py"), "--format", "json", "--top", "adder"]) == 0
    assert json.loads(capsys.readouterr().out)["top"] == "adder"


def test_cli_viz_errors(tmp_path, capsys):
    assert main(["viz", str(EXAMPLES / "adder.py"), "-f", "dot", "--module", "nope"]) == 1
    assert "module 'nope' not found" in capsys.readouterr().err
    bad = tmp_path / "bad.py"
    bad.write_text(
        "from py2verilog import *\n@module\ndef f(a: UInt[4]) -> UInt[4]:\n    return a / 2\n"
    )
    assert main(["viz", str(bad), "-f", "svg"]) == 1
    assert "true division" in capsys.readouterr().err
    assert main(["viz", str(tmp_path / "missing.py")]) == 2
