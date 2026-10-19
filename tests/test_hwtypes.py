import pytest

from py2verilog.hwtypes import HWType, const_type, fits, join, signed_bits, unsigned_bits, wrap


@pytest.mark.parametrize(
    ("value", "bits"),
    [(0, 1), (1, 1), (2, 2), (255, 8), (256, 9)],
)
def test_unsigned_bits(value, bits):
    assert unsigned_bits(value) == bits


@pytest.mark.parametrize(
    ("value", "bits"),
    [(0, 1), (-1, 1), (1, 2), (-128, 8), (127, 8), (128, 9), (-129, 9)],
)
def test_signed_bits(value, bits):
    assert signed_bits(value) == bits


def test_const_type():
    assert const_type(5) == HWType(3)
    assert const_type(-5) == HWType(4, True)


def test_wrap():
    assert wrap(256, HWType(8)) == 0
    assert wrap(-1, HWType(8)) == 255
    assert wrap(255, HWType(8, True)) == -1
    assert wrap(-129, HWType(8, True)) == 127


def test_join():
    assert join(HWType(8), HWType(4)) == HWType(8)
    assert join(HWType(8, True), HWType(4, True)) == HWType(8, True)
    # unsigned 8-bit needs 9 signed bits
    assert join(HWType(8), HWType(4, True)) == HWType(9, True)


def test_fits_and_str():
    assert fits(-128, HWType(8, True))
    assert not fits(128, HWType(8, True))
    assert str(HWType(1)) == "Bool"
    assert str(HWType(8, True)) == "SInt[8]"
    with pytest.raises(ValueError):
        HWType(0)
