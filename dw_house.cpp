/* Jijimon's house: the guide and Biyomon (Part 5; docs/superpowers/specs/2026-12-01-house-guide-transport-design.md,
 * docs/INTERNALS.md "Part 5").
 *
 * The dw.house package patches each house row's MAPHEAD `FB` operand (tools/gen_house.py) to a script id served here:
 * 237 (row 218, the small house), 238 (row 205, the grown house's front), 239 (row 206, its back). Each is a
 * trampoline script: for every section of the row's stock script, a body `JUMP_TO_FILE <stock script> <section>`, so
 * a talk, a step cell, an arrival or a loss continuation runs the stock section unchanged (the jump loads the stock
 * script over the one buffer; the next callScriptSection reloads ours). getScript (script_interp.c:647-668) is
 * filtered here as dw_newmaps.c filters it: an id already active is the buffer's (decline), else the script is written
 * into the buffer MAP_SCRIPT_PTR names and made active.
 *
 * The guide: in 237 and 239 the Botamon record's talk section (scriptId 7 in the small house, 5 in the back room) is
 * the guide's menu instead of a trampoline: "How will my partner evolve?" jumps to script 240, built here at every
 * load; "Any tips?" jumps to the stock section (his own talk); "Bye." ends. Emulation thread. */
#include "cpu_state.h"
#include "mod_plugins.h"

#include <cstdint>
#include <cstring>
#include <string>
#include <vector>

namespace {
constexpr uint32_t GET_SCRIPT = 0x80106218u;
constexpr uint32_t ACTIVE_MAP_SCRIPT = 0x80134FC2u;  /* u16 */
constexpr uint32_t MAP_SCRIPT_PTR = 0x80134FB4u;     /* u8*: the 0x4000 B script buffer */
constexpr uint32_t SCRIPT_BUFFER_SIZE = 0x4000u;
constexpr uint32_t CURRENT_SCRIPT_ID = 0x80134FC0u;  /* u16: the row's script, set by its FB op */
constexpr uint16_t ADVICE = 240;                     /* the guide's advice, rebuilt at every load */

struct HouseRow {
    uint16_t row, stock, served, n;
    uint16_t sections[32];
};
const HouseRow k_rows[] = {
#include "dw_house_sections.inc"
};

void put16(std::vector<uint8_t>& b, uint32_t v) {
    b.push_back((uint8_t)v);
    b.push_back((uint8_t)(v >> 8));
}

/* Text for `1A` (docs/GAME.md 4.9): fullwidth Shift-JIS pairs for the glyphs the US font has (letters, digits, space
 * and . , ! ? : ; ' - + =); anything else is a question mark. */
std::vector<uint8_t> sjis(const std::string& t) {
    std::vector<uint8_t> b;
    for (const char c : t) {
        uint16_t w = 0x8148;  /* ? */
        if (c >= 'A' && c <= 'Z') w = (uint16_t)(0x8260 + (c - 'A'));
        else if (c >= 'a' && c <= 'z') w = (uint16_t)(0x8281 + (c - 'a'));
        else if (c >= '0' && c <= '9') w = (uint16_t)(0x824F + (c - '0'));
        else if (c == ' ') w = 0x8140;
        else if (c == '.') w = 0x8142;
        else if (c == ',') w = 0x8143;
        else if (c == ':') w = 0x8146;
        else if (c == ';') w = 0x8147;
        else if (c == '!') w = 0x8149;
        else if (c == '\'') w = 0x8175;
        else if (c == '-') w = 0x817C;
        else if (c == '+') w = 0x817B;
        else if (c == '=') w = 0x8181;
        b.push_back((uint8_t)(w >> 8));
        b.push_back((uint8_t)w);
    }
    return b;
}

/* Rows of one `1A` text: joined by 0D 00, ended by 0D 00 00 00 (GAME.md 4.9). */
std::vector<uint8_t> text(const std::vector<std::string>& rows) {
    std::vector<uint8_t> b = {0x1A, 0};
    for (size_t i = 0; i < rows.size(); ++i) {
        if (i) b.push_back(0x0D), b.push_back(0);
        const std::vector<uint8_t> t = sjis(rows[i]);
        b.insert(b.end(), t.begin(), t.end());
    }
    b.insert(b.end(), {0x0D, 0, 0, 0});
    return b;
}

/* A script body under construction: bytes, and u16 fixups to label offsets (from the script's start). */
struct Body {
    std::vector<uint8_t> b;
    std::vector<std::pair<size_t, int>> fix;  /* (where, label) */
    std::vector<size_t> label;
    void add(const std::vector<uint8_t>& x) { b.insert(b.end(), x.begin(), x.end()); }
    void ref(int l) { fix.push_back({b.size(), l}), put16(b, 0); }
    int mark() { label.push_back(b.size()); return (int)label.size() - 1; }
    void at(int l) { label[(size_t)l] = b.size(); }
    void jump_file(uint16_t script, uint16_t section) {  /* JUMP_TO_FILE: 17 00 <script> <section> (GAME.md 4.5) */
        add({0x17, 0}), put16(b, script), put16(b, section);
    }
    void end() { add({0xFF, 0}); }
};

/* The guide's menu as his talk section (owner = his scriptId; GAME.md 4.5, 4.10). */
Body guide_menu(uint16_t stock, uint8_t owner) {
    Body s;
    const int advice = s.mark(), tips = s.mark(), bye = s.mark();
    s.add({0x1B, owner});
    s.add(text({"Hello, Tamer! I know a lot", "about how Digimon evolve.", "What would you like to know?"}));
    s.add({0x10, 3}), s.ref(advice), s.ref(tips), s.ref(bye);  /* SET_SELECTION, three rows */
    std::vector<uint8_t> rows = text({"How will my partner evolve?", "Any tips?", "Bye."});
    s.add(rows), s.add({0x12, 0, 0x16, 0}), s.ref(bye);       /* the cancel code: Triangle is Bye */
    s.at(advice), s.jump_file(ADVICE, 0);
    s.at(tips), s.jump_file(stock, owner);
    s.at(bye), s.end();
    return s;
}

/* A script file (docs/GAME.md 4.1): u16 first-body offset, {u16 section, u16 offset} entries, 0xFFFF, the bodies.
 * sections[i] runs bodies[i]; each body's fixups are relative to its own start. */
std::vector<uint8_t> script(const std::vector<uint16_t>& ids, const std::vector<Body>& bodies) {
    std::vector<uint8_t> b;
    const uint32_t first = 2 + 4u * (uint32_t)ids.size() + 2;
    put16(b, first);
    uint32_t at = first;
    for (size_t i = 0; i < ids.size(); ++i) put16(b, ids[i]), put16(b, at), at += (uint32_t)bodies[i].b.size();
    put16(b, 0xFFFF);
    for (const Body& body : bodies) {
        const size_t base = b.size();
        b.insert(b.end(), body.b.begin(), body.b.end());
        for (const auto& [where, l] : body.fix) {
            const uint32_t to = (uint32_t)(base + body.label[(size_t)l]);
            b[base + where] = (uint8_t)to, b[base + where + 1] = (uint8_t)(to >> 8);
        }
    }
    return b;
}

/* The guide's talk section in this row: the Botamon record's scriptId, or 0 (none in the grown house's front). */
uint8_t guide_section(const HouseRow& r) {
    return r.row == 218 ? 7 : r.row == 206 ? 5 : 0;
}

/* The row's served script: a trampoline per stock section, the guide's menu in place of his. */
std::vector<uint8_t> row_script(const HouseRow& r) {
    std::vector<uint16_t> ids;
    std::vector<Body> bodies;
    const uint8_t guide = guide_section(r);
    for (uint32_t i = 0; i < r.n; ++i) {
        ids.push_back(r.sections[i]);
        if (guide && r.sections[i] == guide) {
            bodies.push_back(guide_menu(r.stock, guide));
        } else {
            Body t;
            t.jump_file(r.stock, r.sections[i]);
            bodies.push_back(t);
        }
    }
    return script(ids, bodies);
}

/* Script 240, section 0: the advice, for the guide of the row that asked (his scriptId is the speaker). */
std::vector<uint8_t> advice_script() {
    const uint16_t row_script_id = psx_mod_read_half(CURRENT_SCRIPT_ID);
    uint8_t owner = 0xFF;
    for (const HouseRow& r : k_rows)
        if (r.served == row_script_id) owner = guide_section(r);
    Body s;
    s.add({0x1B, owner});
    s.add(text({"I'm still learning about", "your partner. Ask me again", "another time!"}));
    s.end();
    return script({0}, {s});
}

void serve(struct CPUState* cpu, uint16_t id, const std::vector<uint8_t>& b) {
    const uint32_t dst = psx_mod_read_word(MAP_SCRIPT_PTR);
    for (uint32_t o = 0; o < b.size() && o < SCRIPT_BUFFER_SIZE; ++o) psx_mod_write_byte(dst + o, b[o]);
    psx_mod_write_half(ACTIVE_MAP_SCRIPT, id);
    cpu->gpr[2] = dst;
}

int house_get_script(struct CPUState* cpu, uint32_t) try {
    const uint16_t id = (uint16_t)cpu->gpr[4];
    if (id == ADVICE) {  /* rebuilt every time, even when active: the partner may have changed */
        serve(cpu, id, advice_script());
        return 1;
    }
    for (const HouseRow& r : k_rows) {
        if (r.served != id) continue;
        if (id == psx_mod_read_half(ACTIVE_MAP_SCRIPT)) return 0;  /* the stock body returns the buffer */
        serve(cpu, id, row_script(r));
        return 1;
    }
    return 0;
} catch (...) {
    return 0;
}
}  // namespace

PSX_MOD_CONSTRUCTOR(dw_house_register) {
    psx_mod_register_function_filter_plugin("dw.house", GET_SCRIPT, house_get_script);
}
