"""Board pin constraints from the ``PINS`` table of a script (``py2verilog pins``).

A script maps the top module's ports to package pins::

    PINS = {
        "clk": pin("E3", io="LVCMOS33", clock_mhz=100),
        "led": pin(["H17", "K15", "J13", "N14"], io="LVCMOS33"),  # bit 0 first
        "btn": "N17",                                               # a plain location
        "sda": pin("C14", pull="up"),
    }
    PINS_IO = "LVCMOS33"   # optional default I/O standard

and the constraints file of each vendor toolchain is generated from it:

========  ===================================  ==============================
format    tools                                 example boards
========  ===================================  ==============================
``xdc``   AMD/Xilinx Vivado                     Basys 3, Arty, Nexys, Zybo
``pcf``   nextpnr-ice40 / icestorm              iCEBreaker, iCEstick, UPduino
``lpf``   nextpnr-ecp5 / Lattice Diamond        ULX3S, OrangeCrab, Colorlight
``cst``   Gowin EDA / nextpnr-himbaechel        Tang Nano 9K / 20K, Tang Primer
``qsf``   Intel/Altera Quartus                  DE10-Lite, DE0-Nano, DE1-SoC
``sdc``   clock constraints (Quartus, Gowin)    any
========  ===================================  ==============================
"""

from __future__ import annotations

import ast
from collections.abc import Callable
from dataclasses import dataclass

from . import ir
from .errors import CompileError
from .frontend.program import Program

FORMATS = ("xdc", "pcf", "lpf", "cst", "qsf", "sdc")
PULLS = ("up", "down", "none", "keeper")


@dataclass
class PinAssign:
    """One package pin: a whole 1-bit port or one bit of a bus."""

    port: str  # the Verilog port name
    bit: int | None  # bus bit, or None for a 1-bit port
    loc: str
    io: str | None = None
    clock_mhz: float | None = None
    pull: str | None = None
    drive: int | None = None

    @property
    def name(self) -> str:
        return self.port if self.bit is None else f"{self.port}[{self.bit}]"


def _number(p: Program, node: ast.expr, what: str) -> float:
    if isinstance(node, ast.Constant) and isinstance(node.value, int | float):
        if isinstance(node.value, bool):
            raise p.error(f"{what} must be a number", node)
        return float(node.value)
    return float(p.const_eval(node))


def _string(p: Program, node: ast.expr, what: str) -> str:
    value = p.param_value(node)
    if not isinstance(value, str):
        raise p.error(f"{what} must be a string", node)
    return value


def board_pins(program: Program, top: ir.Module) -> list[PinAssign]:
    """The pin assignments of ``top``, checked against its ports."""
    node = program.pins_node
    if node is None:
        raise CompileError(
            "the script has no PINS table",
            hint='add e.g. PINS = {"clk": pin("E3", clock_mhz=100), "led": pin(["H17", "K15"])}',
        )
    p = program
    default_io: str | None = None
    if "PINS_IO" in p.tables and p.tables["PINS_IO"].text is not None:
        default_io = p.tables["PINS_IO"].text
    ports = {s.name: s for s in top.ports}
    out: list[PinAssign] = []
    seen: dict[str, str] = {}
    for key, value in zip(node.keys, node.values, strict=True):
        if not (isinstance(key, ast.Constant) and isinstance(key.value, str)):
            raise p.error("PINS keys are port names (strings)", key or node)
        name = key.value
        port = ports.get(name)
        if port is None:
            raise p.error(f"module '{top.name}' has no port '{name}'", key,
                          hint=f"ports: {', '.join(ports)}")  # fmt: skip
        opts: dict[str, object] = {"io": default_io}
        loc_node = value
        if isinstance(value, ast.Call) and p.dsl_name(value.func) == "pin":
            if len(value.args) != 1:
                raise p.error("pin() takes the location(s) as its only positional argument", value)
            loc_node = value.args[0]
            for kw in value.keywords:
                if kw.arg == "io":
                    opts["io"] = _string(p, kw.value, "io=")
                elif kw.arg == "clock_mhz":
                    mhz = _number(p, kw.value, "clock_mhz=")
                    if mhz <= 0:
                        raise p.error("clock_mhz= must be positive", kw.value)
                    opts["clock_mhz"] = mhz
                elif kw.arg == "pull":
                    pull = _string(p, kw.value, "pull=")
                    if pull not in PULLS:
                        raise p.error(f"pull= is one of {', '.join(PULLS)}", kw.value)
                    opts["pull"] = pull
                elif kw.arg == "drive":
                    opts["drive"] = p.const_eval(kw.value)
                else:
                    raise p.error(f"unknown pin() option '{kw.arg}'", kw.value,
                                  hint="pin() accepts io=, clock_mhz=, pull= and drive=")  # fmt: skip
        locs = p.const_value(loc_node)
        if isinstance(locs, str):
            locs = (locs,)
        if not (isinstance(locs, tuple) and locs and all(isinstance(x, str) for x in locs)):
            raise p.error("a pin location is a string, or a list of strings for a bus", loc_node)
        width = port.htype.width
        if len(locs) != width:
            raise p.error(f"port '{name}' is {width} bit(s) wide but {len(locs)} pin(s) are given",
                          loc_node)  # fmt: skip
        if opts.get("clock_mhz") is not None and width != 1:
            raise p.error("clock_mhz= applies to 1-bit clock ports", value)
        for i, loc in enumerate(locs):
            a = PinAssign(name, None if width == 1 else i, loc, **opts)  # type: ignore[arg-type]
            if loc in seen:
                raise p.error(f"pin {loc} is used by both {seen[loc]} and {a.name}", loc_node)
            seen[loc] = a.name
            out.append(a)
    return out


def unassigned(top: ir.Module, pins: list[PinAssign]) -> list[str]:
    done = {a.port for a in pins}
    return [s.name for s in top.ports if s.name not in done]


# --------------------------------------------------------------- formatters


def _period(mhz: float) -> str:
    return f"{1000.0 / mhz:.3f}"


def _xdc(pins: list[PinAssign]) -> list[str]:
    out: list[str] = []
    for a in pins:
        port = f"[get_ports {{{a.name}}}]"
        props = [f"PACKAGE_PIN {a.loc}"]
        if a.io:
            props.append(f"IOSTANDARD {a.io}")
        out.append(f"set_property -dict {{ {' '.join(props)} }} {port}")
        if a.pull in ("up", "down"):
            out.append(f"set_property PULLTYPE {'PULLUP' if a.pull == 'up' else 'PULLDOWN'} {port}")
        elif a.pull == "keeper":
            out.append(f"set_property PULLTYPE KEEPER {port}")
        if a.drive is not None:
            out.append(f"set_property DRIVE {a.drive} {port}")
        if a.clock_mhz:
            out.append(f"create_clock -period {_period(a.clock_mhz)} -name {a.port} {port}")
    return out


def _pcf(pins: list[PinAssign]) -> list[str]:
    out: list[str] = []
    for a in pins:
        flags = " -pullup yes" if a.pull == "up" else ""
        out.append(f"set_io{flags} {a.name} {a.loc}")
        if a.clock_mhz:
            out.append(f"set_frequency {a.port} {a.clock_mhz:g}")
    if any(a.io for a in pins):
        out.insert(0, "# iCE40 I/O standards are set per bank; io= is not used by this format")
    return out


def _lpf(pins: list[PinAssign]) -> list[str]:
    out: list[str] = []
    for a in pins:
        out.append(f'LOCATE COMP "{a.name}" SITE "{a.loc}";')
        attrs = []
        if a.io:
            attrs.append(f"IO_TYPE={a.io}")
        if a.pull:
            attrs.append(f"PULLMODE={a.pull.upper()}")
        if a.drive is not None:
            attrs.append(f"DRIVE={a.drive}")
        if attrs:
            out.append(f'IOBUF PORT "{a.name}" {" ".join(attrs)};')
        if a.clock_mhz:
            out.append(f'FREQUENCY PORT "{a.port}" {a.clock_mhz:g} MHZ;')
    return out


def _cst(pins: list[PinAssign]) -> list[str]:
    out: list[str] = []
    for a in pins:
        out.append(f'IO_LOC "{a.name}" {a.loc};')
        attrs = []
        if a.io:
            attrs.append(f"IO_TYPE={a.io}")
        if a.pull:
            attrs.append(f"PULL_MODE={a.pull.upper()}")
        if a.drive is not None:
            attrs.append(f"DRIVE={a.drive}")
        if attrs:
            out.append(f'IO_PORT "{a.name}" {" ".join(attrs)};')
    if any(a.clock_mhz for a in pins):
        out.append("// clock constraints go in an .sdc file: py2verilog pins <file> -f sdc")
    return out


def _qsf(pins: list[PinAssign]) -> list[str]:
    out: list[str] = []
    for a in pins:
        loc = a.loc if a.loc.upper().startswith("PIN_") else f"PIN_{a.loc}"
        out.append(f"set_location_assignment {loc} -to {a.name}")
        if a.io:
            out.append(f'set_instance_assignment -name IO_STANDARD "{a.io}" -to {a.name}')
        if a.pull == "up":
            out.append(f"set_instance_assignment -name WEAK_PULL_UP_RESISTOR ON -to {a.name}")
        if a.drive is not None:
            out.append(
                f"set_instance_assignment -name CURRENT_STRENGTH_NEW {a.drive}MA -to {a.name}"
            )
    if any(a.clock_mhz for a in pins):
        out.append("# clock constraints go in an .sdc file: py2verilog pins <file> -f sdc")
    return out


def _sdc(pins: list[PinAssign]) -> list[str]:
    clocks = [a for a in pins if a.clock_mhz]
    out = [f"create_clock -name {a.port} -period {_period(a.clock_mhz or 1)} [get_ports {{{a.name}}}]"
           for a in clocks]  # fmt: skip
    return out or ["# no clock_mhz= in PINS: nothing to constrain"]


_WRITERS: dict[str, tuple[Callable[[list[PinAssign]], list[str]], str]] = {
    "xdc": (_xdc, "#"),
    "pcf": (_pcf, "#"),
    "lpf": (_lpf, "#"),
    "cst": (_cst, "//"),
    "qsf": (_qsf, "#"),
    "sdc": (_sdc, "#"),
}


def render_pins(pins: list[PinAssign], fmt: str, top: ir.Module, source: str = "") -> str:
    """The constraints file text for one toolchain."""
    if fmt not in _WRITERS:
        raise ValueError(f"unknown constraints format '{fmt}' (use one of {', '.join(FORMATS)})")
    write, comment = _WRITERS[fmt]
    head = [f"{comment} Pin constraints for module {top.name}, generated by py2verilog"
            + (f" from {source}" if source else "") + "."]  # fmt: skip
    missing = unassigned(top, pins)
    if missing and fmt != "sdc":
        head.append(f"{comment} Ports without a pin: {', '.join(missing)}")
    return "\n".join([*head, *write(pins)]) + "\n"


__all__ = ["FORMATS", "PinAssign", "board_pins", "render_pins", "unassigned"]
