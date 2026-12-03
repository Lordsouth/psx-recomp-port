/* content_text.h: UTF-8 to the US game's text bytes. */
#include "content_text.h"

#include <cstdio>
#include <cstring>

namespace {
/* The glyphs with no safe ASCII byte, as their Shift-JIS pair (GAME.md 4.9, 11.3: 817E draws the triangle and 81A2
 * the cross, by their bitmaps). */
struct Pair {
    uint32_t cp;
    uint8_t hi, lo;
};
constexpr Pair PAIRS[] = {
    {'\'', 0x81, 0x75}, {'"', 0x81, 0x76}, {0x25CB, 0x81, 0x9B} /* circle */, {0x25A1, 0x81, 0xA0} /* square */,
    {0x00D7, 0x81, 0xA2} /* cross */,       {0x25B3, 0x81, 0x7E} /* triangle */,
};

bool ascii_glyph(uint32_t c) {
    return (c >= 'a' && c <= 'z') || (c >= 'A' && c <= 'Z') || (c >= '0' && c <= '9') ||
           (c && c < 0x80 && std::strchr(" .,!?:;+-=\\", (int)c));
}

/* One code point from s[*i], strictly (no overlong forms, surrogates or values past U+10FFFF); -1 if invalid. */
long next_cp(const unsigned char* s, size_t* i) {
    const unsigned char b = s[*i];
    const int n = b < 0x80 ? 0 : b >= 0xC2 && b < 0xE0 ? 1 : b >= 0xE0 && b < 0xF0 ? 2 : b >= 0xF0 && b < 0xF5 ? 3 : -1;
    if (n < 0) return -1;
    long cp = n ? b & (0x3F >> n) : b;
    for (int k = 1; k <= n; ++k) {
        if ((s[*i + k] & 0xC0) != 0x80) return -1;  /* also stops at the NUL */
        cp = (cp << 6) | (s[*i + k] & 0x3F);
    }
    if ((n == 2 && cp < 0x800) || (n == 3 && (cp < 0x10000 || cp > 0x10FFFF)) || (cp >= 0xD800 && cp <= 0xDFFF))
        return -1;
    *i += n + 1;
    return cp;
}
}  // namespace

int content_text_to_game(const char* utf8, uint8_t* out, size_t cap, ContentError* err) {
    const unsigned char* s = (const unsigned char*)utf8;
    size_t len = 0;
    for (size_t i = 0; s[i];) {
        const size_t at = i;
        const long cp = next_cp(s, &i);
        if (cp < 0) {
            err->message = "not valid UTF-8";
            return -1;
        }
        uint8_t bytes[2] = {(uint8_t)cp, 0};
        size_t n = 1;
        if (!ascii_glyph((uint32_t)cp)) {
            const Pair* p = nullptr;
            for (const Pair& q : PAIRS)
                if (q.cp == (uint32_t)cp) p = &q;
            if (!p) {
                char code[16];
                std::snprintf(code, sizeof code, "U+%04lX", cp);
                err->message = cp < 0x20 || cp == 0x7F
                                   ? std::string("the game's font cannot draw ") + code
                                   : "the game's font cannot draw '" + std::string(utf8 + at, i - at) + "' (" + code + ")";
                return -1;
            }
            bytes[0] = p->hi, bytes[1] = p->lo, n = 2;
        }
        if (len + n + 1 > cap) {
            err->message = "longer than " + std::to_string(cap ? cap - 1 : 0) + " bytes in the game's text";
            return -1;
        }
        std::memcpy(out + len, bytes, n);
        len += n;
    }
    if (len + 1 > cap) {
        err->message = "longer than " + std::to_string(cap ? cap - 1 : 0) + " bytes in the game's text";
        return -1;
    }
    out[len] = 0;
    return (int)len;
}

int content_text_width(const uint8_t* game, size_t n) {
    int px = 0;
    for (size_t i = 0; i < n && game[i]; ++i) {
        const int b = game[i];
        if (b >= 0x80) {  /* a pair, as content_text_to_game writes them: the apostrophe 5, the double quote 8, a shape 12 */
            const int code = b << 8 | (i + 1 < n ? game[++i] : 0);
            px += code == 0x8175 ? 5 : code == 0x8176 ? 8 : 12;
        } else if (b == ' ') {
            px += 4;
        } else if (b == '.' || b == ',' || b == '!' || b == ':' || b == ';') {
            px += 5;
        } else if (b == '?' || b == '\\') {
            px += 8;
        } else if ((b >= 'A' && b <= 'Z') || b == '+' || b == '-' || b == '=') {
            px += 12;
        } else if (b == 'f' || b == 'j') {
            px += 6;
        } else if (b == 'i' || b == 'l') {
            px += 4;
        } else {
            px += 8;  /* a-z, 0-9 */
        }
    }
    return px;
}
