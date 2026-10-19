"""A self-contained, interactive HTML schematic viewer (no network access needed)."""

from __future__ import annotations

import json
import re
from dataclasses import asdict
from html import escape

from .. import __version__
from .layout import layout
from .netlist import Schematic
from .svg import STYLE, schematic_svg


def split_verilog(text: str) -> dict[str, str]:
    """Map each module name to its ``module ... endmodule`` text (with its doc comment)."""
    out: dict[str, str] = {}
    pattern = re.compile(r"((?:^//[^\n]*\n)*)^module\s+(\w+).*?^endmodule\b", re.M | re.S)
    for m in pattern.finditer(text):
        out[m.group(2)] = m.group(0) + "\n"
    return out


def schematics_html(
    schematics: list[Schematic], top: str, source: str = "", verilog: str = ""
) -> str:
    """One page showing every module, navigable through the instance hierarchy."""
    code = split_verilog(verilog) if verilog else {}
    modules = {}
    for s in schematics:
        lay = layout(s)
        cells = {c.id: asdict(c) for c in s.cells}
        edges = [dict(asdict(e), key=e.key) for e in s.edges]
        stats = {
            "cells": sum(c.kind not in ("input", "output") for c in s.cells),
            "nets": len({e.key for e in s.edges}),
            "registers": sum(c.kind == "reg" for c in s.cells),
            "instances": sum(c.kind == "instance" for c in s.cells),
        }
        modules[s.module] = {
            "doc": s.doc or "",
            "verilog": code.get(s.module, ""),
            "svg": schematic_svg(s, lay, standalone=False),
            "cells": cells,
            "edges": edges,
            "stats": stats,
        }
    data = {"top": top, "source": source, "version": __version__, "modules": modules}
    payload = json.dumps(data, separators=(",", ":")).replace("</", "<\\/")
    title = f"{top} schematic"
    return (
        _TEMPLATE.replace("__TITLE__", escape(title))
        .replace("__SVGSTYLE__", STYLE)
        .replace("__DATA__", payload)
    )


_TEMPLATE = r"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root {
  --bg: #ffffff; --panel: #f6f8fa; --border: #d0d7de; --text: #1f2328; --muted: #57606a;
  --accent: #0969da; --hl: #fb8500; --code: #f6f8fa;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) { :root:not([data-theme="light"]) {
  --bg: #0d1117; --panel: #161b22; --border: #30363d; --text: #e6edf3; --muted: #8b949e;
  --accent: #4493f8; --hl: #ffa657; --code: #161b22; color-scheme: dark;
  --sx-text: #e6edf3; --sx-fill: #161b22; --sx-stroke: #8b949e; --sx-muted: #8b949e;
  --sx-in: #0c2d6b; --sx-in-s: #4493f8; --sx-out: #0f3d1f; --sx-out-s: #3fb950;
  --sx-op: #3b2e00; --sx-op-s: #d29922; --sx-reg: #4c1418; --sx-reg-s: #f85149;
  --sx-seq: #3d1d00; --sx-seq-s: #db6d28; --sx-comb: #2a1748; --sx-comb-s: #a371f7;
  --sx-inst: #21262d; --sx-inst-s: #c9d1d9; --sx-wire: #8b949e; --sx-clk: #f85149;
  --sx-rst: #db6d28; --sx-const: #d2a8ff; --sx-net: #79c0ff; } }
:root[data-theme="dark"] {
  --bg: #0d1117; --panel: #161b22; --border: #30363d; --text: #e6edf3; --muted: #8b949e;
  --accent: #4493f8; --hl: #ffa657; --code: #161b22; color-scheme: dark;
  --sx-text: #e6edf3; --sx-fill: #161b22; --sx-stroke: #8b949e; --sx-muted: #8b949e;
  --sx-in: #0c2d6b; --sx-in-s: #4493f8; --sx-out: #0f3d1f; --sx-out-s: #3fb950;
  --sx-op: #3b2e00; --sx-op-s: #d29922; --sx-reg: #4c1418; --sx-reg-s: #f85149;
  --sx-seq: #3d1d00; --sx-seq-s: #db6d28; --sx-comb: #2a1748; --sx-comb-s: #a371f7;
  --sx-inst: #21262d; --sx-inst-s: #c9d1d9; --sx-wire: #8b949e; --sx-clk: #f85149;
  --sx-rst: #db6d28; --sx-const: #d2a8ff; --sx-net: #79c0ff; }
* { box-sizing: border-box; }
html, body { margin: 0; height: 100%; }
body { background: var(--bg); color: var(--text); font: 14px/1.45 system-ui, -apple-system, "Segoe UI", sans-serif;
  display: grid; grid-template-columns: 300px 1fr; grid-template-rows: auto 1fr; height: 100vh; overflow: hidden; }
header { grid-column: 1 / 3; display: flex; align-items: center; gap: 12px; padding: 8px 16px;
  border-bottom: 1px solid var(--border); background: var(--panel); flex-wrap: wrap; }
header h1 { font-size: 15px; margin: 0; font-weight: 600; }
header .src { color: var(--muted); font-size: 12px; }
#crumbs { display: flex; gap: 4px; flex-wrap: wrap; font-size: 13px; }
#crumbs a { color: var(--accent); cursor: pointer; text-decoration: none; }
#crumbs span.sep { color: var(--muted); }
.spacer { flex: 1; }
button, input { font: inherit; color: var(--text); background: var(--bg); border: 1px solid var(--border);
  border-radius: 6px; padding: 3px 9px; }
button { cursor: pointer; }
button:hover { border-color: var(--accent); }
button.on { background: var(--accent); color: #fff; border-color: var(--accent); }
aside { border-right: 1px solid var(--border); background: var(--panel); overflow: auto; padding: 12px 14px; }
aside h2 { font-size: 11px; text-transform: uppercase; letter-spacing: .06em; color: var(--muted); margin: 14px 0 6px; }
aside h2:first-child { margin-top: 0; }
#tree ul { list-style: none; margin: 0; padding-left: 14px; }
#tree > ul { padding-left: 0; }
#tree li > a { display: block; padding: 1px 6px; border-radius: 4px; cursor: pointer; white-space: nowrap; }
#tree li > a:hover { background: var(--bg); }
#tree li > a.cur { background: var(--accent); color: #fff; }
#tree .mod { color: var(--muted); font-size: 12px; }
#tree li > a.cur .mod { color: #fff; opacity: .85; }
#info { font-size: 13px; }
#info .kind { display: inline-block; font-size: 11px; padding: 0 6px; border-radius: 10px; border: 1px solid var(--border); color: var(--muted); }
#info h3 { margin: 4px 0; font-size: 14px; font-family: ui-monospace, Menlo, Consolas, monospace; word-break: break-all; }
#info table { border-collapse: collapse; width: 100%; font-size: 12px; margin: 4px 0; }
#info td { padding: 1px 4px; border-top: 1px solid var(--border); vertical-align: top; font-family: ui-monospace, Menlo, Consolas, monospace; }
#info td.w { color: var(--muted); text-align: right; }
#info a { color: var(--accent); cursor: pointer; }
pre { background: var(--code); border: 1px solid var(--border); border-radius: 6px; padding: 8px; overflow: auto;
  font: 12px/1.45 ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; margin: 6px 0; }
.legend { display: grid; grid-template-columns: 14px 1fr; gap: 3px 8px; font-size: 12px; align-items: center; }
.legend i { width: 14px; height: 10px; border-radius: 3px; border: 1.5px solid; }
.muted { color: var(--muted); }
main { position: relative; overflow: hidden; }
#stage { position: absolute; inset: 0; cursor: grab; touch-action: none; }
#stage.drag { cursor: grabbing; }
#stage > svg { width: 100%; height: 100%; display: block; user-select: none; }
#code { position: absolute; inset: 0; overflow: auto; padding: 16px; display: none; }
#code pre { margin: 0; min-height: 100%; }
#code .kw { color: #cf222e; } #code .cm { color: var(--muted); font-style: italic; } #code .num { color: #0550ae; }
:root[data-theme="dark"] #code .kw { color: #ff7b72; } :root[data-theme="dark"] #code .num { color: #79c0ff; }
#stats { position: absolute; left: 12px; bottom: 10px; font-size: 12px; color: var(--muted); background: var(--panel);
  border: 1px solid var(--border); border-radius: 6px; padding: 2px 8px; pointer-events: none; }
.hint { position: absolute; right: 12px; bottom: 10px; font-size: 12px; color: var(--muted); pointer-events: none; }
__SVGSTYLE__
.schematic .cell, .schematic .wire { cursor: pointer; }
.schematic.dim .cell, .schematic.dim .wire, .schematic.dim .labels { opacity: .2; transition: opacity .12s; }
.schematic.dim .cell.hl, .schematic.dim .wire.hl { opacity: 1; }
.schematic .wire.hl .edge { stroke: var(--hl); }
.schematic .cell.hl > .shape { stroke: var(--hl); stroke-width: 2.4; }
.schematic .cell.sel > .shape { stroke: var(--accent); stroke-width: 3; }
@media (max-width: 720px) {
  body { grid-template-columns: 1fr; grid-template-rows: auto 1fr 40vh; }
  aside { grid-row: 3; border-right: 0; border-top: 1px solid var(--border); }
  header { padding: 8px 16px; }
}
</style>
</head>
<body>
<header>
  <h1 id="title"></h1><span class="src" id="src"></span>
  <nav id="crumbs" aria-label="Hierarchy"></nav>
  <span class="spacer"></span>
  <input id="search" type="search" placeholder="Find cell or net" size="16" aria-label="Find cell or net">
  <button id="view-sch" class="on" title="Schematic (s)">Schematic</button>
  <button id="view-code" title="Generated Verilog (v)">Verilog</button>
  <button id="fit" title="Fit to window (f)">Fit</button>
  <button id="theme" title="Toggle light/dark">◐</button>
</header>
<aside>
  <h2>Hierarchy</h2><div id="tree"></div>
  <h2>Selection</h2><div id="info"><span class="muted">Click a cell or wire. Double-click an instance to open it.</span></div>
  <h2>Legend</h2>
  <div class="legend">
    <i style="background:var(--sx-in,#ddf4ff);border-color:var(--sx-in-s,#0969da)"></i><span>input / <b style="font-weight:500">output</b> port</span>
    <i style="background:var(--sx-op,#fff8c5);border-color:var(--sx-op-s,#9a6700)"></i><span>operator, mux, concat</span>
    <i style="background:var(--sx-comb,#fbefff);border-color:var(--sx-comb-s,#8250df)"></i><span>always @(*), function, memory read</span>
    <i style="background:var(--sx-seq,#fff1e5);border-color:var(--sx-seq-s,#bc4c00)"></i><span>next-state logic (@seq)</span>
    <i style="background:var(--sx-reg,#ffebe9);border-color:var(--sx-reg-s,#cf222e)"></i><span>register / memory</span>
    <i style="background:var(--sx-inst,#f6f8fa);border-color:var(--sx-inst-s,#24292f)"></i><span>submodule instance</span>
  </div>
  <p class="muted" style="font-size:12px">Thick wires are buses (<code>/8</code> = 8 bits); dashed red is a clock, dotted orange a reset. Labels like <code>[3:0]</code> are bit selects.</p>
</aside>
<main>
  <div id="stage"></div>
  <div id="code"><pre></pre></div>
  <div id="stats"></div>
  <div class="hint">drag to pan · wheel to zoom · Esc: up a level</div>
</main>
<script id="data" type="application/json">__DATA__</script>
<script>
(() => {
  const D = JSON.parse(document.getElementById("data").textContent);
  const $ = (id) => document.getElementById(id);
  const stage = $("stage"), info = $("info");
  const esc = (s) => String(s).replace(/[&<>"]/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;"}[c]));
  let path = [{module: D.top, inst: null}];
  let svg = null, vb0 = null, vb = null, mode = "sch", selected = null, needsFit = false;

  $("title").textContent = D.top;
  $("src").textContent = (D.source ? D.source + " · " : "") + "py2verilog " + D.version;

  try { const t = localStorage.getItem("p2v-theme"); if (t) document.documentElement.dataset.theme = t; } catch (e) {}
  $("theme").onclick = () => {
    const dark = document.documentElement.dataset.theme
      ? document.documentElement.dataset.theme === "dark"
      : matchMedia("(prefers-color-scheme: dark)").matches;
    const next = dark ? "light" : "dark";
    document.documentElement.dataset.theme = next;
    try { localStorage.setItem("p2v-theme", next); } catch (e) {}
  };

  const cur = () => path[path.length - 1].module;
  const mod = () => D.modules[cur()];

  function tree() {
    const seen = new Set();
    function node(name, inst, trail) {
      const m = D.modules[name];
      const key = trail.map((p) => p.inst || p.module).join("/");
      const isCur = key === path.map((p) => p.inst || p.module).join("/");
      let h = `<li><a data-trail="${esc(JSON.stringify(trail))}" class="${isCur ? "cur" : ""}">${esc(inst || name)}` +
        (inst ? ` <span class="mod">${esc(name)}</span>` : "") + "</a>";
      const kids = Object.values(m.cells).filter((c) => c.kind === "instance");
      if (kids.length && trail.length < 32) {
        h += "<ul>" + kids.map((c) => node(c.target, c.label, trail.concat([{module: c.target, inst: c.label}]))).join("") + "</ul>";
      }
      seen.add(name);
      return h + "</li>";
    }
    let h = "<ul>" + node(D.top, null, [{module: D.top, inst: null}]) + "</ul>";
    const rest = Object.keys(D.modules).filter((n) => !seen.has(n));
    if (rest.length) h += '<h2>Other modules</h2><ul>' + rest.map((n) =>
      `<li><a data-trail="${esc(JSON.stringify([{module: n, inst: null}]))}">${esc(n)}</a></li>`).join("") + "</ul>";
    $("tree").innerHTML = h;
    $("tree").querySelectorAll("a[data-trail]").forEach((a) => a.onclick = () => { path = JSON.parse(a.dataset.trail); render(); });
  }

  function crumbs() {
    $("crumbs").innerHTML = path.map((p, i) =>
      (i ? '<span class="sep">&rsaquo;</span>' : "") +
      `<a data-i="${i}">${esc(p.inst ? p.inst + " (" + p.module + ")" : p.module)}</a>`).join("");
    $("crumbs").querySelectorAll("a").forEach((a) => a.onclick = () => { path = path.slice(0, +a.dataset.i + 1); render(); });
  }

  function highlightCode(text) {
    return esc(text)
      .replace(/(\/\/[^\n]*)/g, '<span class="cm">$1</span>')
      .replace(/\b(module|endmodule|input|output|wire|reg|assign|always|posedge|negedge|or|begin|end|if|else|case|endcase|default|localparam|function|endfunction|signed|integer)\b(?![^<]*<\/span>)/g, '<span class="kw">$1</span>')
      .replace(/\b(\d+'s?[bdh][0-9a-fA-F_]+)\b/g, '<span class="num">$1</span>');
  }

  function render() {
    const m = mod();
    stage.innerHTML = m.svg;
    svg = stage.querySelector("svg");
    svg.removeAttribute("width"); svg.removeAttribute("height");
    svg.setAttribute("preserveAspectRatio", "xMidYMid meet");
    vb0 = svg.getAttribute("viewBox").split(" ").map(Number);
    selected = null;
    const s = m.stats;
    $("stats").textContent = `${cur()} · ${s.cells} cells · ${s.nets} nets · ${s.registers} registers · ${s.instances} instances`;
    $("code").querySelector("pre").innerHTML = m.verilog ? highlightCode(m.verilog) : "(Verilog not available)";
    info.innerHTML = '<span class="muted">Click a cell or wire. Double-click an instance to open it.</span>' +
      (m.doc ? `<p>${esc(m.doc)}</p>` : "");
    wire();
    tree(); crumbs(); setMode(mode);
    fit();
    applySearch();
  }

  function setVB() { svg.setAttribute("viewBox", vb.map((v) => v.toFixed(1)).join(" ")); }
  function fit() {
    // Fill the stage, but never magnify a small module by more than 1.4x.
    const r = stage.getBoundingClientRect();
    needsFit = !r.width || !r.height;  // stage hidden (Verilog view): fit when shown
    if (needsFit) { vb = vb0.slice(); return setVB(); }
    const k = Math.max(vb0[2] / r.width, vb0[3] / r.height, 1 / 1.4);
    const w = r.width * k, h = r.height * k;
    vb = [vb0[0] - (w - vb0[2]) / 2, vb0[1] - (h - vb0[3]) / 2, w, h];
    setVB();
  }

  function clientToSvg(x, y) {
    const r = svg.getBoundingClientRect();
    const s = Math.max(vb[2] / r.width, vb[3] / r.height);
    const ox = vb[0] - (r.width * s - vb[2]) / 2, oy = vb[1] - (r.height * s - vb[3]) / 2;
    return [ox + (x - r.left) * s, oy + (y - r.top) * s, s];
  }

  stage.addEventListener("wheel", (ev) => {
    if (!svg) return;
    ev.preventDefault();
    const [px, py] = clientToSvg(ev.clientX, ev.clientY);
    const k = Math.exp(ev.deltaY * 0.0015);
    const w = Math.min(Math.max(vb[2] * k, 40), vb0[2] * 20);
    const f = w / vb[2];
    vb = [px - (px - vb[0]) * f, py - (py - vb[1]) * f, vb[2] * f, vb[3] * f];
    setVB();
  }, {passive: false});

  let drag = null;
  stage.addEventListener("pointerdown", (ev) => {
    if (ev.button !== 0) return;
    drag = {x: ev.clientX, y: ev.clientY, vb: vb.slice(), moved: false};
    stage.setPointerCapture(ev.pointerId);
  });
  stage.addEventListener("pointermove", (ev) => {
    if (!drag) return;
    const dx = ev.clientX - drag.x, dy = ev.clientY - drag.y;
    if (Math.abs(dx) + Math.abs(dy) > 3) { drag.moved = true; stage.classList.add("drag"); }
    if (!drag.moved) return;
    const [, , s] = clientToSvg(0, 0);
    vb = [drag.vb[0] - dx * s, drag.vb[1] - dy * s, vb[2], vb[3]];
    setVB();
  });
  stage.addEventListener("pointerup", (ev) => {
    const d = drag; drag = null; stage.classList.remove("drag");
    if (d && !d.moved) {
      // pointer capture retargets events to the stage, so find what is under the pointer
      click(document.elementFromPoint(ev.clientX, ev.clientY));
    }
  });
  stage.addEventListener("dblclick", (ev) => {
    const el = document.elementFromPoint(ev.clientX, ev.clientY);
    const g = el && el.closest ? el.closest(".cell") : null;
    const c = g && mod().cells[g.dataset.id];
    if (c && c.kind === "instance") open(c);
  });

  function edgesOf(id) { return mod().edges.map((e, i) => [e, i]).filter(([e]) => e.src === id || e.dst === id); }

  function highlight(edgeIdx, cellIds) {
    svg.querySelectorAll(".hl").forEach((n) => n.classList.remove("hl"));
    if (!edgeIdx.length && !cellIds.length) { svg.classList.remove("dim"); return; }
    svg.classList.add("dim");
    edgeIdx.forEach((i) => svg.querySelector(`.wire[data-edge="${i}"]`)?.classList.add("hl"));
    cellIds.forEach((id) => svg.querySelector(`.cell[data-id="${id}"]`)?.classList.add("hl"));
  }

  function focusCell(id) {
    const es = edgesOf(id);
    highlight(es.map(([, i]) => i), [id].concat(es.map(([e]) => (e.src === id ? e.dst : e.src))));
  }

  function focusNet(key) {
    const es = mod().edges.map((e, i) => [e, i]).filter(([e]) => e.key === key);
    const ids = new Set();
    es.forEach(([e]) => { ids.add(e.src); ids.add(e.dst); });
    highlight(es.map(([, i]) => i), [...ids]);
  }

  function wire() {
    svg.querySelectorAll(".cell").forEach((g) => {
      g.addEventListener("mouseenter", () => { if (!selected) focusCell(g.dataset.id); });
      g.addEventListener("mouseleave", () => { if (!selected) highlight([], []); });
    });
    svg.querySelectorAll(".wire").forEach((g) => {
      g.addEventListener("mouseenter", () => { if (!selected) focusNet(g.dataset.net); });
      g.addEventListener("mouseleave", () => { if (!selected) highlight([], []); });
    });
  }

  function click(el) {
    const cellEl = el && el.closest ? el.closest(".cell") : null;
    const wireEl = el && el.closest ? el.closest(".wire") : null;
    svg.querySelectorAll(".sel").forEach((n) => n.classList.remove("sel"));
    if (cellEl) {
      const c = mod().cells[cellEl.dataset.id];
      selected = {cell: c.id};
      cellEl.classList.add("sel");
      focusCell(c.id); showCell(c);
    } else if (wireEl) {
      selected = {net: wireEl.dataset.net};
      focusNet(wireEl.dataset.net); showNet(wireEl.dataset.net);
    } else {
      selected = null; highlight([], []);
    }
  }

  function open(c) { path.push({module: c.target, inst: c.label}); render(); }

  function cellName(id) { const c = mod().cells[id]; return c.kind === "instance" ? c.label : c.label + (["input", "output"].includes(c.kind) ? "" : ` (${c.kind})`); }
  function link(id) { return `<a data-cell="${esc(id)}">${esc(cellName(id))}</a>`; }
  function netLabel(e) { return (e.net || "·") + e.select; }

  function showCell(c) {
    const m = mod();
    const incoming = {}, outgoing = {};
    m.edges.forEach((e) => {
      if (e.dst === c.id) incoming[e.dst_pin] = e;
      if (e.src === c.id) (outgoing[e.src_pin] = outgoing[e.src_pin] || []).push(e);
    });
    let h = `<span class="kind">${esc(c.kind)}</span><h3>${esc(c.target ? c.label + " : " + c.target : c.label)}</h3>`;
    if (c.title) h += `<div>${esc(c.title)}</div>`;
    if (c.line) h += `<div class="muted">Python line ${c.line}</div>`;
    if (c.inputs.length) {
      h += "<table>" + c.inputs.map((p, i) => {
        const e = incoming[i];
        const from = p.const !== null ? `<span class="muted">const</span> ${esc(p.const)}` : e ? `${esc(netLabel(e))} ← ${link(e.src)}` : '<span class="muted">open</span>';
        return `<tr><td>${esc(p.name || "in" + i)}</td><td class="w">${p.width}b</td><td>${from}</td></tr>`;
      }).join("") + "</table>";
    }
    if (c.outputs.length) {
      h += "<table>" + c.outputs.map((p, i) => {
        const es = outgoing[i] || [];
        const to = es.length ? es.map((e) => link(e.dst)).join(", ") : '<span class="muted">unused</span>';
        return `<tr><td>${esc(p.name || "out")}</td><td class="w">${p.width}b</td><td>→ ${to}</td></tr>`;
      }).join("") + "</table>";
    }
    if (c.target) h += `<p><button id="open-inst">Open ${esc(c.target)} ▸</button></p>`;
    if (c.detail) h += `<pre>${esc(c.detail)}</pre>`;
    info.innerHTML = h;
    if (c.target) $("open-inst").onclick = () => open(c);
    bindLinks();
  }

  function showNet(key) {
    const es = mod().edges.filter((e) => e.key === key);
    const e0 = es[0];
    const names = [...new Set(es.map((e) => e.net).filter(Boolean))];
    let h = `<span class="kind">net</span><h3>${esc(names.join(", ") || "(anonymous)")}</h3>`;
    h += `<div>${e0.width} bit${e0.width === 1 ? "" : "s"}${e0.kind !== "data" ? " · " + e0.kind : ""}</div>`;
    h += `<table><tr><td>driver</td><td>${link(e0.src)}</td></tr>` +
      es.map((e) => `<tr><td>sink</td><td>${link(e.dst)}${e.select ? " " + esc(e.select) : ""}</td></tr>`).join("") + "</table>";
    info.innerHTML = h;
    bindLinks();
  }

  function bindLinks() {
    info.querySelectorAll("a[data-cell]").forEach((a) => a.onclick = () => {
      const g = svg.querySelector(`.cell[data-id="${a.dataset.cell}"]`);
      click(g);
    });
  }

  function setMode(m) {
    mode = m;
    $("view-sch").classList.toggle("on", m === "sch");
    $("view-code").classList.toggle("on", m === "code");
    $("code").style.display = m === "code" ? "block" : "none";
    stage.style.display = m === "code" ? "none" : "block";
    if (m === "sch" && svg && needsFit) fit();
  }

  function applySearch() {
    const q = $("search").value.trim().toLowerCase();
    if (!svg) return;
    if (!q) { if (!selected) highlight([], []); return; }
    const m = mod();
    const cells = Object.values(m.cells).filter((c) => (c.label + " " + (c.target || "") + " " + c.title).toLowerCase().includes(q)).map((c) => c.id);
    const edges = m.edges.map((e, i) => [e, i]).filter(([e]) => (e.net || "").toLowerCase().includes(q)).map(([, i]) => i);
    selected = null;
    highlight(edges, cells);
  }

  $("search").addEventListener("input", applySearch);
  $("view-sch").onclick = () => setMode("sch");
  $("view-code").onclick = () => setMode("code");
  $("fit").onclick = fit;
  document.addEventListener("keydown", (ev) => {
    if (ev.target.tagName === "INPUT") { if (ev.key === "Escape") { ev.target.value = ""; applySearch(); ev.target.blur(); } return; }
    if (ev.key === "f") fit();
    else if (ev.key === "s") setMode("sch");
    else if (ev.key === "v") setMode("code");
    else if (ev.key === "/") { ev.preventDefault(); $("search").focus(); }
    else if (ev.key === "Escape" || ev.key === "Backspace") {
      if (selected) { selected = null; highlight([], []); svg.querySelectorAll(".sel").forEach((n) => n.classList.remove("sel")); }
      else if (path.length > 1) { path.pop(); render(); }
    }
  });
  render();
})();
</script>
</body>
</html>
"""
