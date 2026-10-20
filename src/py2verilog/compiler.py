"""The compilation pipeline: Python source -> IR -> checks -> legalisation -> Verilog."""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path

from . import ir
from .backend.verilog import emit_verilog, used_functions
from .errors import CompileError, Warning_
from .frontend.modules import Compiler
from .frontend.program import Program
from .passes.check import check
from .passes.legalize import legalize


@dataclass
class CompileResult:
    design: ir.Design
    verilog: str
    warnings: list[Warning_] = field(default_factory=list)
    program: Program | None = None

    @property
    def top(self) -> ir.Module:
        return self.design.top


def build_design(
    source: str,
    filename: str = "<input>",
    top: str | None = None,
    params: dict[str, ir.ParamValue] | None = None,
) -> tuple[ir.Design, Program]:
    """Run the frontend and checks; returns the (legalised) design.

    ``params`` overrides parameters of the ``top`` module (which is then specialised).
    """
    program = Program(filename, source)
    if not program.module_defs:
        raise CompileError(
            "no hardware modules found",
            hint="decorate a function with @module or subclass Module",
        )
    compiler = Compiler(program)
    if top is not None:
        if top in program.module_defs and program.module_defs[top].extern:
            raise CompileError(f"'{top}' is an Extern module and cannot be the top module")
        if top not in program.module_defs:
            raise CompileError(
                f"top module '{top}' not found (available: {', '.join(program.module_defs)})"
            )
        root = compiler.module(top, overrides=params)
        reachable = _reachable(root)
        modules = [m for m in compiler.order if m in reachable]
        modules.remove(root)
        modules.append(root)
    else:
        if params:
            raise CompileError("parameters can only be given together with a top module")
        for name in program.module_defs:
            compiler.module(name)
        modules = list(compiler.order)
        # Prefer the last-defined module that nothing instantiates as the top.
        instantiated = {
            i.module.name for m in modules for i in m.items if isinstance(i, ir.Instance)
        }
        roots = [m for m in modules if m.name not in instantiated and not m.extern]
        if roots and modules[-1] is not roots[-1]:
            modules.remove(roots[-1])
            modules.append(roots[-1])
    design = ir.Design(modules, source=filename)
    check(design, program.diag)
    legalize(design, list(compiler.functions.values()))
    for m in design.modules:
        m.functions = used_functions(m)
    return design, program


def _reachable(m: ir.Module) -> set[ir.Module]:
    seen = {m}
    for item in m.items:
        if isinstance(item, ir.Instance):
            seen |= _reachable(item.module)
    return seen


def compile_source(source: str, filename: str = "<input>", top: str | None = None,
                   line_comments: bool = False, externs: str = "omit",
                   params: dict[str, ir.ParamValue] | None = None) -> CompileResult:  # fmt: skip
    """Compile a script.

    ``externs`` is how Extern modules are emitted (see ``emit_verilog``); ``params``
    specialises the ``top`` module, e.g. ``top="UartTx", params={"CLKS_PER_BIT": 4}``.
    """
    design, program = build_design(source, filename, top, params)
    text = emit_verilog(design, line_comments=line_comments, source_name=Path(filename).name,
                        externs=externs)  # fmt: skip
    return CompileResult(design, text, list(program.diag.warnings), program)


def compile_file(path: str | Path, top: str | None = None, line_comments: bool = False,
                 externs: str = "omit",
                 params: dict[str, ir.ParamValue] | None = None) -> CompileResult:  # fmt: skip
    path = Path(path)
    # utf-8-sig tolerates the byte-order mark many Windows editors write.
    return compile_source(path.read_text(encoding="utf-8-sig"), str(path), top, line_comments,
                          externs, params)  # fmt: skip
