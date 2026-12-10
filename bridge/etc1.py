"""ETC1 texture blocks as the 3DS stores them: 8 bytes per 4x4 pixels, a little-endian u64.

Bits 40-63 hold two base colors (one per half of the block), bit 33 says how they are stored (set:
5-bit color plus a signed 3-bit step to the second; clear: two 4-bit colors). The rest (brightness
tables, flip, per-pixel picks) is the shading, which recoloring leaves alone."""

# brightness steps a pixel can add to its base color, per table: (small, large)
MODIFIERS = ((2, 8), (5, 17), (9, 29), (13, 42), (18, 60), (24, 80), (33, 106), (47, 183))
DIFF = 1 << 33
SHADING = ((1 << 40) - 1) & ~DIFF


def _x4(v):
    return v << 4 | v


def _x5(v):
    return v << 3 | v >> 2


def bases(block):
    """The block's two base colors as ((r, g, b), (r, g, b)), 0-255."""
    if block & DIFF:
        first, second = [], []
        for shift in (59, 51, 43):
            a = block >> shift & 31
            step = block >> (shift - 3) & 7
            step -= 8 if step >= 4 else 0
            first.append(_x5(a))
            second.append(_x5((a + step) & 31))
        return tuple(first), tuple(second)
    return (tuple(_x4(block >> s & 15) for s in (60, 52, 44)),
            tuple(_x4(block >> s & 15) for s in (56, 48, 40)))


def _error(got, want):
    return sum((g - w) ** 2 for a, b in zip(got, want) for g, w in zip(a, b))


def with_bases(block, first, second):
    """`block` with new base colors, in whichever of the two storage forms gets closer to them."""
    shading = block & SHADING
    wide = [((v * 15 + 127) // 255, (w * 15 + 127) // 255) for v, w in zip(first, second)]
    best = shading
    for (a, b), shift in zip(wide, (60, 52, 44)):
        best |= a << shift | b << (shift - 4)
    fine = shading | DIFF
    for v, w, shift in zip(first, second, (59, 51, 43)):
        a = (v * 31 + 127) // 255
        step = (w * 31 + 127) // 255 - a
        if not -4 <= step <= 3:
            return best
        fine |= a << shift | (step & 7) << (shift - 3)
    return fine if _error(bases(fine), (first, second)) <= _error(bases(best), (first, second)) else best


def pixels(block):
    """{(x, y): (r, g, b)} for the block's 16 pixels."""
    first, second = bases(block)
    tables = (block >> 37 & 7, block >> 34 & 7)
    flip = block >> 32 & 1
    out = {}
    for x in range(4):
        for y in range(4):
            i = x * 4 + y
            half = int(y >= 2 if flip else x >= 2)
            step = MODIFIERS[tables[half]][block >> i & 1]
            if block >> (i + 16) & 1:
                step = -step
            base = second if half else first
            out[x, y] = tuple(max(0, min(255, c + step)) for c in base)
    return out
