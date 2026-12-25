/*
 * Steam Deck Buttons (package dw.buttons): the game's PlayStation button symbols as A, B, X and Y.
 *
 * Two places draw them:
 *  - the text font: four 12x11 glyphs, repainted in RAM as a filled disc with the letter cut out;
 *  - ETCTIM.BIN: the blinking Cross at the corner of a text box and the "[] PUSH" finisher prompt. The few pixels of the
 *    symbol are matched and replaced in the image's RAM copy as LoadImage sends it to VRAM.
 *
 * The first LoadImage of a session runs before any text is drawn, so that one override does both. Nothing is patched
 * where the stock pixels are not found. Positions follow the pad: Cross = A, Circle = B, Square = X, Triangle = Y.
 */
#include <stdint.h>

#include "cpu_state.h"
#include "mod_plugins.h"

#define LOAD_IMAGE   0x800948A8u    /* (RECT*, u_long*) */
#define GLYPH_CODES  0x801307E0u    /* u16[79], Shift-JIS */
#define GLYPH_DATA   0x80130880u    /* { u16 row[11]; u16 width; }[79], a 0 bit is ink */
#define GLYPH_BYTES  24u

typedef struct {
    uint32_t slot;
    uint16_t code, ink[11];
} Glyph;

/* The USA font shows 81A2 as a Cross and 817E as a Triangle (their Shift-JIS meanings are the other way round). */
static const Glyph k_glyphs[] = {
    {77, 0x81A2, {0x3F80, 0x7FC0, 0xF1E0, 0xEEE0, 0xEEE0, 0xE0E0, 0xEEE0, 0xEEE0, 0xEEE0, 0x7FC0, 0x3F80}},  /* Cross: A */
    {75, 0x819B, {0x3F80, 0x7FC0, 0xE1E0, 0xEEE0, 0xEEE0, 0xE1E0, 0xEEE0, 0xEEE0, 0xE1E0, 0x7FC0, 0x3F80}},  /* Circle: B */
    {76, 0x81A0, {0x3F80, 0x7FC0, 0xEEE0, 0xEEE0, 0xF5E0, 0xFBE0, 0xF5E0, 0xEEE0, 0xEEE0, 0x7FC0, 0x3F80}},  /* Square: X */
    {78, 0x817E, {0x3F80, 0x7FC0, 0xEEE0, 0xEEE0, 0xF5E0, 0xFBE0, 0xFBE0, 0xFBE0, 0xFBE0, 0x7FC0, 0x3F80}},  /* Triangle: Y */
};

/* A symbol inside a 4-bit image: 5 rows of colour indices, `find` replaced by `put`, only within rows [y0, y1). */
typedef struct {
    uint16_t rect[4];               /* the upload: x, y, w (16-bit units), h */
    uint8_t y0, y1, width;
    char find[5][7], put[5][7];
} Icon;

static const Icon k_icons[] = {
    /* text box prompt, three frames */
    {{320, 128, 64, 128}, 0x37, 0x43, 6,
     {"cd33dc", "dcddcd", "3dccd3", "dcddcd", "cd33dc"},
     {"3dccd3", "dc33cd", "cccccc", "cd33dc", "cd33dc"}},
    /* finisher prompt */
    {{896, 384, 64, 64}, 8, 20, 5,
     {"ddddd", "d111d", "d111d", "d111d", "ddddd"},
     {"d111d", "1d1d1", "11d11", "1d1d1", "d111d"}},
};

static int s_on;

static void activate(void) { s_on = 1; }

static int hex(char c) { return c <= '9' ? c - '0' : c - 'a' + 10; }

static void paint_font(void) {
    for (uint32_t i = 0; i < sizeof k_glyphs / sizeof *k_glyphs; ++i) {
        const Glyph *g = &k_glyphs[i];
        if (psx_mod_read_half(GLYPH_CODES + 2 * g->slot) != g->code) continue;
        for (uint32_t r = 0; r < 11; ++r)
            psx_mod_write_half(GLYPH_DATA + GLYPH_BYTES * g->slot + 2 * r, (uint16_t)~g->ink[r]);
    }
}

static uint32_t pixel_addr(const Icon *c, uint32_t data, uint32_t x, uint32_t y) {
    return data + y * c->rect[2] * 2u + x / 2u;
}

static int pixel(const Icon *c, uint32_t data, uint32_t x, uint32_t y) {
    return psx_mod_read_byte(pixel_addr(c, data, x, y)) >> (4 * (x & 1)) & 15;
}

static void paint_icon(const Icon *c, uint32_t data) {
    for (uint32_t y = c->y0; y + 5 <= c->y1; ++y)
        for (uint32_t x = 0; x + c->width <= c->rect[2] * 4u; ++x) {
            uint32_t n = 0;
            const uint32_t all = 5u * c->width;
            while (n < all && pixel(c, data, x + n % c->width, y + n / c->width) == hex(c->find[n / c->width][n % c->width]))
                ++n;
            if (n < all) continue;
            for (n = 0; n < all; ++n) {
                const uint32_t px = x + n % c->width, a = pixel_addr(c, data, px, y + n / c->width);
                const int shift = 4 * (px & 1);
                psx_mod_write_byte(a, (uint8_t)((psx_mod_read_byte(a) & ~(15 << shift)) |
                                                hex(c->put[n / c->width][n % c->width]) << shift));
            }
        }
}

static int on_load_image(struct CPUState *cpu) {
    if (!s_on) return 0;
    paint_font();
    for (uint32_t i = 0; i < sizeof k_icons / sizeof *k_icons; ++i) {
        uint32_t j = 0;
        while (j < 4 && psx_mod_read_half(cpu->gpr[4] + 2 * j) == k_icons[i].rect[j]) ++j;
        if (j == 4) paint_icon(&k_icons[i], cpu->gpr[5]);
    }
    return 0;                       /* the stock LoadImage runs */
}

PSX_MOD_CONSTRUCTOR(dw_buttons_register) {
    psx_mod_register_activation_plugin("dw.buttons", activate);
    psx_mod_register_function_override("dw.buttons:image", LOAD_IMAGE, on_load_image, 0, 0, 0);
}
