/* dw_guest.h -- what the native menu screens share (dw_chart.cpp, dw_moves.cpp): calling the game's own 2D routines
 * from a function override, and a line of the 5x7 glyph set (content_icons.h, written in code: no game data) put into
 * the game's text area for renderString to draw.
 *
 * Included inside each file's anonymous namespace use: every name here is file-local to the file that includes it. */
#pragma once
#include "content/content_icons.h"

#include "cpu_state.h"
#include "mod_plugins.h"

#include <cstdint>
#include <initializer_list>
#include <string>

namespace {
/* The game's routines the helpers call (USA executable; decomp config/us/symbols.txt). */
constexpr uint32_t RENDER_RECT = 0x800B8928u, RENDER_BORDER = 0x800BE990u, PLAY_SOUND = 0x800C6374u,
                   RENDER_STRING = 0x800E5B50u, KEY_DOWN = 0x800FC054u;
constexpr uint32_t TEXT_VRAM_X = 704, TEXT_VRAM_Y = 256;  /* the text area, 4-bit (src/main/font.c:17-18) */
constexpr uint32_t COLORCODE = 0x8013465Cu;  /* the ink drawString writes (its low nibble) */

inline int8_t rd8(uint32_t a) { return (int8_t)psx_mod_read_byte(a); }
inline int16_t rd16(uint32_t a) { return (int16_t)psx_mod_read_half(a); }
inline void wr8(uint32_t a, int v) { psx_mod_write_byte(a, (uint8_t)v); }
inline void wr16(uint32_t a, int v) { psx_mod_write_half(a, (uint16_t)v); }

/* Guest calls from an override: arguments 5+ go in the outgoing area at 0x10($sp) below the caller's stack, as the
 * game's own calls pass them; 0x100 bytes above that hold the RECTs and strings a call points at. */
struct Guest {
    CPUState* cpu;
    uint32_t sp, scratch, ra;
    explicit Guest(CPUState* c) : cpu(c), sp(c->gpr[29]), scratch((c->gpr[29] - 0x100u) & ~7u), ra(c->gpr[31]) {}
    ~Guest() { cpu->gpr[29] = sp; }
    uint32_t call(uint32_t fn, std::initializer_list<int32_t> args) {
        int32_t a[12] = {0};
        int n = 0;
        for (int32_t v : args) a[n++] = v;
        const uint32_t frame = scratch - 0x40u;
        for (int i = 4; i < n; ++i) psx_mod_write_word(frame + 0x10u + 4u * (uint32_t)(i - 4), (uint32_t)a[i]);
        cpu->gpr[29] = frame;
        const uint32_t v = psx_mod_call_guest(cpu, fn, ra, (uint32_t)a[0], (uint32_t)a[1], (uint32_t)a[2], (uint32_t)a[3]);
        cpu->gpr[29] = sp;
        return v;
    }
    /* A RECT at scratch + slot * 8. */
    uint32_t rect(int slot, int x, int y, int w, int h) {
        const uint32_t r = scratch + 8u * (uint32_t)slot;
        wr16(r, x), wr16(r + 2, y), wr16(r + 4, w), wr16(r + 6, h);
        return r;
    }
    bool key(int mask) { return call(KEY_DOWN, {mask}) != 0; }
    void sound(int id) { call(PLAY_SOUND, {0, id}); }
    void rect_ft4(int x, int y, int w, int h, int u, int v, int tpage, int clut, int z) {
        call(RENDER_RECT, {(int16_t)x, (int16_t)y, (uint8_t)w, (uint8_t)h, (uint8_t)u, (uint8_t)v, (int16_t)tpage,
                           (int16_t)clut, z, 0});
    }
    void border(int x, int y, int w, int h, int32_t c1, int32_t c2, int r, int g, int b, int z) {
        call(RENDER_BORDER, {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h, c1, c2, (uint8_t)r, (uint8_t)g, (uint8_t)b, z});
    }
    void string(int color, int x, int y, int w, int h, int u, int v, int z, int shadow) {
        call(RENDER_STRING, {color, x, y, w, h, u, v, z, shadow});
    }
};

/* A line's width in the 5x7 set: 6 px a glyph, 3 a space (any other character), less the last column. */
inline int glyph_width(const std::string& t) {
    int w = 0;
    for (char c : t) w += content_glyph5x7(c) ? 6 : 3;
    return w - 1;
}

/* Lines of 5x7 glyphs, 8 px apart, written over the text area's rect (u, v, w, h) in the ink drawString writes, the
 * rest of the rect cleared; renderString then draws them in any of its colours. w a multiple of 4, at most 64. */
inline void glyph_lines(const std::string* lines, int n, int u, int v, int w, int h) {
    uint8_t px[24][64] = {};
    const int ink = (psx_mod_read_byte(COLORCODE) & 15) ? (psx_mod_read_byte(COLORCODE) & 15) : 1;
    for (int l = 0; l < n; ++l) {
        int x = 0;
        for (char c : lines[l]) {
            const uint8_t* r = content_glyph5x7(c);
            if (!r) {
                x += 3;  /* a space */
                continue;
            }
            for (int y = 0; y < 7; ++y)
                for (int b = 0; b < 5; ++b)
                    if (r[y] >> (4 - b) & 1 && x + b < w && l * 8 + y < h) px[l * 8 + y][x + b] = (uint8_t)ink;
            x += 6;
        }
    }
    uint16_t words[24 * 16];
    for (int y = 0; y < h; ++y)
        for (int q = 0; q < w / 4; ++q)
            words[y * (w / 4) + q] = (uint16_t)(px[y][4 * q] | px[y][4 * q + 1] << 4 | px[y][4 * q + 2] << 8 |
                                                px[y][4 * q + 3] << 12);
    psx_mod_vram_write(TEXT_VRAM_X + (uint32_t)u / 4, TEXT_VRAM_Y + (uint32_t)v, (uint32_t)w / 4, (uint32_t)h, words);
}
}  // namespace
