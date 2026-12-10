#include "recolor.h"

/* An ETC1 block is a little-endian u64. Bits 40-63 hold two base colors (one per half), bit 33 says
 * how: set = 5-bit color plus a signed 3-bit step to the second, clear = two 4-bit colors.
 * The other bits are the shading, which painting leaves alone. */
#define DIFF (1ull << 33)
#define SHADING (((1ull << 40) - 1) & ~DIFF)
/* a typical green value of the original tunic: that bright becomes the exact color (by_110 divides by it) */
#define GREEN_REFERENCE 110

/* Division by a constant as multiply and shift: the ARM11 has no divide instruction and the library
 * routine would not fit. Exact for every value used here (the test checks the results). */
static int by_255(int v) { /* v <= 8032 */
    return (uint32_t)v * 32897u >> 23;
}

static int by_110(int v) { /* v <= 65080 */
    return ((uint32_t)v >> 1) * 76261u >> 22;
}

typedef struct {
    int c[2][3];
} Bases;

static void bases(uint64_t block, Bases* out) {
    uint32_t high = (uint32_t)(block >> 32);
    for (int i = 0; i < 3; i++) {
        int top = 24 - 8 * i; /* this channel's 8 bits start here in the high word */
        if (high & 2) {
            int a = (high >> (top + 3)) & 31;
            int step = (high >> top) & 7;
            int b = (a + (step >= 4 ? step - 8 : step)) & 31;
            out->c[0][i] = a << 3 | a >> 2;
            out->c[1][i] = b << 3 | b >> 2;
        } else {
            out->c[0][i] = ((high >> (top + 4)) & 15) * 17;
            out->c[1][i] = ((high >> top) & 15) * 17;
        }
    }
}

/* green is more than 1.4 times red and blue */
static int is_green(const int c[3]) {
    return c[1] > 20 && c[1] * 5 > c[0] * 7 && c[1] * 5 > c[2] * 7;
}

/* how far the block's base colors are from the wanted ones */
static int error(uint64_t block, const Bases* want) {
    Bases got;
    bases(block, &got);
    int sum = 0;
    for (int h = 0; h < 2; h++)
        for (int i = 0; i < 3; i++) {
            int d = got.c[h][i] - want->c[h][i];
            sum += d * d;
        }
    return sum;
}

/* `block` with new base colors, in whichever of the two storage forms gets closer to them. */
static uint64_t with_bases(uint64_t block, const Bases* want) {
    uint64_t shading = block & SHADING;
    uint32_t wide = 0, fine = 2; /* the high word of each form (2 = the DIFF bit) */
    int fits = 1;
    for (int i = 0; i < 3; i++) {
        int top = 24 - 8 * i;
        int v = want->c[0][i], w = want->c[1][i];
        wide |= (uint32_t)by_255(v * 15 + 127) << (top + 4) | (uint32_t)by_255(w * 15 + 127) << top;
        int a = by_255(v * 31 + 127);
        int step = by_255(w * 31 + 127) - a;
        if (step < -4 || step > 3)
            fits = 0;
        fine |= (uint32_t)a << (top + 3) | (uint32_t)(step & 7) << top;
    }
    uint64_t best = shading | (uint64_t)wide << 32;
    if (!fits)
        return best;
    uint64_t other = shading | (uint64_t)fine << 32;
    return error(other, want) <= error(best, want) ? other : best;
}

int has_tunic_green(uint64_t block) {
    Bases b;
    bases(block, &b);
    return is_green(b.c[0]) || is_green(b.c[1]);
}

uint64_t recolor_block(uint64_t block, const uint8_t rgb[3]) {
    Bases b;
    bases(block, &b);
    int painted = 0;
    for (int h = 0; h < 2; h++) {
        if (!is_green(b.c[h]))
            continue;
        int bright = b.c[h][1];
        for (int i = 0; i < 3; i++) {
            int v = by_110(rgb[i] * bright + GREEN_REFERENCE / 2);
            b.c[h][i] = v > 255 ? 255 : v;
        }
        painted = 1;
    }
    return painted ? with_bases(block, &b) : block;
}
