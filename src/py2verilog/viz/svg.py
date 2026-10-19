"""Draw a laid-out schematic as SVG."""

from __future__ import annotations

from html import escape
from itertools import pairwise

from .layout import HEADER, PORT_KINDS, SMALL_KINDS, Box, Layout, Route, header_text, layout
from .netlist import Cell, Edge, Schematic

STYLE = """
.schematic { font: 12px ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
.schematic text { fill: var(--sx-text, #1f2328); dominant-baseline: central; }
.schematic .cell > .shape { fill: var(--sx-fill, #ffffff); stroke: var(--sx-stroke, #57606a); stroke-width: 1.3; }
.schematic .k-input > .shape { fill: var(--sx-in, #ddf4ff); stroke: var(--sx-in-s, #0969da); }
.schematic .k-output > .shape { fill: var(--sx-out, #dafbe1); stroke: var(--sx-out-s, #1a7f37); }
.schematic .k-op > .shape, .schematic .k-concat > .shape, .schematic .k-repeat > .shape,
.schematic .k-index > .shape, .schematic .k-mux > .shape { fill: var(--sx-op, #fff8c5); stroke: var(--sx-op-s, #9a6700); }
.schematic .k-reg > .shape, .schematic .k-mem > .shape { fill: var(--sx-reg, #ffebe9); stroke: var(--sx-reg-s, #cf222e); }
.schematic .k-seq > .shape { fill: var(--sx-seq, #fff1e5); stroke: var(--sx-seq-s, #bc4c00); }
.schematic .k-comb > .shape, .schematic .k-call > .shape, .schematic .k-memread > .shape { fill: var(--sx-comb, #fbefff); stroke: var(--sx-comb-s, #8250df); }
.schematic .k-instance > .shape { fill: var(--sx-inst, #f6f8fa); stroke: var(--sx-inst-s, #24292f); stroke-width: 2; }
.schematic .header { font-weight: 600; }
.schematic .op { font-weight: 700; font-size: 13px; }
.schematic .pin-name, .schematic .const, .schematic .bus, .schematic .sel, .schematic .net-name { font-size: 10px; }
.schematic .pin-name, .schematic .bus, .schematic .sel { fill: var(--sx-muted, #57606a); }
.schematic .const { fill: var(--sx-const, #8250df); }
.schematic .net-name { fill: var(--sx-net, #0969da); }
.schematic .band { fill: var(--sx-stroke, #57606a); opacity: .12; }
.schematic .pin { fill: var(--sx-stroke, #57606a); }
.schematic .edge { fill: none; stroke: var(--sx-wire, #6e7781); stroke-width: 1.4; }
.schematic .edge.bus { stroke-width: 2.8; }
.schematic .edge.clock { stroke: var(--sx-clk, #cf222e); stroke-dasharray: 5 3; }
.schematic .edge.reset { stroke: var(--sx-rst, #bc4c00); stroke-dasharray: 2 3; }
.schematic .edge.back { stroke-linejoin: round; }
.schematic .hit { fill: none; stroke: transparent; stroke-width: 10; }
"""

DARK_STYLE = """
@media (prefers-color-scheme: dark) { .schematic {
  --sx-text: #e6edf3; --sx-fill: #161b22; --sx-stroke: #8b949e; --sx-muted: #8b949e;
  --sx-in: #0c2d6b; --sx-in-s: #4493f8; --sx-out: #0f3d1f; --sx-out-s: #3fb950;
  --sx-op: #3b2e00; --sx-op-s: #d29922; --sx-reg: #4c1418; --sx-reg-s: #f85149;
  --sx-seq: #3d1d00; --sx-seq-s: #db6d28; --sx-comb: #2a1748; --sx-comb-s: #a371f7;
  --sx-inst: #21262d; --sx-inst-s: #c9d1d9; --sx-wire: #8b949e; --sx-clk: #f85149;
  --sx-rst: #db6d28; --sx-const: #d2a8ff; --sx-net: #79c0ff; } }
"""


def _f(v: float) -> str:
    return f"{v:.1f}".rstrip("0").rstrip(".")


def _t(x: float, y: float, text: str, cls: str = "", anchor: str = "middle") -> str:
    c = f' class="{cls}"' if cls else ""
    return f'<text x="{_f(x)}" y="{_f(y)}" text-anchor="{anchor}"{c}>{escape(text)}</text>'


def _poly(points: list[tuple[float, float]]) -> str:
    pts = " ".join(f"{_f(x)},{_f(y)}" for x, y in points)
    return f'<polygon class="shape" points="{pts}"/>'


def path_d(route: Route) -> str:
    pts = route.points
    d = [f"M{_f(pts[0][0])},{_f(pts[0][1])}"]
    for (x0, y0), (x1, y1) in pairwise(pts):
        dx = x1 - x0
        if not route.back and dx > 1 and abs(y1 - y0) > 0.5:
            d.append(f"C{_f(x0 + dx / 2)},{_f(y0)} {_f(x1 - dx / 2)},{_f(y1)} {_f(x1)},{_f(y1)}")
        else:
            d.append(f"L{_f(x1)},{_f(y1)}")
    return " ".join(d)


def _cell_svg(c: Cell, b: Box) -> str:
    w, h = b.w, b.h
    out = [
        f'<g class="cell k-{c.kind}" data-id="{c.id}" transform="translate({_f(b.x)},{_f(b.y)})">'
    ]
    if c.kind == "input":
        out.append(_poly([(0, 0), (w - 10, 0), (w, h / 2), (w - 10, h), (0, h)]))
        out.append(_t((w - 6) / 2, h / 2, c.label))
    elif c.kind == "output":
        out.append(_poly([(10, 0), (w, 0), (w, h), (10, h), (0, h / 2)]))
        out.append(_t((w + 6) / 2, h / 2, c.label))
    elif c.kind == "mux":
        out.append(_poly([(0, 0), (w, 12), (w, h - 12), (0, h)]))
        for i, name in enumerate(("s", "1", "0")[: len(c.inputs)]):
            out.append(_t(5, b.in_y[i], name, "pin-name", "start"))
        out.append(_t(w / 2 + 6, h / 2, "M", "op"))
    elif c.kind in SMALL_KINDS:
        r = min(h / 2, 14)
        out.append(
            f'<rect class="shape" width="{_f(w)}" height="{_f(h)}" rx="{_f(r)}" ry="{_f(r)}"/>'
        )
        out.append(_t(w / 2, h / 2, c.label, "op"))
    else:
        out.append(f'<rect class="shape" width="{_f(w)}" height="{_f(h)}" rx="4" ry="4"/>')
        out.append(f'<rect class="band" width="{_f(w)}" height="{HEADER}" rx="4" ry="4"/>')
        out.append(_t(w / 2, HEADER / 2, header_text(c), "header"))
        for i, p in enumerate(c.inputs):
            y = b.in_y[i]
            if p.name == "clk" and c.kind in ("reg", "mem"):
                out.append(
                    f'<path class="pin-name" d="M0,{_f(y - 5)} L7,{_f(y)} L0,{_f(y + 5)}" '
                    'fill="none" stroke="currentColor"/>'
                )
                out.append(_t(10, y, p.name, "pin-name", "start"))
            else:
                out.append(_t(6, y, p.name, "pin-name", "start"))
        for i, p in enumerate(c.outputs):
            out.append(_t(w - 6, b.out_y[i], p.name, "pin-name", "end"))
        if c.kind == "mem":
            for k in (1, 2, 3):
                y = h - 4 * k
                out.append(
                    f'<line class="pin-name" x1="{_f(w * 0.3)}" y1="{_f(y)}" '
                    f'x2="{_f(w * 0.7)}" y2="{_f(y)}" stroke="currentColor"/>'
                )
    for i, p in enumerate(c.inputs):
        y = b.in_y[i]
        if p.const is not None:
            out.append(f'<line class="edge" x1="-8" y1="{_f(y)}" x2="0" y2="{_f(y)}"/>')
            out.append(_t(-10, y, p.const, "const", "end"))
        if c.kind not in PORT_KINDS:
            out.append(f'<circle class="pin" cx="0" cy="{_f(y)}" r="2.2"/>')
    if c.kind not in PORT_KINDS:
        for i in range(len(c.outputs)):
            out.append(f'<circle class="pin" cx="{_f(w)}" cy="{_f(b.out_y[i])}" r="2.2"/>')
    out.append(f"<title>{escape(c.title or c.label)}</title></g>")
    return "".join(out)


def _edge_title(e: Edge) -> str:
    name = e.net or "(anonymous)"
    return f"{name}{e.select} - {e.width} bit{'s' if e.width != 1 else ''}"


def schematic_svg(s: Schematic, lay: Layout | None = None, *, standalone: bool = True) -> str:
    """The SVG drawing of one module."""
    lay = lay or layout(s)
    cells = {c.id: c for c in s.cells}
    w, h = lay.width, lay.height
    attrs = (
        f'class="schematic" viewBox="0 0 {_f(w)} {_f(h)}" width="{_f(w)}" height="{_f(h)}" '
        f'data-module="{escape(s.module)}"'
    )
    out = [f'<svg xmlns="http://www.w3.org/2000/svg" {attrs}>' if standalone else f"<svg {attrs}>"]
    if standalone:
        out.append(f"<title>{escape(s.module)}</title><style>{STYLE}{DARK_STYLE}</style>")
    out.append('<g class="edges">')
    labelled: set[str] = set()
    looped = {e.key for e, r in zip(s.edges, lay.routes, strict=True) if r.back}
    for i, (e, r) in enumerate(zip(s.edges, lay.routes, strict=True)):
        cls = ["edge"]
        if e.width > 1:
            cls.append("bus")
        if e.kind != "data":
            cls.append(e.kind)
        if r.back:
            cls.append("back")
        d = path_d(r)
        out.append(
            f'<g class="wire" data-edge="{i}" data-net="{e.key}" data-src="{e.src}" '
            f'data-dst="{e.dst}"><path class="{" ".join(cls)}" d="{d}"/>'
            f'<path class="hit" d="{d}"/><title>{escape(_edge_title(e))}</title></g>'
        )
    out.append('</g><g class="labels">')
    # Name each net driven by an (unnamed) operator output once, at its source, unless
    # the sink already shows the name; named pins and ports carry their own labels.
    net_name: dict[str, str] = {}
    for e in s.edges:
        src, dst = cells[e.src], cells[e.dst]
        if e.net and e.net != dst.label and not src.outputs[e.src_pin].name:
            net_name.setdefault(e.key, e.net)
    for e, r in zip(s.edges, lay.routes, strict=True):
        (x0, y0), (x1, y1) = r.points[0], r.points[-1]
        src = cells[e.src]
        if e.key not in labelled:
            labelled.add(e.key)
            if e.key in net_name:
                out.append(_t(x0 + 6, y0 - 7, net_name[e.key], "net-name", "start"))
            src_w = src.outputs[e.src_pin].width
            if src_w > 1:
                # Keep clear of the vertical leg of a feedback loop leaving this pin.
                dx = 24 if e.key in looped else 6
                out.append(_t(x0 + dx, y0 + 8, f"/{src_w}", "bus", "start"))
        if e.select:
            out.append(_t(x1 - 6, y1 - 7, e.select, "sel", "end"))
    out.append('</g><g class="cells">')
    for c in s.cells:
        out.append(_cell_svg(c, lay.boxes[c.id]))
    out.append("</g></svg>")
    return "".join(out)
