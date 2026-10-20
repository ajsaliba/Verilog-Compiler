"""Command-line interface: ``py2verilog compile|verify|ir|viz|pins``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__, ir
from .compiler import CompileResult, compile_file
from .errors import CompileError


def _params(items: list[str] | None) -> dict[str, ir.ParamValue] | None:
    if not items:
        return None
    out: dict[str, ir.ParamValue] = {}
    for item in items:
        name, sep, value = item.partition("=")
        if not sep or not name.isidentifier():
            raise CompileError(f"--param expects NAME=VALUE, got '{item}'")
        try:
            out[name] = int(value, 0)
        except ValueError:
            out[name] = value
    return out


def _compile(args: argparse.Namespace) -> CompileResult:
    params = _params(getattr(args, "param", None))
    if params and not args.top:
        raise CompileError("--param needs --top: the module whose parameters are set")
    result = compile_file(
        args.input,
        top=args.top,
        line_comments=getattr(args, "line_comments", False),
        externs=getattr(args, "externs", "omit"),
        params=params,
    )
    for w in result.warnings:
        print(w.format(), file=sys.stderr)
    return result


def cmd_compile(args: argparse.Namespace) -> int:
    result = _compile(args)
    if args.output:
        Path(args.output).write_text(result.verilog, encoding="utf-8")
        names = ", ".join(m.name for m in result.design.modules)
        print(f"wrote {args.output} ({names})", file=sys.stderr)
    else:
        sys.stdout.write(result.verilog)
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    from .verify import iverilog_available, verify

    if not iverilog_available():
        print("error: Icarus Verilog (iverilog/vvp) is required for `verify`", file=sys.stderr)
        return 2
    result = _compile(args)
    tops = (
        [result.design.top.name]
        if args.top
        else [m.name for m in result.design.modules if not m.extern]
    )
    failed = 0
    for top in tops:
        r = verify(result.design, result.verilog, top, cycles=args.cycles, seed=args.seed,
                   workdir=Path(args.keep) / top if args.keep else None)  # fmt: skip
        if r.skipped:
            print(f"skip {top}: {r.skipped}")
            continue
        status = "ok  " if r.ok else "FAIL"
        print(f"{status} {top}: {r.cycles} cycles")
        if not r.ok:
            failed += 1
            shown = r.mismatches[:10] or r.log.strip().splitlines()[-20:]
            for line in shown:
                print(f"     {line}")
    return 1 if failed else 0


def cmd_ir(args: argparse.Namespace) -> int:
    from .irdump import dump_design

    result = _compile(args)
    sys.stdout.write(dump_design(result.design))
    return 0


def cmd_viz(args: argparse.Namespace) -> int:
    from .viz import FORMATS, render

    fmt = args.format
    if fmt is None:
        suffix = Path(args.output).suffix.lstrip(".").lower() if args.output else ""
        suffix = {"htm": "html", "gv": "dot"}.get(suffix, suffix)
        fmt = suffix if suffix in FORMATS else "html"
    result = _compile(args)
    text = render(result, fmt, module=args.module)
    output = args.output
    if output is None and (fmt == "html" or args.open):
        # A page is useless on a terminal: write it to the current directory.
        output = f"{Path(args.input).stem}_schematic.{fmt}"
    if output is None:
        sys.stdout.write(text)
        return 0
    Path(output).write_text(text, encoding="utf-8", newline="\n")
    print(f"wrote {output}", file=sys.stderr)
    if args.open:
        import webbrowser

        webbrowser.open(Path(output).resolve().as_uri())
    return 0


def cmd_pins(args: argparse.Namespace) -> int:
    from .pins import FORMATS, board_pins, render_pins, unassigned

    fmt = args.format
    if fmt is None:
        suffix = Path(args.output).suffix.lstrip(".").lower() if args.output else ""
        if suffix not in FORMATS:
            print("error: choose a format with -f (" + ", ".join(FORMATS) + ")", file=sys.stderr)
            return 2
        fmt = suffix
    result = _compile(args)
    assert result.program is not None
    top = result.design.top
    pins = board_pins(result.program, top)
    text = render_pins(pins, fmt, top, Path(args.input).name)
    missing = unassigned(top, pins)
    if missing:
        print(f"warning: ports without a pin: {', '.join(missing)}", file=sys.stderr)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8", newline="\n")
        print(f"wrote {args.output} ({len(pins)} pins)", file=sys.stderr)
    else:
        sys.stdout.write(text)
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="py2verilog",
        description="Compile the logic of a Python script into synthesizable Verilog.",
    )
    parser.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    sub = parser.add_subparsers(dest="command")

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("input", help="Python source file")
        p.add_argument("--top", help="only this module (and the modules it instantiates)")
        p.add_argument(
            "-P",
            "--param",
            action="append",
            metavar="NAME=VALUE",
            help="set a Param of the --top module (repeatable), e.g. -P CLKS_PER_BIT=434",
        )

    p = sub.add_parser("compile", help="emit Verilog")
    common(p)
    p.add_argument("-o", "--output", help="output .v file (default: stdout)")
    p.add_argument(
        "--line-comments", action="store_true", help="annotate Verilog with Python source lines"
    )
    p.add_argument(
        "--externs",
        choices=["omit", "stub", "model"],
        default="omit",
        help="what Extern modules (vendor primitives) become: omit (default; your vendor "
        "library provides them), stub ((* blackbox *) declarations for lint/synthesis) or "
        "model (their Python simulation models)",
    )
    p.set_defaults(func=cmd_compile)

    p = sub.add_parser(
        "verify", help="check the Verilog against the Python semantics with Icarus Verilog"
    )
    common(p)
    p.add_argument(
        "--cycles", type=int, default=200, help="random test vectors per module (default 200)"
    )
    p.add_argument("--seed", type=int, default=0)
    p.add_argument("--keep", metavar="DIR", help="keep the generated testbenches in DIR")
    p.set_defaults(func=cmd_verify)

    p = sub.add_parser("ir", help="print the intermediate representation (for debugging)")
    common(p)
    p.set_defaults(func=cmd_ir)

    p = sub.add_parser(
        "viz", help="draw the compiled circuit: cells, registers, instances and their nets"
    )
    common(p)
    p.add_argument(
        "-o",
        "--output",
        help="output file; html is written to <input>_schematic.html by default, "
        "other formats to stdout",
    )
    p.add_argument(
        "-f",
        "--format",
        choices=["html", "svg", "dot", "json"],
        help="html (interactive, every module), svg (one module), dot (Graphviz) or json "
        "(default: from the -o extension, else html)",
    )
    p.add_argument("--module", help="draw only this module (svg: default is the top module)")
    p.add_argument("--open", action="store_true", help="open the result in a web browser")
    p.set_defaults(func=cmd_viz)

    p = sub.add_parser(
        "pins", help="write the board constraints (pin locations, I/O standards, clocks) from PINS"
    )
    common(p)
    p.add_argument("-o", "--output", help="output file (default: stdout)")
    p.add_argument(
        "-f",
        "--format",
        choices=["xdc", "pcf", "lpf", "cst", "qsf", "sdc"],
        help="xdc (Vivado), pcf (iCE40), lpf (ECP5), cst (Gowin), qsf (Quartus) or sdc "
        "(clocks); default: from the -o extension",
    )
    p.set_defaults(func=cmd_pins)
    return parser


def main(argv: list[str] | None = None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    # `py2verilog file.py` is shorthand for `py2verilog compile file.py`.
    if argv and argv[0].endswith(".py"):
        argv.insert(0, "compile")
    parser = build_parser()
    args = parser.parse_args(argv)
    if not getattr(args, "func", None):
        parser.print_help()
        return 2
    try:
        return int(args.func(args))
    except CompileError as exc:
        print(exc.format(), file=sys.stderr)
        return 1
    except FileNotFoundError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":  # pragma: no cover
    sys.exit(main())
