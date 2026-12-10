/* Painting the tunic into an ETC1 texture. The same rule as bridge/etc1.py and bridge/oot3d.py
 * (tests/test_oot3d_mod.py compares the two), so the mod and the bridge give the same picture. */
#ifndef RECOLOR_H
#define RECOLOR_H

#include <stdint.h>

/* True if either half of the block is the tunic's green. */
int has_tunic_green(uint64_t block);

/* `block` with its tunic green painted (r, g, b), shading kept. Other blocks come back unchanged. */
uint64_t recolor_block(uint64_t block, const uint8_t rgb[3]);

#endif
