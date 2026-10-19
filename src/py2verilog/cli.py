"""Command-line interface: ``py2verilog compile|verify|ir``."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import __version__
from .compiler import CompileResult, compile_file
from .errors import CompileError


def _compile(args: argparse.Namespace) -> CompileResult:
    result = compile_file(
        args.input, top=args.top, line_comments=getattr(args, "line_comments", False)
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
    tops = [args.top] if args.top else [m.name for m in result.design.modules]
    failed = 0
    for top in tops:
        r = verify(result.design, result.verilog, top, cycles=args.cycles, seed=args.seed,
                   workdir=Path(args.keep) / top if args.keep else None)  # fmt: skip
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

    p = sub.add_parser("compile", help="emit Verilog")
    common(p)
    p.add_argument("-o", "--output", help="output .v file (default: stdout)")
    p.add_argument(
        "--line-comments", action="store_true", help="annotate Verilog with Python source lines"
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
