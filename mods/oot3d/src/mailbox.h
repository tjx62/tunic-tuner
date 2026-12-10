/* The mailbox: how the outside world tells the mod what color each tunic should be.
 * bridge/oot3d.py writes it over Azahar's RPC; the layout there must match this one.
 *
 * It sits at a fixed address in the unused end of the game's last data page, the same in the
 * Europe and USA (Rev 1) versions. The mod fills in magic and version on the first frame of play. */
#ifndef MAILBOX_H
#define MAILBOX_H

#include <stdint.h>

#define MAILBOX_ADDRESS 0x005C6F00u
#define MAILBOX_MAGIC 0x43494E54u /* the bytes "TNIC" */
#define MAILBOX_VERSION 1
#define TUNIC_COUNT 3 /* Kokiri, Goron, Zora */

typedef struct {
    uint32_t magic;               /* +0x00  mod:    "TNIC" */
    uint8_t version;              /* +0x04  mod:    MAILBOX_VERSION */
    uint8_t reserved[3];          /* +0x05 */
    uint32_t changed;             /* +0x08  writer: add 1 after changing anything below */
    uint32_t seen;                /* +0x0C  mod:    the last `changed` it has acted on */
    uint8_t mask;                 /* +0x10  writer: bit n set = paint tunic n; clear = the game's own color */
    uint8_t rgb[TUNIC_COUNT][3];  /* +0x11  writer: R, G, B for each tunic */
} Mailbox;

#endif
