"""Hardware value types and the integer arithmetic that defines their semantics."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class HWType:
    """A bit vector of ``width`` bits, unsigned or two's complement signed.

    ``enum`` names the Python ``IntEnum`` the value came from, for readability only.
    """

    width: int
    signed: bool = False
    enum: str | None = None

    def __post_init__(self) -> None:
        if self.width < 1:
            raise ValueError(f"bit width must be at least 1, got {self.width}")

    def __str__(self) -> str:
        if self.enum:
            return self.enum
        if self.width == 1 and not self.signed:
            return "Bool"
        return f"{'SInt' if self.signed else 'UInt'}[{self.width}]"

    @property
    def min(self) -> int:
        return -(1 << (self.width - 1)) if self.signed else 0

    @property
    def max(self) -> int:
        return (1 << (self.width - 1)) - 1 if self.signed else (1 << self.width) - 1

    def plain(self) -> HWType:
        """The same type without enum decoration."""
        return HWType(self.width, self.signed) if self.enum else self


@dataclass(frozen=True)
class MemType:
    """An unpacked array of ``depth`` words: ``Mem[UInt[8], 16]``."""

    elem: HWType
    depth: int

    def __str__(self) -> str:
        return f"Mem[{self.elem}, {self.depth}]"


BOOL = HWType(1)


def unsigned_bits(value: int) -> int:
    """Bits needed to hold a non-negative value (at least 1)."""
    return max(1, value.bit_length())


def signed_bits(value: int) -> int:
    """Bits needed to hold ``value`` in two's complement."""
    if value >= 0:
        return value.bit_length() + 1
    return (~value).bit_length() + 1


def const_type(value: int) -> HWType:
    """The narrowest natural type of an integer literal."""
    if value < 0:
        return HWType(signed_bits(value), True)
    return HWType(unsigned_bits(value), False)


def as_signed(t: HWType) -> HWType:
    """The narrowest signed type holding every value of ``t``."""
    return t.plain() if t.signed else HWType(t.width + 1, True)


def join(a: HWType, b: HWType) -> HWType:
    """The narrowest type holding every value of both ``a`` and ``b``."""
    if a == b:
        return a
    if a.signed == b.signed:
        return HWType(max(a.width, b.width), a.signed)
    sa, sb = as_signed(a), as_signed(b)
    return HWType(max(sa.width, sb.width), True)


def fits(value: int, t: HWType) -> bool:
    return t.min <= value <= t.max


def wrap(value: int, t: HWType) -> int:
    """Reduce an integer to the value a ``t``-typed signal would hold."""
    value &= (1 << t.width) - 1
    if t.signed and value >> (t.width - 1):
        value -= 1 << t.width
    return value


def to_bits(value: int, width: int) -> int:
    """The raw bit pattern (non-negative) of ``value`` truncated to ``width`` bits."""
    return value & ((1 << width) - 1)
