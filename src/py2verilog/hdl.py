"""The Python-side hardware description vocabulary.

User scripts import these names so that they are valid, importable Python. The
compiler never executes the script: it reads the source with :mod:`ast` and
recognises these names syntactically. The runtime objects below exist so that
editors, linters and ``python script.py`` are all happy.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, TypeVar

F = TypeVar("F", bound=Callable[..., Any])


class _HWTypeSpec:
    """A concrete hardware type such as ``UInt[8]`` (runtime placeholder)."""

    def __init__(self, family: str, width: int) -> None:
        self.family = family
        self.width = width

    def __call__(self, value: int) -> int:
        """Convert a Python int the way the hardware cast would."""
        mask = (1 << self.width) - 1
        value &= mask
        if self.family == "SInt" and value >> (self.width - 1):
            value -= 1 << self.width
        return value

    def __repr__(self) -> str:
        return f"{self.family}[{self.width}]"


class _TypeFamily:
    def __init__(self, family: str) -> None:
        self.family = family

    def __getitem__(self, width: int) -> _HWTypeSpec:
        return _HWTypeSpec(self.family, width)

    def __repr__(self) -> str:
        return self.family


UInt = _TypeFamily("UInt")
"""Unsigned bit vector: ``UInt[8]`` -> ``wire [7:0]``."""

SInt = _TypeFamily("SInt")
"""Two's complement signed bit vector: ``SInt[8]`` -> ``wire signed [7:0]``."""

Bool = _HWTypeSpec("UInt", 1)
"""A single bit."""


class _Marker:
    """Subscriptable marker used for port/storage declarations."""

    def __init__(self, name: str) -> None:
        self.name = name

    def __getitem__(self, item: Any) -> _Marker:
        return self

    def __repr__(self) -> str:
        return self.name


Input = _Marker("Input")
Output = _Marker("Output")
Reg = _Marker("Reg")
Wire = _Marker("Wire")
Mem = _Marker("Mem")
Clock = _Marker("Clock")
Reset = _Marker("Reset")
AsyncReset = _Marker("AsyncReset")


def module(fn: F) -> F:
    """Mark a function as a combinational hardware module."""
    fn.__py2verilog_module__ = True  # type: ignore[attr-defined]
    return fn


def comb(fn: F) -> F:
    """Mark a :class:`Module` method as combinational logic (``always @(*)``)."""
    fn.__py2verilog_comb__ = True  # type: ignore[attr-defined]
    return fn


def seq(fn: F) -> F:
    """Mark a :class:`Module` method as clocked logic (``always @(posedge clk)``)."""
    fn.__py2verilog_seq__ = True  # type: ignore[attr-defined]
    return fn


class Module:
    """Base class for modules described as classes (ports, registers, logic)."""


def _compile_only(name: str) -> Callable[..., Any]:
    def stub(*args: Any, **kwargs: Any) -> Any:
        raise RuntimeError(f"{name}() is a hardware primitive; compile the script with py2verilog")

    stub.__name__ = name
    return stub


cat = _compile_only("cat")
"""``cat(a, b)`` -> ``{a, b}`` (first argument is the most significant)."""

rep = _compile_only("rep")
"""``rep(x, n)`` -> ``{n{x}}``."""


def clog2(n: int) -> int:
    """Bits needed to address ``n`` items (usable in widths at compile time)."""
    return max(1, (n - 1).bit_length())


reduce_or = _compile_only("reduce_or")
reduce_and = _compile_only("reduce_and")
reduce_xor = _compile_only("reduce_xor")

__all__ = [
    "AsyncReset",
    "Bool",
    "Clock",
    "Input",
    "Mem",
    "Module",
    "Output",
    "Reg",
    "Reset",
    "SInt",
    "UInt",
    "Wire",
    "cat",
    "clog2",
    "comb",
    "module",
    "reduce_and",
    "reduce_or",
    "reduce_xor",
    "rep",
    "seq",
]
