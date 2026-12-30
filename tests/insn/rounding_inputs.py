# SPDX-License-Identifier: Apache-2.0
"""Finite IEEE input bits around rounding boundaries (not reference results)."""
from fractions import Fraction
from functools import lru_cache
import re


FRAC = {16: 10, 32: 23, 64: 52}
BIAS = {16: 15, 32: 127, 64: 1023}
SIZE = {"h": 16, "s": 32, "d": 64, "b": 8}


def neighbours(width, centers):
    sign = 1 << (width - 1)
    return tuple(s | (v + delta) for v in centers for s in (0, sign)
                 for delta in (-1, 0, 1))


def to_integer(op):
    return op.startswith("frint") or bool(re.fullmatch(r"fcvt[amnpzs][su]|fjcvtzs", op))


@lru_cache(maxsize=None)
def integer_halves(width):
    """Both sides of +/-0.5, +/-1.5 and +/-2.5 in the *source* precision."""
    f, b = FRAC[width], BIAS[width]
    return neighbours(width, ((b-1) << f, (b << f) | (1 << (f-1)),
                              ((b+1) << f) | (1 << (f-2))))


@lru_cache(maxsize=None)
def last_halves(width):
    """The first and last ties whose ULP is 0.5, 2^22+0.5 and 2^23-0.5 for FP32.

    The neighbours are integers. The integer below is even for one tie, odd for the other.
    """
    f, b = FRAC[width], BIAS[width]
    return neighbours(width, (((b+f-1) << f) + 1, ((b+f) << f) - 1))


@lru_cache(maxsize=None)
def narrowing_halves(width, precision):
    """Ties around 1 at even and odd destination significands; both signs.

    ``precision`` is the number of stored destination fraction bits, not the
    source width. The source ULP immediately below/above each tie is exact.
    """
    f = FRAC[width]
    assert 0 < precision < f
    one = BIAS[width] << f
    half = 1 << (f - precision - 1)
    return neighbours(width, (one + half, one + 3*half))


def values(op, source, dest):
    if source not in FRAC:
        return ()
    if to_integer(op):
        return integer_halves(source)
    if op in ("bfcvt", "bfcvtn", "bfcvtn2") and source == 32 and dest == 16:
        return narrowing_halves(source, 7)
    if op in ("fcvt", "fcvtn", "fcvtn2", "fcvtxn", "fcvtxn2"):
        if dest in FRAC and dest < source:
            return narrowing_halves(source, FRAC[dest])
        if dest == 8:
            # Both potential FP8 significand widths. These are raw finite
            # input patterns, not a claim about the configured FP8 format.
            return narrowing_halves(source, 2) + narrowing_halves(source, 3)
    return ()


def mode_values(op, source, dest):
    """(RMode, values) of the later stage: values() again under RP, RM and RZ, and the
    last ties under all four modes. Mode 0 of values() has its own, older stage."""
    near = values(op, source, dest)
    last = last_halves(source) if near and to_integer(op) else ()
    return tuple((mode, palette) for mode in range(4)
                 if (palette := (near if mode else ()) + last))


def scalar_operands(asm):
    """Only explicit scalar FP operands; never infer a raw word's precision."""
    m = re.match(r"^\s*([a-z0-9]+)\s+([hsdwx])(?:[0-9]+|zr)\s*,\s*([hsd])(\d+)\b",
                 asm.lower())
    if m is None:
        return None
    op, dst, src, reg = m.groups()
    return op, SIZE[src], SIZE.get(dst), "V" + reg


FZ = 1 << 24
MINIMUM = {32: 0x00800000, 64: 0x0010000000000000}
# The product is 1 - 2^-46 (S) or 1 - 2^-104 (D) times the smallest normal.
BELOW = {32: (0x20000001, 0x1ffffffe), 64: (0x2000000000000001, 0x1ffffffffffffffe)}
ROOT = {32: 0x20000000, 64: 0x2000000000000000}
# FP64 inputs of a conversion to FP32: the last one below the smallest FP32 normal, and the
# tie between that normal and the largest number of the same precision below it.
NARROW = (0x380fffffffffffff, 0x380ffffff0000000)
# For FRECPS. 2 minus the product is just above the tie between 2 and the number below it.
STEP = {32: (0x3f800001, 0x337ffffe), 64: (0x3ff0000000000001, 0x3c9ffffffffffffe)}
PRODUCT_SIGN = {"fmadd": 1, "fnmadd": 1, "fmla": 1, "fmsub": -1, "fnmsub": -1, "fmls": -1}
FP_OPERAND = re.compile(r"v(\d+)\.(\d*)([sd])(?:\[(\d+)\])?|([sd])(\d+)")


def fp_operands(asm):
    """Mnemonic and explicit S/D operands: register, lane width, lanes, selected lane."""
    op, *rest = asm.lower().split("//", 1)[0].split(None, 1) or [""]
    found = [FP_OPERAND.fullmatch(part.strip()) for text in rest for part in text.split(",")]
    if not found or None in found:
        return None, ()
    return op, tuple(
        ("V"+(m[6] or m[1]), SIZE[m[5] or m[3]], int(m[2] or 1), int(m[4]) if m[4] else None)
        for m in found)


def finite_value(bits, width):
    f = FRAC[width]
    exponent = bits >> f & 2*BIAS[width]+1
    significand = bits & (1 << f)-1 | (exponent > 0) << f
    magnitude = significand * Fraction(2)**(max(exponent, 1)-BIAS[width]-f)
    return -magnitude if bits >> width-1 else magnitude


def rounds_up_to_minimum(x, width):
    least = finite_value(MINIMUM[width], width)
    return least - least/(1 << FRAC[width]+2) <= abs(x) < least


def spread(sources, rows, shift, count):
    """Put a different row into each lane. A later source wins a shared register."""
    block = {}
    for i, (reg, _, _, element) in enumerate(sources):
        for lane in range(count) if element is None else (element,):
            block[reg, lane] = rows[(lane+shift) % len(rows)][i]
    return block


def flush_inputs(asm):
    """(FPCR, lane size, {(register, lane): bits}) of the inputs from flush_fixed_start on.

    With FZ set Arm flushes a result below the smallest normal before rounding, x86 after it.
    They differ if rounding to nearest, or away from zero, gives the smallest normal.
    """
    op, args = fp_operands(asm)
    if len(args) < 2 or args[0][1] not in MINIMUM:
        return []
    dest, width, count = args[0][1], args[1][1], args[0][2]
    sign = 1 << (width-1)
    if op in ("fcvt", "fcvtn", "fcvtn2") and (dest, width) == (32, 64):
        sources, count = args[1:], args[1][2]
        below = [(s | x,) for x in NARROW for s in (0, sign)]
        exact = [(s | 0x3810000000000000,) for s in (0, sign)]
        result = lambda x: x
    elif op in ("fmul", "fnmul", "fmulx") and len(args) == 3:
        sources = args[1:]
        (n, m), root = BELOW[width], ROOT[width]
        below = [(n, m), (sign | n, m)]
        exact = [(root, root), (sign | root, root)]
        result = lambda n, m: n*m
    elif op in PRODUCT_SIGN and len(args) in (3, 4):
        # The smallest normal minus its square. The addend is the fourth operand or Vd.
        sources = (args[3] if len(args) == 4 else args[0],) + args[1:3]
        least, product = MINIMUM[width], PRODUCT_SIGN[op]
        below = [(s | least, (s ^ sign if product > 0 else s) | least, least) for s in (0, sign)]
        exact = [(s | least, s | least, 0) for s in (0, sign)]
        result = lambda a, n, m: a + product*n*m
    elif op == "frecps" and len(args) == 3 and args[1][0] != args[2][0]:
        # Nothing tiny here, but a second rounding would show with RMode RM and RZ.
        return [(mode << 22, width//8, spread(args[1:], [STEP[width]], 0, count))
                for mode in range(4)]
    else:
        return []

    def selected(rows, wanted):
        blocks = []
        for shift in range(len(rows)):
            block = spread(sources, rows, shift, count)
            lanes = ([finite_value(block[reg, lane if element is None else element], width)
                      for reg, _, _, element in sources] for lane in range(count))
            if block not in blocks and any(wanted(result(*values)) for values in lanes):
                blocks.append(block)
        return blocks

    # A register used twice has one value. Then the last source may need the other sign, and
    # a square n * n is never that close below the smallest normal.
    flipped = [row[:-1] + (row[-1] ^ sign,) for row in below]
    near = (selected(below, lambda x: rounds_up_to_minimum(x, dest)) or
            selected(flipped, lambda x: rounds_up_to_minimum(x, dest)))
    if not near:
        return []
    # Controls: the smallest normal itself is not flushed, and nothing is without FZ.
    kept = selected(exact, lambda x: abs(x) == finite_value(MINIMUM[dest], dest))
    return [(control, width//8, block) for control, blocks in
            [(FZ | mode << 22, near) for mode in range(4)] + [(FZ, kept), (0, near)]
            for block in blocks]


def flush_cases(entry, first, layout):
    cases = []
    for control, size, lanes in flush_inputs(entry.get("asm", "")):
        block = bytearray(first)
        for name, value in (("FPCR", control), ("FPSR", 0), ("NZCV", 0)):
            off, n = layout.offset[name]
            block[off:off+n] = value.to_bytes(n, "little")
        for (reg, lane), bits in lanes.items():
            off = layout[reg] + lane*size
            block[off:off+size] = bits.to_bytes(size, "little")
        cases.append(bytes(block))
    return cases
