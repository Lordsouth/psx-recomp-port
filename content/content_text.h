/* Pack text in UTF-8 to the bytes the US game stores and draws (docs/GAME.md 4.9, 11.3). */
#pragma once
#include <cstddef>
#include <cstdint>
#include <string>

struct ContentError {
    std::string message;
};

/* Writes the game's form of utf8 to out, then a NUL, within cap bytes. Returns its length without the NUL, or -1 with
 * err->message set: invalid UTF-8, a character the US font has no glyph for (named, with its code point), or too long.
 * The game's text routines (drawString, src/main/font.c:1740-1760; the textbox, src/main/script_textbox.c:772-777)
 * draw an ASCII byte through convertAsciiToJis (src/main/sjis.c:63) and take a byte with the high bit as the first of a
 * Shift-JIS pair. Stock names are ASCII. So letters, digits, space and . , ! ? : ; + - = \ stay one ASCII byte, which
 * both routines map into the 79-glyph table (font.c:1391-1401). The apostrophe, the double quote and the four button
 * shapes are written as their pair: ASCII ' and " convert to 8166 and 8168, which have no glyph (drawString alone
 * turns ' into 8175 first). */
int content_text_to_game(const char* utf8, uint8_t* out, size_t cap, ContentError* err);

/* Pixels the game's drawString advances over game text of n bytes (what content_text_to_game wrote), summed from
 * docs/GAME.md 4.9's glyph widths: A-Z 12; a-z 8, but f and j 6, i and l 4; 0-9 8; . , ! : ; and the apostrophe 5; ?
 * and \ 8; + - = and the four button shapes 12. A space is 4: drawString (src/main/font.c:1740-1760, US) advances by
 * what drawGlyph returns, the glyph's own width, and 0x8140 is the table's own glyph (CHAR_TO_GLYPH_TABLE, width 4),
 * not the textbox's rule of the previous glyph's advance (src/main/script_textbox.c:780-804). Item names and
 * descriptions are drawn by drawString. A byte with the high bit set and the byte after it are one Shift-JIS pair;
 * a pair with no glyph draws the triangle, 12. */
int content_text_width(const uint8_t* game, size_t n);
