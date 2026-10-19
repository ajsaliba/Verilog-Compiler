from py2verilog.cli import main

from conftest import EXAMPLES, requires_iverilog


def test_compile_to_stdout(capsys):
    assert main(["compile", str(EXAMPLES / "adder.py")]) == 0
    assert "module adder" in capsys.readouterr().out


def test_shorthand_and_output_file(tmp_path, capsys):
    out = tmp_path / "adder.v"
    assert main([str(EXAMPLES / "adder.py"), "-o", str(out), "--top", "add_sub"]) == 0
    text = out.read_text()
    assert "module add_sub" in text and "module adder " not in text
    assert "wrote" in capsys.readouterr().err


def test_compile_error_exit_code(tmp_path, capsys):
    bad = tmp_path / "bad.py"
    bad.write_text(
        "from py2verilog import *\n@module\ndef f(a: UInt[4]) -> UInt[4]:\n    return a / 2\n"
    )
    assert main(["compile", str(bad)]) == 1
    err = capsys.readouterr().err
    assert "bad.py:4" in err and "true division" in err


def test_source_with_byte_order_mark(tmp_path, capsys):
    src = tmp_path / "bom.py"
    src.write_text(
        "from py2verilog import *\n@module\ndef f(a: UInt[4]) -> UInt[4]:\n    return ~a\n",
        encoding="utf-8-sig",
    )
    assert main(["compile", str(src)]) == 0
    assert "assign out = ~a;" in capsys.readouterr().out


def test_ir_dump(capsys):
    assert main(["ir", str(EXAMPLES / "counter.py")]) == 0
    out = capsys.readouterr().out
    assert "module Counter" in out and "seq (tick)" in out


def test_no_command_prints_help(capsys):
    assert main([]) == 2


@requires_iverilog
def test_verify_command(capsys):
    assert main(["verify", str(EXAMPLES / "adder.py"), "--cycles", "20"]) == 0
    assert "ok   adder" in capsys.readouterr().out
