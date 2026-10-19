"""Expressions whose Verilog sizing differs from naive translation. Verified against iverilog."""

from py2verilog import SInt, UInt, cat, module, reduce_xor, rep


def widen(x: UInt[12]) -> UInt[12]:
    return x


def signed_half(x: SInt[10]) -> SInt[10]:
    return x // 2


@module
def unsigned_ops(
    a: UInt[8], b: UInt[8], c: UInt[4], s: UInt[3]
) -> {
    "sub_wide": UInt[16],
    "not_wide": UInt[16],
    "carry_cmp": bool,
    "sub_cmp": bool,
    "shl_var": UInt[16],
    "shl_trunc": UInt[8],
    "div": UInt[8],
    "mod": UInt[8],
    "cat_sum": UInt[13],
    "fn_arg": UInt[12],
    "nested": UInt[16],
    "rep_x": UInt[12],
    "neg": SInt[10],
}:
    sub_wide = a - b  # borrow must not smear into bits 9..15
    not_wide = ~c  # only 4 bits are inverted
    carry_cmp = a + b > 255  # needs the 9th bit
    sub_cmp = (a - b) == 511  # wraps at 9 bits
    shl_var = a << s
    shl_trunc = a << s
    div = a // (b | 1)
    mod = a % (c | 1)
    cat_sum = cat(a + b, c)
    fn_arg = widen(~c)
    nested = ((a - b) & 0x1FF) + ~c
    rep_x = rep(c - 1, 3)
    neg = -a
    return (
        sub_wide,
        not_wide,
        carry_cmp,
        sub_cmp,
        shl_var,
        shl_trunc,
        div,
        mod,
        cat_sum,
        fn_arg,
        nested,
        rep_x,
        neg,
    )


@module
def signed_ops(
    x: SInt[8], y: SInt[8], u: UInt[8]
) -> {
    "prod": SInt[16],
    "diff": SInt[16],
    "mixed_cmp": bool,
    "mixed_sum": SInt[12],
    "shr": SInt[8],
    "quot": SInt[9],
    "rem": SInt[8],
    "inv": SInt[8],
    "ext": SInt[16],
    "fn": SInt[10],
    "to_u": UInt[16],
    "absdiff": UInt[9],
}:
    prod = x * y
    diff = x - y
    mixed_cmp = u < x
    mixed_sum = u + x - y
    shr = x >> 2
    quot = x // (y | 1)
    rem = x % (y | 1)
    inv = ~x
    ext = SInt[16](x)
    fn = signed_half(x - y)
    to_u = UInt[16](x)
    absdiff = UInt[9](abs(x - y))
    return prod, diff, mixed_cmp, mixed_sum, shr, quot, rem, inv, ext, fn, to_u, absdiff


@module
def slices_and_casts(
    a: UInt[8], b: UInt[8], i: UInt[3]
) -> {
    "sum_lo": UInt[4],
    "sum_bit": bool,
    "dyn_bit": bool,
    "parity": bool,
    "trunc": UInt[3],
    "mux_wide": UInt[16],
}:
    sum_lo = (a + b)[0:4]
    sum_bit = (a + b)[8]
    dyn_bit = (a ^ b)[i]
    parity = reduce_xor(a - b)
    trunc = UInt[3](a * b)
    mux_wide = (a - b) if i[0] else ~b
    return sum_lo, sum_bit, dyn_bit, parity, trunc, mux_wide
