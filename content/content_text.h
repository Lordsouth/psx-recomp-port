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
