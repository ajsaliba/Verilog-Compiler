"""Machine-readable schematic formats: Graphviz DOT and JSON."""

from __future__ import annotations

import json
from dataclasses import asdict

from .layout import header_text
from .netlist import Cell, Schematic

_DOT_SHAPES = {"input": "cds", "output": "cds"}
_DOT_COLORS = {
    "input": "#ddf4ff",
    "output": "#dafbe1",
    "reg": "#ffebe9",
    "mem": "#ffebe9",
    "seq": "#fff1e5",
    "comb": "#fbefff",
    "call": "#fbefff",
    "memread": "#fbefff",
    "instance": "#f6f8fa",
}


def _rec(text: str) -> str:
    """Escape text for a Graphviz record label."""
    for ch in '\\{}|<>"':
        text = text.replace(ch, "\\" + ch)
    return text


def _q(text: str) -> str:
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _pin_text(name: str, const: str | None) -> str:
    if const is not None:
        return f"{name}={const}" if name else const
    return name


def _dot_node(c: Cell) -> str:
    color = _DOT_COLORS.get(c.kind, "#fff8c5")
    if c.kind in _DOT_SHAPES:
        return (
            f"  {c.id} [shape={_DOT_SHAPES[c.kind]}, label={_q(c.label)}, "
            f'style=filled, fillcolor="{color}"];'
        )
    ins = "|".join(f"<i{i}> {_rec(_pin_text(p.name, p.const))}" for i, p in enumerate(c.inputs))
    outs = "|".join(f"<o{i}> {_rec(p.name)}" for i, p in enumerate(c.outputs))
    middle = _rec(header_text(c))
    label = (
        "{"
        + "|".join(
            part
            for part in (f"{{{ins}}}" if ins else "", middle, f"{{{outs}}}" if outs else "")
            if part
        )
        + "}"
    )
    return f'  {c.id} [shape=record, label="{label}", style="rounded,filled", fillcolor="{color}"];'


def schematic_dot(s: Schematic) -> str:
    """One ``digraph`` per module; render with ``dot -Tsvg``."""
    cells = {c.id: c for c in s.cells}
    out = [
        f"digraph {_q(s.module)} {{",
        '  rankdir=LR; splines=spline; node [fontname="monospace", fontsize=10];',
        '  edge [fontname="monospace", fontsize=9, arrowsize=0.6];',
    ]
    out += [_dot_node(c) for c in s.cells]
    for e in s.edges:
        src = e.src if cells[e.src].kind in _DOT_SHAPES else f"{e.src}:o{e.src_pin}"
        dst = e.dst if cells[e.dst].kind in _DOT_SHAPES else f"{e.dst}:i{e.dst_pin}"
        attrs = []
        label = f"{e.net}{e.select}" if e.net else e.select
        if label:
            attrs.append(f"label={_q(label)}")
        if e.width > 1:
            attrs.append("penwidth=2.2")
        if e.kind == "clock":
            attrs.append('style=dashed, color="#cf222e"')
        elif e.kind == "reset":
            attrs.append('style=dotted, color="#bc4c00"')
        suffix = f" [{', '.join(attrs)}]" if attrs else ""
        out.append(f"  {src} -> {dst}{suffix};")
    out.append("}")
    return "\n".join(out) + "\n"


def schematics_json(schematics: list[Schematic], top: str) -> str:
    data = {"top": top, "modules": [asdict(s) for s in schematics]}
    return json.dumps(data, indent=2) + "\n"
