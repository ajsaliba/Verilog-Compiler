"""A readable text dump of the IR, for debugging the compiler (`py2verilog ir`)."""

from __future__ import annotations

from . import ir


def expr_str(e: ir.Expr) -> str:
    t = f":{e.type}"
    if isinstance(e, ir.Const):
        return f"{e.name or e.value}{t}"
    if isinstance(e, ir.Ref):
        return e.sig.name
    if isinstance(e, ir.BinOp | ir.Compare | ir.Logic):
        return f"({expr_str(e.a)} {e.op} {expr_str(e.b)}){t}"
    if isinstance(e, ir.Unary):
        return f"{e.op}({expr_str(e.a)}){t}"
    if isinstance(e, ir.Mux):
        return f"({expr_str(e.cond)} ? {expr_str(e.a)} : {expr_str(e.b)}){t}"
    if isinstance(e, ir.Slice):
        return f"{expr_str(e.base)}[{e.hi}:{e.lo}]"
    if isinstance(e, ir.Index):
        return f"{expr_str(e.base)}[{expr_str(e.index)}]"
    if isinstance(e, ir.MemRead):
        return f"{e.mem.name}[{expr_str(e.addr)}]"
    if isinstance(e, ir.Concat):
        return "{" + ", ".join(expr_str(p) for p in e.parts) + "}"
    if isinstance(e, ir.Repeat):
        return f"{{{e.count}{{{expr_str(e.part)}}}}}"
    if isinstance(e, ir.Cast):
        return f"cast<{e.type}>({expr_str(e.a)})"
    if isinstance(e, ir.Call):
        return f"{e.func.name}({', '.join(expr_str(a) for a in e.args)}){t}"
    if isinstance(e, ir.Tristate):
        return f"tristate({expr_str(e.value)}, {expr_str(e.enable)}){t}"
    return repr(e)


def stmts_str(stmts: list[ir.Stmt], depth: int) -> list[str]:
    ind = "  " * depth
    out: list[str] = []
    for s in stmts:
        if isinstance(s, ir.Assign):
            op = "=" if s.blocking else "<="
            out.append(f"{ind}{expr_str(s.target)} {op} {expr_str(s.value)}")
        elif isinstance(s, ir.If):
            out.append(f"{ind}if {expr_str(s.cond)}:")
            out += stmts_str(s.then, depth + 1)
            if s.else_:
                out.append(f"{ind}else:")
                out += stmts_str(s.else_, depth + 1)
        elif isinstance(s, ir.Case):
            out.append(f"{ind}case {expr_str(s.subject)}:")
            for item in s.items:
                out.append(f"{ind}  {', '.join(expr_str(v) for v in item.values)}:")
                out += stmts_str(item.body, depth + 2)
            if s.default is not None:
                out.append(f"{ind}  default:")
                out += stmts_str(s.default, depth + 2)
    return out


def dump_module(m: ir.Module) -> str:
    kind = " (extern" + (", simulation model)" if m.has_model else ")") if m.extern else ""
    out = [f"module {m.name}{kind}"]
    for k, v in m.params.items():
        out.append(f"  param {k} = {v!r}")
    for p in m.ports:
        role = f" [{p.role.value}]" if p.role is not ir.Role.DATA else ""
        if p.role is ir.Role.RESET:
            role = (
                role[:-1]
                + (", async" if p.async_reset else "")
                + (", active low" if p.active_low else "")
                + "]"
            )
        out.append(f"  {p.kind.value} {p.name}: {p.type}{role}")
    for s in m.signals:
        extra = " (reg)" if s.procedural else ""
        reset = f" reset={s.reset}" if s.reset is not None else ""
        init = f" init[{len(s.init)}]" if s.init is not None else ""
        out.append(f"  {s.kind.value} {s.name}: {s.type}{extra}{reset}{init}")
    for item in m.items:
        if isinstance(item, ir.ContAssign):
            out.append(f"  assign {item.target.name} = {expr_str(item.value)}")
        elif isinstance(item, ir.AlwaysComb):
            out.append(f"  comb ({item.label}):")
            out += stmts_str(item.body, 2)
        elif isinstance(item, ir.AlwaysFF):
            rst = (
                f", reset {item.reset.name}{' async' if item.async_reset else ''}"
                if item.reset
                else ""
            )
            edge = "negedge " if item.negedge else ""
            out.append(f"  seq ({item.label}) @ {edge}{item.clock.name}{rst}:")
            if item.reset_body:
                out.append("    on reset:")
                out += stmts_str(item.reset_body, 3)
            out += stmts_str(item.body, 2)
        elif isinstance(item, ir.Instance):
            conns = ", ".join(f"{k}={expr_str(v)}" for k, v in item.conns.items())
            params = "".join(f" #{k}={v!r}" for k, v in item.params.items())
            out.append(f"  instance {item.name}: {item.module.name}{params}({conns})")
    for f in m.functions:
        out.append(
            f"  function {f.name}({', '.join(f'{a.name}: {a.type}' for a in f.args)}) -> {f.ret_type}:"
        )
        if f.table is not None:
            out.append(f"    rom[{len(f.table)}] = {table_preview(f.table)}")
            continue
        out += stmts_str(f.body, 2)
    return "\n".join(out)


def dump_design(d: ir.Design) -> str:
    return "\n\n".join(dump_module(m) for m in d.modules) + "\n"


def table_preview(values: tuple[int, ...], limit: int = 16) -> str:
    head = ", ".join(str(v) for v in values[:limit])
    return f"({head}{', ...' if len(values) > limit else ''})"
