/* Tunic mod for Ocarina of Time 3D: once a frame, make Link's tunic textures match the mailbox.
 *
 * Adult Link: three textures (Kokiri, Goron, Zora) in linear memory, with untouched copies next to them.
 * Child Link: one texture in video memory, with the untouched original inside the model file.
 *
 * A scene load puts the game's own textures back; the mod sees that on the next frame and paints again.
 * Everything read from the game is checked first, and nothing is written unless the target holds the
 * tunic texture we expect. */
#include "mailbox.h"
#include "recolor.h"

/* The game's memory; the same in Europe and USA (Rev 1). See bridge/oot3d.py. */
#define PLAY_POINTER 0x005043E0u /* -> GlobalContext, the running scene */
#define LINK_AGE 0x0058795Cu     /* 0 adult, 1 child */
#define PLAY_PLAYER 0x20AC       /* GlobalContext -> Player actor */
#define PLAYER_MODEL 0x24DC      /* Player -> model manager -> [0] the model file ("cmb ") */
#define MANAGER_TEXTURES 0x28    /* model manager -> video memory address of each of the model's textures */
#define PLAYER_TUNIC_ANIM 0x2708 /* Player -> adult tunic animation: [0] -> "cmab" file */
#define ANIM_SOURCES 0x0C        /*   -> untouched textures, one after another: green, red, blue */
#define ANIM_SLOTS 0x48          /*   three pointers to the textures that are drawn */

#define TEXTURE_BYTES 0x2000
#define TEXTURE_BLOCKS (TEXTURE_BYTES / 8)
#define MAGIC_CMB 0x20626D63u  /* "cmb " */
#define MAGIC_CMAB 0x62616D63u /* "cmab" */
#define MAGIC_TEX 0x20786574u  /* "tex " */

typedef volatile uint32_t vu32; /* video memory does not take byte writes: always whole words */

/* What was last painted into one texture, so that a frame with nothing to do costs a few reads. */
typedef struct {
    uint32_t address; /* 0 = not painted */
    uint32_t color;
    uint32_t probe; /* offset of a block that painting changed, and what was written there */
    uint32_t low, high;
} Painted;

static Painted painted[TUNIC_COUNT + 1]; /* adult Kokiri, Goron, Zora; child */

static uint32_t word(uint32_t address) {
    return *(vu32*)address;
}

static uint64_t block_at(uint32_t address, int i) {
    return (uint64_t)word(address + i * 8 + 4) << 32 | word(address + i * 8);
}

static int in_heap(uint32_t p) {
    return p >= 0x08000000u && p < 0x0C000000u && !(p & 3);
}

static int in_linear(uint32_t p, uint32_t size) {
    return p >= 0x14000000u && p <= 0x18000000u - size && !(p & 3);
}

static int in_game_memory(uint32_t p) {
    return in_heap(p) || in_linear(p, 4);
}

static int in_video(uint32_t p) {
    return p >= 0x1F000000u && p <= 0x1F600000u - TEXTURE_BYTES && !(p & 7);
}

/* Write the data cache back to memory, where the GPU reads from (svcFlushProcessDataCache). */
static void flush(uint32_t address, uint32_t size) {
    register uint32_t r0 __asm__("r0") = 0xFFFF8001u; /* this process */
    register uint32_t r1 __asm__("r1") = address;
    register uint32_t r2 __asm__("r2") = size;
    __asm__ volatile("svc 0x54" : "+r"(r0), "+r"(r1), "+r"(r2) : : "r3", "r12", "cc", "memory");
}

/* True if `target` holds this tunic's texture, painted or not: painting never touches a block
 * without green, so those must still be as in the green original or in the tunic's own. */
static int is_tunic_texture(uint32_t target, uint32_t green, uint32_t own) {
    for (int i = 0; i < TEXTURE_BLOCKS; i++) {
        uint64_t g = block_at(green, i);
        if (has_tunic_green(g))
            continue;
        uint64_t t = block_at(target, i);
        if (t != g && t != block_at(own, i))
            return 0;
    }
    return 1;
}

/* Make the texture at `target` match the mailbox: painted from `green` if the tunic's bit is set,
 * otherwise `own` (the game's texture for this tunic) if we had painted it. */
static void update(Painted* p, const Mailbox* box, int tunic, uint32_t target, uint32_t green, uint32_t own) {
    int wanted = box->mask >> tunic & 1;
    const uint8_t* rgb = box->rgb[tunic];
    uint32_t color = rgb[0] << 16 | rgb[1] << 8 | rgb[2];
    int there = p->address == target && word(target + p->probe) == p->low && word(target + p->probe + 4) == p->high;

    if (wanted ? there && p->color == color : !there) {
        if (!wanted)
            p->address = 0; /* the game already put its own texture back */
        return;
    }
    if (!is_tunic_texture(target, green, own))
        return; /* a scene is loading, or this memory holds something else by now */

    p->address = 0;
    p->probe = 0;
    for (int i = 0; i < TEXTURE_BLOCKS; i++) {
        uint64_t original = block_at(own, i);
        uint64_t block = wanted ? recolor_block(block_at(green, i), rgb) : original;
        ((vu32*)target)[i * 2] = (uint32_t)block;
        ((vu32*)target)[i * 2 + 1] = (uint32_t)(block >> 32);
        if (wanted && !p->address && block != original) {
            p->address = target;
            p->probe = i * 8;
            p->low = (uint32_t)block;
            p->high = (uint32_t)(block >> 32);
        }
    }
    p->color = color;
    flush(target, TEXTURE_BYTES);
}

static void paint_adult(const Mailbox* box, uint32_t player) {
    uint32_t anim = word(player + PLAYER_TUNIC_ANIM);
    if (!in_game_memory(anim))
        return;
    uint32_t cmab = word(anim);
    if (!in_game_memory(cmab) || word(cmab) != MAGIC_CMAB)
        return;
    uint32_t sources = word(anim + ANIM_SOURCES);
    if (!in_game_memory(sources))
        return;
    for (int i = 0; i < TUNIC_COUNT; i++) {
        uint32_t slot = word(anim + ANIM_SLOTS + 4 * i);
        if (in_linear(slot, TEXTURE_BYTES))
            update(&painted[i], box, i, slot, sources, sources + i * TEXTURE_BYTES);
    }
}

/* The 16-byte, zero-padded name at `address` is `name` (four words). */
static int named(uint32_t address, uint32_t a, uint32_t b, uint32_t c) {
    return word(address) == a && word(address + 4) == b && word(address + 8) == c && word(address + 12) == 0;
}

/* Child Link wears only the Kokiri tunic. */
static void paint_child(const Mailbox* box, uint32_t player) {
    uint32_t manager = word(player + PLAYER_MODEL);
    if (!in_game_memory(manager))
        return;
    uint32_t model = word(manager);
    /* "childlink_v2" */
    if (!in_game_memory(model) || word(model) != MAGIC_CMB || !named(model + 0x10, 0x6C696863, 0x6E696C64, 0x32765F6B))
        return;
    uint32_t textures = model + word(model + 0x2C); /* the "tex " section: count at +8, 0x24-byte entries */
    if (!in_game_memory(textures) || word(textures) != MAGIC_TEX)
        return;
    uint32_t count = word(textures + 8);
    for (uint32_t i = 0; i < count && i < 64; i++) {
        uint32_t entry = textures + 0x0C + i * 0x24;
        /* "childlink_01" */
        if (!named(entry + 0x14, 0x6C696863, 0x6E696C64, 0x31305F6B))
            continue;
        uint32_t original = model + word(model + 0x40) + word(entry + 0x10);
        uint32_t table = word(manager + MANAGER_TEXTURES);
        if (word(entry) != TEXTURE_BYTES || !in_game_memory(original) || !in_game_memory(table))
            return;
        uint32_t video = word(table + 4 * i);
        if (in_video(video))
            update(&painted[TUNIC_COUNT], box, 0, video, original, original);
        return;
    }
}

/* Called by the hook (hook.s) at the start of every frame of play. */
void mod_frame(void) {
    Mailbox* box = (Mailbox*)MAILBOX_ADDRESS;
    if (box->magic != MAILBOX_MAGIC) {
        box->version = MAILBOX_VERSION;
        box->magic = MAILBOX_MAGIC;
    }
    __asm__ volatile("" : : : "memory");
    uint32_t changed = box->changed;

    uint32_t play = word(PLAY_POINTER);
    if (!in_game_memory(play))
        return;
    uint32_t player = word(play + PLAY_PLAYER);
    if (!in_game_memory(player))
        return;
    if (word(LINK_AGE) == 1)
        paint_child(box, player);
    else
        paint_adult(box, player);
    box->seen = changed;
}
