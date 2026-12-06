/* Jijimon's house: the guide and Biyomon (Part 5; docs/superpowers/specs/2026-12-01-house-guide-transport-design.md,
 * docs/INTERNALS.md "Part 5").
 *
 * The dw.house package patches each house row's MAPHEAD `FB` operand (tools/gen_house.py) to a script id served here:
 * 237 (row 218, the small house), 238 (row 205, the grown house's front), 239 (row 206, its back). Each is a
 * trampoline script: for every section of the row's stock script, a body `JUMP_TO_FILE <stock script> <section>`, so
 * a talk, a step cell, an arrival or a loss continuation runs the stock section unchanged (the jump loads the stock
 * script over the one buffer; the next callScriptSection reloads ours). getScript (script_interp.c:647-668) is
 * filtered here as dw_newmaps.c filtered it until Part 8: an id already active is the buffer's (decline), else the script is written
 * into the buffer MAP_SCRIPT_PTR names and made active.
 *
 * The guide: in 237 and 239 the Botamon record's talk section (scriptId 7 in the small house, 5 in the back room) is
 * the guide's menu instead of a trampoline: "How will my partner evolve?" jumps to script 240, built here at every
 * load; "Any tips?" jumps to the stock section (his own talk); "Bye." ends. Emulation thread. */
#include "cpu_state.h"
#include "dw_evolution.h"
#include "mod_plugins.h"

#include <cstdint>
#include <cstdio>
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
constexpr uint32_t CURRENT_SCREEN_ID = 0x80134FFEu;  /* u16: the row, set by its FB op */
constexpr uint32_t MAP_DIGIMON_TABLE = 0x8013CB50u;  /* MapDigimonEntity[8], 0xC4 B (src/main/overworld.c:20-43) */
constexpr uint32_t NPC_ENTITIES = 0x80155828u;       /* NPCEntity[8], 0x68 B (include/dw/entity.h:121-131) */
constexpr uint8_t BIYOMON = 163, BIYOMON_SECTION = 9; /* the NPC Biyomon; her talk's section, her scriptId */

/* Biyomon's place in the rows she stands in: the record slot (free in the stock file), her position and turn. */
struct BiyomonAt {
    uint16_t row, served;
    uint8_t slot;
    int16_t x, y, z, rot_y;
};
const BiyomonAt k_biyomon[] = {
    {218, 237, 4, 850, 0, 150, 400},  /* the small house (ROOM08), where 1.5 put her */
    {205, 238, 3, 260, 0, 380, 0},    /* the grown house's front room (ROOM10) */
};
const BiyomonAt* biyomon_here(uint16_t served) {
    for (const BiyomonAt& b : k_biyomon)
        if (b.served == served) return &b;
    return nullptr;
}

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
 * and . , ! ? : ; ' - + =); anything else is a question mark. The font has no slash: write "of". */
std::vector<uint8_t> sjis(const std::string& t) {
    std::vector<uint8_t> b;
    char prev = 0;
    for (const char c : t) {
        if (c == ' ' && (prev == '.' || prev == ':' || prev == '!' || prev == '?' || prev == ',' || prev == ';' ||
                         prev == '\''))
            b.push_back(0x81), b.push_back(0x40);
        prev = c;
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

/* IF trigger t clear: jump to label l (docs/GAME.md 4.5: condition 01 tests clear, 10 jumps if true). */
void if_clear(Body& s, uint16_t trigger, int l) {
    s.add({0x19, 0, 0x01, 0}), put16(s.b, trigger), s.add({0x10, 0}), s.ref(l), s.add({0x19, 0});
}

/* Biyomon's talk (scriptId 9): Birdramon's flights once he has joined the city (trigger 221: his recruit flag, 200 +
 * species 21), at his prices, through his routine 10 with pstat 254 = 9 so the flight's goodbye (MAPHEAD 0x4E3,
 * repointed by dw.house) is hers; Whamon's two trips once he has (224), his own WARP_TOs (script 162 section 0x37). */
Body biyomon_talk() {
    Body s;
    const int fly = s.mark(), sail = s.mark(), bye = s.mark(), nofly = s.mark(), nosail = s.mark(), factorial = s.mark(),
              beach = s.mark();
    s.add({0x1B, BIYOMON_SECTION});
    s.add(text({"Hi! I'm Biyomon. I can't carry", "you like Birdramon yet, but I", "know every route he flies!"}));
    s.add({0x10, 3}), s.ref(fly), s.ref(sail), s.ref(bye);
    s.add(text({"Fly like Birdramon", "Sail like Whamon", "Never mind."})), s.add({0x12, 0, 0x16, 0}), s.ref(bye);
    s.at(fly), if_clear(s, 221, nofly);
    s.add({0x1E, 0, 0xFE, BIYOMON_SECTION, 0x64, 10});              /* SET_PSTAT 254 9, CALL_ROUTINE 10 */
    s.end();
    s.at(nofly), s.add(text({"Birdramon hasn't shown me his", "routes yet. Ask me again once", "he lives in File City!"})), s.end();
    s.at(sail), if_clear(s, 224, nosail);
    s.add(text({"Where to? Factorial Town, or", "the Secret Beach Cave?"}));
    s.add({0x10, 3}), s.ref(factorial), s.ref(beach), s.ref(bye);
    s.add(text({"Factorial Town", "Secret Beach Cave", "Never mind."})), s.add({0x12, 0, 0x16, 0}), s.ref(bye);
    s.at(factorial), s.add({0x4B, 152, 1, 255}), s.end();            /* WARP_TO 152 1 255 */
    s.at(beach), s.add({0x4B, 142, 2, 61}), s.end();                 /* WARP_TO 142 2 61 */
    s.at(nosail), s.add(text({"Whamon hasn't come to File City", "yet. Once he does, I'll know", "the way by sea too!"})), s.end();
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

/* The row's served script: a trampoline per stock section, the guide's menu in place of his; where Biyomon stands,
 * the arrival (FE) places her first (her record is written at the map's load, dw_house_map_loaded). */
std::vector<uint8_t> row_script(const HouseRow& r) {
    std::vector<uint16_t> ids;
    std::vector<Body> bodies;
    const uint8_t guide = guide_section(r);
    const BiyomonAt* biyo = biyomon_here(r.served);
    if (biyo) ids.push_back(BIYOMON_SECTION), bodies.push_back(biyomon_talk());  /* not a stock section id here */
    for (uint32_t i = 0; i < r.n; ++i) {
        ids.push_back(r.sections[i]);
        if (guide && r.sections[i] == guide) {
            bodies.push_back(guide_menu(r.stock, guide));
        } else if (biyo && r.sections[i] == 0xFE) {  /* LOAD_DIGIMON, SET_DIGIMON species slot autotalk (GAME.md 4.6) */
            Body t;
            t.add({0x46, BIYOMON, 0x47, BIYOMON, biyo->slot, 0});
            t.jump_file(r.stock, 0xFE);
            bodies.push_back(t);
        } else {
            Body t;
            t.jump_file(r.stock, r.sections[i]);
            bodies.push_back(t);
        }
    }
    return script(ids, bodies);
}

/* A glyph's advance in pixels (docs/GAME.md 4.9); a space takes the previous glyph's. */
int glyph_width(char c, int prev) {
    if (c == ' ') return prev;
    if (c >= 'A' && c <= 'Z') return 12;
    if (c == 'f' || c == 'j') return 6;
    if (c == 'i' || c == 'l') return 4;
    if ((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9') || c == '?') return 8;
    if (c == '.' || c == ',' || c == '!' || c == ':' || c == ';' || c == '\'') return 5;
    return 12;  /* - + = and the '?' a missing glyph draws as are wider; be safe */
}

int text_width(const std::string& t) {  /* as sjis() writes it: a space after . : ! ? , ; ' is doubled */
    int w = 0, prev = 8;
    char last = 0;
    for (const char c : t) {
        const int g = glyph_width(c, prev);
        w += (c == ' ' && (last == '.' || last == ':' || last == '!' || last == '?' || last == ',' || last == ';' ||
                           last == '\'')) ? 2 * g : g;
        if (c != ' ') prev = g;
        last = c;
    }
    return w;
}

constexpr int ROW_PX = 236;  /* a glyph starting at x >= 244 is not drawn; a little margin */

/* Paragraphs word-wrapped into rows of at most ROW_PX; each paragraph starts a row. */
std::vector<std::string> wrap(const std::vector<std::string>& paragraphs) {
    std::vector<std::string> rows;
    for (const std::string& p : paragraphs) {
        std::string row;
        size_t i = 0;
        while (i < p.size()) {
            size_t j = p.find(' ', i);
            if (j == std::string::npos) j = p.size();
            const std::string word = p.substr(i, j - i);
            const std::string next = row.empty() ? word : row + " " + word;
            if (!row.empty() && text_width(next) > ROW_PX) {
                rows.push_back(row);
                row = word;
            } else {
                row = next;
            }
            i = j + 1;
        }
        if (!row.empty()) rows.push_back(row);
    }
    return rows;
}

/* Rows as text boxes of three (each its own 1A: one press per box). */
void boxes(Body& s, const std::vector<std::string>& rows) {
    for (size_t i = 0; i < rows.size(); i += 3)
        s.add(text(std::vector<std::string>(rows.begin() + (long)i, rows.begin() + (long)std::min(rows.size(), i + 3))));
}

std::string printable(const char* name) {  /* names in the game's ASCII; anything else reads as '?' */
    std::string out;
    for (const char* c = name; *c; ++c) out += (*c >= 32 && *c < 127) ? *c : '?';
    return out.empty() ? std::string("?") : out;
}

const char* level_word(int lv) {
    static const char* const w[] = {"a Digimon", "a Fresh Digimon", "an In-Training Digimon", "a Rookie",
                                    "a Champion", "an Ultimate"};
    return (lv >= 1 && lv <= 5) ? w[lv] : w[0];
}

/* The evolution guide's rule for hidden Digimon (dw_evoguide.c hide_hidden): a hidden target is left out, a hidden pick
 * becomes none, a hidden "from" is unnamed; a hidden partner has no advice. */
bool g_pick_hidden;  /* the chooser's pick right now is a hidden Digimon: it would evolve, into one not named */
bool hide_hidden(DwEvoModel& m) {
    g_pick_hidden = false;
    if (dw_content_hidden_species((uint32_t)m.partner)) return false;
    int k = 0;
    for (int i = 0; i < m.n; ++i) {
        DwEvoCandidate c = m.c[i];
        if (dw_content_hidden_species((uint32_t)(int32_t)c.target)) {
            if (c.target == m.pick) m.pick = -1, m.pick_name[0] = 0, g_pick_hidden = true;
            continue;
        }
        if (c.req[DW_REQ_FROM] >= 0 && dw_content_hidden_species((uint32_t)(int32_t)c.req[DW_REQ_FROM]))
            c.from_name[0] = 0;
        m.c[k++] = c;
    }
    m.n = k;
    return true;
}

/* One target's advice (the groups the chooser scores; docs/GAME.md 8.9): paragraphs. */
std::vector<std::string> target_advice(const DwEvoModel& m, const DwEvoCandidate& c) {
    static const char* const stat[6] = {"HP", "MP", "Off", "Def", "Spd", "Brn"};
    static const int scale[6] = {10, 10, 1, 1, 1, 1};  /* the chooser sees HP and MP over ten */
    char b[160];
    std::vector<std::string> p;
    std::snprintf(b, sizeof b, "%s: %d of 4 met.%s", printable(c.name).c_str(), c.points,
                  c.qualifies ? " It qualifies!" : "");
    p.push_back(b);
    if (c.level == 3) {  /* a Rookie target: the partner's highest stat must be one it wants */
        std::string want;
        for (int i = 0; i < 6; ++i)
            if (c.req[DW_REQ_HP + i] == 1) want += (want.empty() ? "" : " or ") + std::string(stat[i]);
        std::snprintf(b, sizeof b, "Top stat %s: %s. Yours is %s.", c.stats_met ? "met" : "not yet",
                      want.empty() ? "none" : want.c_str(), c.highest >= 0 && c.highest < 6 ? stat[(int)c.highest] : "?");
        p.push_back(b);
    } else {
        std::string need;
        for (int i = 0; i < 6; ++i) {
            if (c.req[DW_REQ_HP + i] == -1) continue;
            std::snprintf(b, sizeof b, "%s %d of %d", stat[i], m.stats[i] * scale[i], c.req[DW_REQ_HP + i] * scale[i]);
            need += (need.empty() ? "" : ", ") + std::string(b);
        }
        p.push_back(std::string(c.stats_met ? "Stats met: " : "Stats not yet: ") + (need.empty() ? "none" : need));
    }
    std::snprintf(b, sizeof b, "Care mistakes %d, %s %d: %s.", m.care, (c.flags & 0x10) ? "at most" : "at least",
                  c.req[DW_REQ_CARE], c.care_met ? "met" : "not yet");
    p.push_back(b);
    std::snprintf(b, sizeof b, "Weight %d, %d to %d: %s.", m.weight, c.req[DW_REQ_WEIGHT] - 5,
                  c.req[DW_REQ_WEIGHT] + 5, c.weight_met ? "met" : "not yet");
    p.push_back(b);
    if (c.bonus_present) {
        std::string one;
        auto add = [&](const std::string& t) { one += (one.empty() ? "" : ", or ") + t; };
        if (c.bonus_present & DW_BONUS_FROM)
            add(std::string("from ") + (c.from_name[0] ? printable(c.from_name) : std::string("?")));
        if (c.bonus_present & DW_BONUS_DISC) std::snprintf(b, sizeof b, "discipline %d of %d", m.discipline, c.req[DW_REQ_DISC]), add(b);
        if (c.bonus_present & DW_BONUS_HAPPY) std::snprintf(b, sizeof b, "happiness %d of %d", m.happiness, c.req[DW_REQ_HAPPY]), add(b);
        if (c.bonus_present & DW_BONUS_BATTLES)
            std::snprintf(b, sizeof b, "battles %d, %s %d", m.battles, (c.flags & 1) ? "at most" : "at least",
                          c.req[DW_REQ_BATTLES]), add(b);
        if (c.bonus_present & DW_BONUS_TECHS) std::snprintf(b, sizeof b, "techniques %d of %d", m.techs, c.req[DW_REQ_TECHS]), add(b);
        p.push_back(std::string(c.bonus_met ? "Bonus met: " : "Bonus not yet, one of: ") + one + ".");
    }
    return p;
}

/* Script 240, section 0: the advice for the partner right now, as the guide of the row that asked (his scriptId is
 * the speaker). Built from dw_evo_model, the chooser the game runs (dw_evolution.c), so it says what the game does. */
std::vector<uint8_t> advice_script() {
    const uint16_t row_script_id = psx_mod_read_half(CURRENT_SCRIPT_ID);
    uint8_t owner = 0xFF;
    for (const HouseRow& r : k_rows)
        if (r.served == row_script_id) owner = guide_section(r);
    Body s;
    s.add({0x1B, owner});
    static DwEvoModel m;  /* large; the emulation thread is the only caller */
    std::memset(&m, 0, sizeof m);
    char b[160];
    if (!dw_evo_model(&m) || !m.ok || !hide_hidden(m)) {
        boxes(s, wrap({"Hmm, I can't tell how your partner will evolve. Ask me another time!"}));
        s.end();
        return script({0}, {s});
    }
    const std::string name = printable(m.name);
    if (!m.threshold) {
        std::snprintf(b, sizeof b, "Your %s is %s. It won't evolve any further. Take good care of it!",
                      name.c_str(), level_word(m.level));
        boxes(s, wrap({b}));
        s.end();
        return script({0}, {s});
    }
    std::snprintf(b, sizeof b, "Your %s is %s.", name.c_str(), level_word(m.level));
    std::vector<std::string> intro = {b};
    if (!m.n) {
        intro.push_back("I know of nothing it can evolve into.");
    } else if (m.level == 1) {
        std::snprintf(b, sizeof b, "It needs nothing but time: it will become %s.",
                      m.pick >= 0 || m.pick < -1 ? printable(m.pick_name).c_str() : "something new");
        intro.push_back(b);
    } else {
        std::snprintf(b, sizeof b, "It can evolve into %d Digimon.", m.n);
        intro.push_back(b);
        intro.push_back("Each needs 3 of these 4: the stats, care mistakes, weight and a bonus.");
    }
    boxes(s, wrap(intro));
    if (m.level != 1) {
        for (int i = 0; i < m.n; ++i) {
            if (s.b.size() > SCRIPT_BUFFER_SIZE - 0x600) {  /* room for the closing box and the end */
                boxes(s, wrap({"There are more, but that's all I can say for now."}));
                break;
            }
            boxes(s, wrap(target_advice(m, m.c[i])));
        }
    }
    std::vector<std::string> close;
    if (m.timer >= m.threshold)
        close.push_back("It is old enough to evolve now.");
    else
        std::snprintf(b, sizeof b, "It can evolve after %d hours; it has had %d.", m.threshold, m.timer),
            close.push_back(b);
    if (m.pick == -1 && g_pick_hidden)
        close.push_back("Right now, it would become something new.");
    else if (m.pick == -1)
        close.push_back("Right now, it would not evolve.");
    else
        std::snprintf(b, sizeof b, "Right now, it would become %s.", printable(m.pick_name).c_str()), close.push_back(b);
    boxes(s, wrap(close));
    s.end();
    return script({0}, {s});
}

/* Fail closed (as dw_newmaps.c did): a script whose only section 0 is END, nothing cached, so the stock body never reads
 * DG.SCN's table past 222 for one of our ids (GAME.md 4.1) and a jump to section 0 ends quietly. */
void serve_empty(struct CPUState* cpu) {
    static const uint8_t k_empty[] = {0x08, 0, 0, 0, 0x08, 0, 0xFF, 0xFF, 0xFF, 0};  /* first body 8, {0, 8}, end, END */
    const uint32_t dst = psx_mod_read_word(MAP_SCRIPT_PTR);
    for (uint32_t o = 0; o < sizeof k_empty; ++o) psx_mod_write_byte(dst + o, k_empty[o]);
    psx_mod_write_half(ACTIVE_MAP_SCRIPT, 0xFFFF);
    cpu->gpr[2] = dst;
}

void serve(struct CPUState* cpu, uint16_t id, const std::vector<uint8_t>& b) {
    if (b.size() > SCRIPT_BUFFER_SIZE) return serve_empty(cpu);  /* never run a script cut short of its END */
    const uint32_t dst = psx_mod_read_word(MAP_SCRIPT_PTR);
    for (uint32_t o = 0; o < b.size(); ++o) psx_mod_write_byte(dst + o, b[o]);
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
    const uint16_t id = (uint16_t)cpu->gpr[4];
    bool ours = id == ADVICE;
    for (const HouseRow& r : k_rows) ours = ours || r.served == id;
    if (!ours) return 0;
    serve_empty(cpu);
    return 1;
}
}  // namespace

/* At every map load (dw_content.cpp's loadMapCollisionData override, after loadMapDigimon and before the row's setup
 * ops): in a row where Biyomon stands, with its served script bound, her record is written whole into her slot, the
 * fields loadMapDigimon (src/main/overworld.c:1025-1084) fills from a file record: the stock NPC defaults with her
 * species, place, turn and scriptId. clearMapDigimon (:1158-1180) resets every slot's type (-1) and path first; the
 * rest of a slot past the file's count is as the room before left it. */
void dw_house_map_loaded() {
    const BiyomonAt* b = biyomon_here(psx_mod_read_half(CURRENT_SCRIPT_ID));
    if (!b || psx_mod_read_half(CURRENT_SCREEN_ID) != b->row) return;
    const uint32_t m = MAP_DIGIMON_TABLE + 0xC4u * b->slot, n = NPC_ENTITIES + 0x68u * b->slot;
    for (uint32_t o = 0; o < 0xC4; o += 4) psx_mod_write_word(m + o, 0);
    psx_mod_write_half(m + 0, BIYOMON);                            /* typeId */
    psx_mod_write_word(m + 4, 10);  /* path.waypoints[0] (10, 0, 0): for AI step 0 the frames to wait, as every stock
                                       house record (tickWaypointWait compares the wait timer with its x) */
    for (uint32_t k = 0; k < 8; ++k) psx_mod_write_half(m + 132 + 2 * k, k ? 0xFFFFu : 0u);  /* aiSections 0, -1.. */
    const int16_t place[7] = {b->x, b->y, b->z, 0, b->rot_y, 0, 1000};  /* pos, rot, trackingRange */
    for (uint32_t k = 0; k < 7; ++k) psx_mod_write_half(m + 168 + 2 * k, (uint16_t)place[k]);
    psx_mod_write_byte(m + 188, 1);                                /* followMode, as the stock house NPCs */
    const int16_t stats[8] = {50, 50, 50, 50};                     /* off, def, speed, brain at +0x38 */
    for (uint32_t k = 0; k < 4; ++k) psx_mod_write_half(n + 0x38 + 2 * k, (uint16_t)stats[k]);
    const uint8_t prio[4] = {50, 30, 20, 0}, moves[4] = {46, 51, 53, 255};
    for (uint32_t k = 0; k < 4; ++k) psx_mod_write_byte(n + 0x40 + k, prio[k]), psx_mod_write_byte(n + 0x44 + k, moves[k]);
    for (uint32_t k = 0; k < 4; ++k) psx_mod_write_half(n + 0x48 + 2 * k, 500);  /* hp, mp, currentHP, currentMP */
    psx_mod_write_half(n + 0x56, 1);                               /* chargeMode */
    psx_mod_write_half(n + 0x58, 2718), psx_mod_write_half(n + 0x5A, 0), psx_mod_write_half(n + 0x5C, 202);  /* flee */
    psx_mod_write_half(n + 0x60, 100);                             /* bits */
    psx_mod_write_byte(n + 0x62, 1);                               /* unk1 */
    psx_mod_write_byte(n + 0x64, 0);                               /* unk2 */
    psx_mod_write_byte(n + 0x65, BIYOMON_SECTION);                 /* scriptId */
}

PSX_MOD_CONSTRUCTOR(dw_house_register) {
    psx_mod_register_function_filter_plugin("dw.house", GET_SCRIPT, house_get_script);
}
