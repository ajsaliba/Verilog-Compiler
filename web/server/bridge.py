"""JSON bridge between the Node.js server and the py2verilog compiler.

Reads one request object from stdin and writes one JSON response to stdout::

    {"action": "compile" | "schematic" | "verify" | "pins" | "info", "source": "...", ...}

User errors (a ``CompileError`` in the script) are part of the response
(``{"ok": false, "error": {...}}``). A malformed request exits with status 2 and
``{"error": ...}``; the server turns that into HTTP 400.
"""

from __future__ import annotations

import json
import sys
import time
from typing import Any

from py2verilog import __version__, ir
from py2verilog.compiler import CompileResult, compile_source
from py2verilog.errors import CompileError, Warning_
from py2verilog.hwtypes import HWType

FILENAME = "playground.py"
MAX_CYCLES = 5000
EXTERN_MODES = ("omit", "stub", "model")


class BadRequest(ValueError):
    """The request is not what the action expects."""


def _str(body: dict[str, Any], key: str) -> str | None:
    value = body.get(key)
    if value is not None and not isinstance(value, str):
        raise BadRequest(f"'{key}' must be a string")
    return value or None


def _compile(body: dict[str, Any]) -> CompileResult:
    source = body.get("source")
    if not isinstance(source, str):
        raise BadRequest("'source' must be a string")
    externs = body.get("externs", "omit")
    if externs not in EXTERN_MODES:
        raise BadRequest(f"'externs' must be one of {', '.join(EXTERN_MODES)}")
    return compile_source(
        source, FILENAME, _str(body, "top"), bool(body.get("lineComments")), externs=externs
    )


def _error(exc: CompileError) -> dict[str, Any]:
    return {
        "ok": False,
        "error": {
            "message": exc.message,
            "line": exc.loc.line if exc.loc else None,
            "col": exc.loc.col + 1 if exc.loc else None,
            "hint": exc.hint,
            "formatted": exc.format(),
        },
    }


def _warning(w: Warning_) -> dict[str, Any]:
    return {"message": w.message, "line": w.loc.line if w.loc else None, "text": w.format()}


def _port(p: ir.Signal) -> dict[str, Any]:
    width = p.type.width if isinstance(p.type, HWType) else None
    return {"name": p.name, "type": str(p.type), "width": width, "role": p.role.value}


def _registers(m: ir.Module) -> list[str]:
    """Names of the flip-flops (signals assigned non-blocking in a clocked block).

    Local variables of ``@seq`` methods are blocking temporaries, not registers.
    """
    names: list[str] = []
    for item in m.items:
        if isinstance(item, ir.AlwaysFF):
            for s in ir.walk_stmts(item.body + item.reset_body):
                if (
                    isinstance(s, ir.Assign)
                    and not s.blocking
                    and ir.target_signal(s.target).name not in names
                ):
                    names.append(ir.target_signal(s.target).name)
    return names


def _param(v: ir.ParamValue) -> str | int | float:
    if isinstance(v, ir.SizedParam):
        return f"{v.width}'h{v.value:x}"
    return v


def _module(m: ir.Module, top: ir.Module) -> dict[str, Any]:
    return {
        "name": m.name,
        "top": m is top,
        "extern": m.extern,
        "model": m.has_model,
        "params": {k: _param(v) for k, v in m.params.items()},
        "inputs": [_port(p) for p in m.inputs],
        "outputs": [_port(p) for p in m.outputs],
        "inouts": [_port(p) for p in m.inouts],
        "registers": _registers(m),
        "memories": [s.name for s in m.signals if s.kind is ir.SigKind.MEM],
        "instances": [i.module.name for i in m.items if isinstance(i, ir.Instance)],
        "doc": m.doc,
        "line": m.loc.line if m.loc else None,
    }


def info(body: dict[str, Any]) -> dict[str, Any]:
    from py2verilog.verify import iverilog_available

    return {"version": __version__, "iverilog": iverilog_available()}


def compile_(body: dict[str, Any]) -> dict[str, Any]:
    """The Verilog, the IR dump and a summary of each module (top first)."""
    from py2verilog.irdump import dump_design

    start = time.perf_counter()
    try:
        result = _compile(body)
    except CompileError as exc:
        return _error(exc)
    elapsed = (time.perf_counter() - start) * 1000
    design = result.design
    return {
        "ok": True,
        "verilog": result.verilog,
        "ir": dump_design(design),
        "top": design.top.name,
        "modules": [_module(m, design.top) for m in reversed(design.modules)],
        "warnings": [_warning(w) for w in result.warnings],
        "elapsedMs": round(elapsed, 2),
    }


def schematic(body: dict[str, Any]) -> dict[str, Any]:
    """The interactive schematic page (``py2verilog viz`` HTML) of the design."""
    from py2verilog.viz import render

    try:
        html = render(_compile(body), "html", module=_str(body, "module"))
    except CompileError as exc:
        return _error(exc)
    return {"ok": True, "html": html}


def verify(body: dict[str, Any]) -> dict[str, Any]:
    """Differential simulation of every module (or ``top``) in Icarus Verilog."""
    from py2verilog.verify import iverilog_available
    from py2verilog.verify import verify as run

    cycles = body.get("cycles", 200)
    seed = body.get("seed", 0)
    if not isinstance(cycles, int) or not isinstance(seed, int) or not 1 <= cycles <= MAX_CYCLES:
        raise BadRequest(f"'cycles' must be an integer in 1..{MAX_CYCLES} and 'seed' an integer")
    if not iverilog_available():
        return {"ok": False, "available": False, "results": []}
    try:
        result = _compile(body)
    except CompileError as exc:
        return {**_error(exc), "available": True, "results": []}
    design = result.design
    names = (
        [design.top.name]
        if _str(body, "top")
        else [m.name for m in reversed(design.modules) if not m.extern]
    )
    results = []
    for name in names:
        r = run(design, result.verilog, name, cycles=cycles, seed=seed)
        results.append(
            {
                "module": name,
                "ok": r.ok,
                "cycles": r.cycles,
                "mismatches": r.mismatches[:20],
                "log": "" if r.ok else "\n".join(r.log.strip().splitlines()[-40:]),
                "skipped": r.skipped,
            }
        )
    return {"ok": all(r["ok"] for r in results), "available": True, "results": results}


def pins(body: dict[str, Any]) -> dict[str, Any]:
    """Board constraints (``py2verilog pins``) for the top module, in one vendor format."""
    from py2verilog.pins import FORMATS, board_pins, render_pins, unassigned

    fmt = body.get("format")
    if fmt not in FORMATS:
        raise BadRequest(f"'format' must be one of {', '.join(FORMATS)}")
    try:
        result = _compile(body)
        assert result.program is not None
        top = result.design.top
        assigned = board_pins(result.program, top)
    except CompileError as exc:
        return _error(exc)
    return {
        "ok": True,
        "format": fmt,
        "text": render_pins(assigned, fmt, top, FILENAME),
        "pins": len(assigned),
        "unassigned": unassigned(top, assigned),
    }


ACTIONS = {
    "info": info,
    "compile": compile_,
    "schematic": schematic,
    "verify": verify,
    "pins": pins,
}


def handle(body: object) -> tuple[int, dict[str, Any]]:
    """Answer one request: ``(0, response)``, or ``(2, {"error": ...})`` if it is malformed.

    The static site calls this directly in the browser (Pyodide); ``main`` wraps it
    in stdin/stdout for the Node.js server.
    """
    try:
        if not isinstance(body, dict):
            raise BadRequest("the request must be a JSON object")
        action = ACTIONS.get(body.get("action", ""))
        if action is None:
            raise BadRequest(f"unknown action {body.get('action')!r}")
        return 0, action(body)
    except BadRequest as exc:
        return 2, {"error": str(exc)}


def main() -> int:
    try:
        body = json.loads(sys.stdin.buffer.read() or b"{}")
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        sys.stdout.write(json.dumps({"error": str(exc)}))
        return 2
    status, response = handle(body)
    sys.stdout.write(json.dumps(response))
    return status


if __name__ == "__main__":
    sys.exit(main())
