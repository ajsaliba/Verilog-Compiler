"""Schematic visualisation of compiled designs (``py2verilog viz``).

The schematic is drawn from the same legalised IR the Verilog backend prints, so
cells and named nets correspond one-to-one with the generated Verilog::

    from py2verilog.compiler import compile_file
    from py2verilog.viz import render

    result = compile_file("examples/counter.py")
    html = render(result, "html")      # interactive page with every module
    svg = render(result, "svg")        # static drawing of the top module
"""

from __future__ import annotations

from pathlib import Path

from ..compiler import CompileResult
from ..errors import CompileError
from .export import schematic_dot, schematics_json
from .html import schematics_html
from .layout import Layout, layout
from .netlist import Cell, Edge, Pin, Schematic, build_schematic, build_schematics
from .svg import DARK_STYLE, schematic_svg

FORMATS = ("html", "svg", "dot", "json")


def select(result: CompileResult, module: str | None = None) -> list[Schematic]:
    """Schematics of every module (top first), or only of ``module``."""
    schematics = build_schematics(result.design)
    if module is None:
        return schematics
    for s in schematics:
        if s.module == module:
            return [s]
    names = ", ".join(s.module for s in schematics)
    raise CompileError(f"module '{module}' not found (available: {names})")


def render(result: CompileResult, fmt: str = "html", module: str | None = None) -> str:
    """Render the schematic of a compiled design.

    ``html`` and ``json`` include every module unless ``module`` is given; ``svg``
    draws one module (default: the top) and ``dot`` emits one ``digraph`` per module.
    """
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt!r} (expected one of {', '.join(FORMATS)})")
    schematics = select(result, module)
    top = schematics[0].module
    if fmt == "html":
        source = Path(result.design.source).name
        return schematics_html(schematics, top, source, result.verilog)
    if fmt == "svg":
        s = schematics[0]
        return schematic_svg(s, layout(s)) + "\n"
    if fmt == "dot":
        return "\n".join(schematic_dot(s) for s in schematics)
    return schematics_json(schematics, top)


__all__ = [
    "DARK_STYLE",
    "FORMATS",
    "Cell",
    "Edge",
    "Layout",
    "Pin",
    "Schematic",
    "build_schematic",
    "build_schematics",
    "layout",
    "render",
    "schematic_dot",
    "schematic_svg",
    "schematics_html",
    "schematics_json",
    "select",
]
