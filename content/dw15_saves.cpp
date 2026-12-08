/* The 1.5 save converter: dw15_saves.h. */
#include "dw15_saves.h"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <set>
#include <sstream>

namespace {
namespace fs = std::filesystem;

constexpr uint32_t BLOCK = 0x2000, FRAME = 0x80, PAYLOAD = 0xF00;
constexpr uint32_t COPY[2] = {0x200, 0x1100};      /* the two payload copies in a save's block */
constexpr uint32_t TITLE_SLOT = 4 + 8;             /* the title's slot label (main_menu.c:3611) */
/* SAVEGAME_ID_LABEL (USA, main_menu.c:1126-1143): the game's _strncpy copies a label's characters, no padding. */
const char* const LABELS[16] = {" 0", " 1", " 2", " 3", " 4", " 5", " 6", " 7 ", " 8 ", " 9", "10", "11",
                                "12", "13", "14", "15"};
constexpr uint32_t P_TYPE = 0x1B8, P_LEARNED = 0x1BC, P_MOVES = 0x27C, P_TRIGGERS = 0x385, P_PSTAT4 = 0x3ED,
                   P_PSTAT5 = 0x3EE, P_TYPES = 0x40C, P_AMOUNTS = 0x42A, P_NAMES = 0x448, P_SIZE = 0x466,
                   P_SPARE = 0x4E1, P_CHECKSUM = 0x4FC, P_REGS = 0x500, R_ID = 0x1C, R_SIZE = 0x40, N_REGS = 40;
constexpr int GEM = 127, VEEMON_RAISED = 724, BANK15 = 0x296, BANK = 0x2CD, ROSTER_FIRST = 63, ROSTER_LAST = 113;
constexpr int LEARNED_FIRST = 58, LEARNED_LAST = 113, AGUMON = 3;
const char NAME[] = "BASLUS-01032DMR";

uint32_t u32(const uint8_t* p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
void put32(uint8_t* p, uint32_t v) {
    for (int i = 0; i < 4; ++i) p[i] = (uint8_t)(v >> 8 * i);
}
std::string hex8(uint32_t v) {
    char b[16];
    std::snprintf(b, sizeof b, "%08x", (unsigned)v);
    return b;
}
uint8_t frame_xor(const uint8_t* f) {
    uint8_t x = 0;
    for (int i = 0; i < 0x7F; ++i) x ^= f[i];
    return x;
}
bool formatted(const std::vector<uint8_t>& c) { return c.size() == DW15_CARD_BYTES && c[0] == 'M' && c[1] == 'C'; }

/* The save slot a directory frame (1-15) names, or -1: an in-use first block (0x51) named BASLUS-01032DMR<hex>. */
int slot_of_frame(const std::vector<uint8_t>& c, int n) {
    const uint8_t* f = &c[FRAME * n];
    if (u32(f) != 0x51 || std::memcmp(f + 0x0A, NAME, sizeof NAME - 1)) return -1;
    const char d = (char)f[0x0A + sizeof NAME - 1];
    if (f[0x0A + sizeof NAME]) return -1;
    const int s = d >= '0' && d <= '9' ? d - '0' : d >= 'A' && d <= 'E' ? d - 'A' + 10 : -1;
    return s;
}

/* The payload copy the game takes (main_menu.c:3757-3776): copy 0 when its checksum is right, else copy 1; null when
 * neither is. */
const uint8_t* taken(const std::vector<uint8_t>& c, int n) {
    for (uint32_t at : COPY) {
        const uint8_t* p = &c[BLOCK * n + at];
        if (content_payload_checksum(p) == u32(p + P_CHECKSUM)) return p;
    }
    return nullptr;
}

bool bit(const uint8_t* p, int t) { return p[P_TRIGGERS + t / 8] >> (t % 8) & 1; }
void set_bit(uint8_t* p, int t, bool on) {
    uint8_t& b = p[P_TRIGGERS + t / 8];
    b = on ? (uint8_t)(b | 1 << (t % 8)) : (uint8_t)(b & ~(1 << (t % 8)));
}

/* ---- move slots (dw_roster_saves.c remap_moves_at: a slot is 0x2E + an index into the species' move list) ------ */
bool finisher(uint8_t m) { return m >= 0x3A && m < 0x71; }
uint8_t move_at(const uint8_t* list, uint8_t slot) {
    return list && slot >= 0x2E && slot < 0x2E + 16 ? list[slot - 0x2E] : 0xFF;
}
uint8_t slot_for(const uint8_t* list, uint8_t m) {
    if (m == 0xFF) return 0xFF;
    for (uint8_t i = 0; i < 16; ++i)
        if (list[i] == m) return 0x2E + i;
    return 0xFF;
}
/* Three equipped slots at `at` from from's list into to's (from null: none carries over); with fin_too the finisher
 * slot at at+3 too. A set with nothing in common gets to's first move, the finisher to's last finisher.
 * ponytail: EVL's fresh move is the lowest-power move of the species' first special group (dw_roster_saves.c
 * fresh_move); the first listed move is as valid a slot, and the record restores the true ones at a load. */
void remap(uint8_t* at, const uint8_t* from, const uint8_t* to, bool fin_too) {
    uint8_t out[4] = {0xFF, 0xFF, 0xFF, 0xFF}, n = 0;
    for (int i = 0; i < 3; ++i) {
        const uint8_t s = slot_for(to, move_at(from, at[i]));
        if (s != 0xFF) out[n++] = s;
    }
    if (!n)
        for (uint8_t i = 0; i < 16 && out[0] == 0xFF; ++i)
            if (to[i] != 0xFF && !finisher(to[i])) out[0] = 0x2E + i;
    if (fin_too) {
        const uint8_t f = slot_for(to, move_at(from, at[3]));
        out[3] = f != 0xFF && finisher(to[f - 0x2E]) ? f : 0xFF;
        for (int i = 15; i >= 0 && out[3] == 0xFF; --i)
            if (to[i] != 0xFF && finisher(to[i])) out[3] = (uint8_t)(0x2E + i);
    }
    std::memcpy(at, out, fin_too ? 4 : 3);
}

/* roster-15's 'RS' block hash (dw_roster_saves.c payload_hash): the payload but the spare block, the checksum and
 * what the save remap rewrites (content_saves.cpp). */
uint32_t rs_hash(const uint8_t* p) {
    uint32_t h = 2166136261u;
    for (uint32_t o = 0; o < PAYLOAD; ++o)
        if (!((o >= 0x04 && o < 0x1B4) || (o >= 0x49A && o < 0x49E) || (o >= 0x4DA && o < 0x500)))
            h = (h ^ p[o]) * 16777619u;
    return h;
}

struct Converted {
    std::vector<uint8_t> p;
    RecordEntry e;
    int gems = 0;
    std::vector<std::string> lines;
};

/* n Glimpup Gems as items lines at a bag slot, 99 a line (the record's count). */
void add_gems(std::vector<std::string>* items, const std::string& pack_id, int slot, int n) {
    for (; n > 0; n -= 99)
        items->push_back(std::to_string(slot) + " " + pack_id + ":item/glimpup_gem " + std::to_string(std::min(n, 99)));
}

/* One 1.5 payload as the stock game with the 1.5 Digimon pack would have saved it; gem: the Gems as items lines. The
 * payload's bytes are the same either way (the hand-back converts a save again to confirm it). */
Converted convert_payload(const uint8_t* src, const Dw15Ids& ids, const std::vector<std::vector<uint8_t>>& stock,
                          const std::string& pack, bool gem) {
    Converted c;
    c.p.assign(src, src + PAYLOAD);
    uint8_t* p = c.p.data();
    const std::string pack_id = pack.substr(0, pack.find(' '));
    const auto key_of = [&](const Dw15Species& s) { return pack_id + ":digimon/" + s.key; };
    /* A 1.5 species at a place: its key and stand-in, or (one the pack does not convert) Agumon and no key. */
    const auto place = [&](int v, const char* what, RecordPlace* out) -> int {
        const auto it = ids.find(v);
        if (it == ids.end()) {
            if (v != 114 && (v < 180 || v == 0xFF)) return -1;  /* stock (1.5's 114 is Veemon, in ids), or none */
            c.lines.push_back(std::string(what) + ": 1.5 species " + std::to_string(v) +
                              " has no Digimon in the pack: it comes over as Agumon");
            return AGUMON;
        }
        out->key = key_of(it->second);
        out->stand_in = dw15_stand_in(it->second.level);
        c.lines.push_back(std::string(what) + ": " + out->key + " (the card holds the stock stand-in " +
                          std::to_string(out->stand_in) + ")");
        return out->stand_in;
    };
    const auto list_of = [&](int v) { const auto it = ids.find(v); return it == ids.end() ? nullptr : it->second.moves.data(); };

    std::set<std::string> raised;
    const int type = (int)u32(p + P_TYPE);
    if (const int s = place(type, "partner", &c.e.partner); s >= 0) {
        for (int i = 0; i < 4; ++i) c.e.partner.moves.push_back(p[P_MOVES + i]);
        remap(p + P_MOVES, list_of(type), stock.at(s).data(), true);
        put32(p + P_TYPE, (uint32_t)s);
        if (!c.e.partner.key.empty()) raised.insert(ids.at(type).key);
    }
    for (const uint32_t at : {P_PSTAT4, P_PSTAT5}) {
        RecordPlace& pl = at == P_PSTAT4 ? c.e.pstat4 : c.e.pstat5;
        const int s = place(p[at], at == P_PSTAT4 ? "pstat 4 (the tournament entry)" : "pstat 5 (Sukamon's cure)", &pl);
        if (s >= 0) p[at] = (uint8_t)s;
    }
    for (uint32_t i = 0; i < N_REGS; ++i) {
        uint8_t* r = p + P_REGS + i * R_SIZE;
        RecordReg g;
        g.index = (int)i;
        const int id = r[R_ID];
        const int s = place(id, ("registration " + std::to_string(i + 1)).c_str(), &g.p);
        if (s < 0) continue;
        for (int k = 1; k <= 3; ++k) g.p.moves.push_back(r[R_ID + k]);
        remap(r + R_ID + 1, list_of(id), stock.at(s).data(), false);
        r[R_ID] = (uint8_t)s;
        g.hash = content_fnv(r, 0x20);
        if (!g.p.key.empty()) c.e.regs.push_back(g);
    }
    int forgot = 0;
    for (int b = LEARNED_FIRST; b <= LEARNED_LAST; ++b) {
        uint8_t& x = p[P_LEARNED + b / 8];
        forgot += x >> (b % 8) & 1;
        x &= (uint8_t)~(1 << (b % 8));
    }
    if (forgot)
        c.lines.push_back(std::to_string(forgot) + " of 1.5's new techniques forgotten: the stock game has no such "
                          "moves");
    for (uint32_t i = 0; i < 30 && i < p[P_SIZE]; ++i) {  /* removeItem (item.c:2616) */
        if (p[P_TYPES + i] != GEM) continue;
        c.gems += p[P_AMOUNTS + i];
        if (gem) add_gems(&c.e.items, pack_id, (int)i, p[P_AMOUNTS + i]);
        p[P_AMOUNTS + i] = 0;
        p[P_TYPES + i] = p[P_NAMES + i] = 0xFF;
    }
    if (c.gems && gem)
        c.lines.push_back(std::to_string(c.gems) + " Glimpup Gems handed back as " + pack_id + ":item/glimpup_gem (item "
                          "127 is another item in the stock game)");
    else if (c.gems)
        c.lines.push_back(std::to_string(c.gems) + " Glimpup Gems taken from the bag (item 127 is another item in the "
                          "stock game); they are kept in converted.toml, to come back when the pack has its Glimpup "
                          "Gem item");
    /* Raised: the snapshot first, since the roster bank moves onto bits it also clears (725-767). */
    std::vector<int> bank;
    for (int s = ROSTER_FIRST; s <= ROSTER_LAST; ++s)
        if (bit(src, BANK15 + s)) bank.push_back(s);
    if (bit(src, VEEMON_RAISED)) {
        const auto v = ids.find(114);
        if (v != ids.end()) raised.insert(v->second.key);
    }
    for (int t = VEEMON_RAISED; t <= BANK15 + ROSTER_LAST; ++t) set_bit(p, t, false);
    std::string moved;
    for (int s : bank) set_bit(p, BANK + s - ROSTER_FIRST, true), moved += " " + std::to_string(s);
    if (!moved.empty()) c.lines.push_back("roster species raised, moved to the stock roster's bank:" + moved);
    if (!raised.empty()) {
        std::string r = pack_id, names;
        for (const std::string& k : raised) r += " " + k, names += " " + k;
        c.e.raised.push_back(r);
        c.lines.push_back("raised:" + names);
    }
    /* Only a block that was current on 1.5 (its hash matches the 1.5 payload): a stale one (saved again without the
     * roster since) is what dw_roster_saves.c ignores, and hashing it again would bring back an older partner. */
    const bool rs = p[P_SPARE] == 'R' && p[P_SPARE + 1] == 'S' && p[P_SPARE + 2] == 2;
    if (rs && u32(src + P_SPARE + 3) != rs_hash(src)) {
        c.lines.push_back("an old roster partner block, already out of date on 1.5: left as it is");
    } else if (rs) {
        put32(p + P_SPARE + 3, rs_hash(p));
        c.lines.push_back("the roster partner (species " + std::to_string(p[P_SPARE + 7]) +
                          ") is kept: the stock game brings it back with the roster on");
    }
    put32(p + P_CHECKSUM, content_payload_checksum(p));
    c.e.checksum = u32(p + P_CHECKSUM);
    c.e.payload = content_payload_hash(p);
    if (!c.e.empty()) c.e.packs.push_back(pack);
    return c;
}

std::string slurp(const fs::path& p, bool* ok) {
    std::ifstream in(p, std::ios::binary);
    std::string s((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    *ok = in.good() || in.eof();
    return s;
}

/* The hand-back (dw15_saves.h) of card number `card_no`'s marks: card is the stock card as it now is, dw15_card the
 * 1.5 card. Sets each mark's handed (and a format-1 mark's converted save); a record that cannot be read or written
 * leaves the marks to be handed back as they were. */
void hand_back(const std::string& head, int card_no, const std::vector<uint8_t>& dw15_card,
               const std::vector<uint8_t>& card, const std::string& record_path, const Dw15Ids& ids,
               const std::vector<std::vector<uint8_t>>& stock_moves, const std::string& pack,
               std::vector<Dw15Mark>* marks, std::vector<std::string>* lines) {
    std::vector<Dw15Mark*> todo;
    for (Dw15Mark& m : *marks)
        if (m.card == card_no && m.gems > m.handed && m.handed >= 0) todo.push_back(&m);
    if (todo.empty()) return;
    /* The conversion's own preconditions: without them convert_payload would throw, or no save would be found and
     * every mark would burn. */
    if (!formatted(dw15_card) || !formatted(card) || stock_moves.size() <= 12 ||
        std::any_of(stock_moves.begin() + 1, stock_moves.begin() + 13, [](const auto& m) { return m.size() != 16; }))
        return;
    std::vector<RecordEntry> entries;
    std::string err, note, why;
    if (record_path.empty() || !content_record_load(record_path, &entries, &err, &note))
        return lines->push_back(head + "Glimpup Gems wait for the next start: the content record " + record_path +
                                " cannot be read (" + (record_path.empty() ? "no card file" : err) + ")");
    if (!note.empty()) lines->push_back(head + note);
    const std::vector<RecordEntry> read = entries;
    const std::string pack_id = pack.substr(0, pack.find(' ')), key = pack_id + ":item/glimpup_gem";
    /* The 1.5 save a mark came from, still on the 1.5 card as it was converted, or nullptr. */
    const auto source = [&](const Dw15Mark& m) -> const uint8_t* {
        for (int n = 1; n <= 15; ++n) {
            const uint8_t* src = slot_of_frame(dw15_card, n) == m.slot ? taken(dw15_card, n) : nullptr;
            if (src && u32(src + P_CHECKSUM) == m.checksum && content_payload_hash(src) == m.payload) return src;
        }
        return nullptr;
    };
    std::vector<std::pair<Dw15Mark*, std::string>> given;
    for (Dw15Mark* m : todo) {
        const std::string at = head + "1.5 slot " + std::to_string(m->slot + 1) + " (stock slot " +
                               std::to_string(m->to_slot + 1) + "): ";
        const std::string no = at + "Glimpup Gems not handed back (" + std::to_string(m->gems - m->handed) + "): ";
        if (const uint8_t* src = m->conv ? nullptr : source(*m)) {  /* format 1: the 1.5 save converted again */
            const Converted c = convert_payload(src, ids, stock_moves, pack, false);
            m->conv_checksum = c.e.checksum, m->conv_payload = c.e.payload, m->conv = true;
        }
        if (!m->conv) {
            lines->push_back(no + "the 1.5 save they came from is no longer on the 1.5 card, so the converted save "
                                  "cannot be confirmed");
            m->handed = -1;
            continue;
        }
        const uint8_t* q = nullptr;
        for (int n = 1; n <= 15 && !q; ++n)
            if (slot_of_frame(card, n) == m->to_slot) q = taken(card, n);
        if (!q || u32(q + P_CHECKSUM) != m->conv_checksum || content_payload_hash(q) != m->conv_payload) {
            lines->push_back(no + "the save in that slot is not the converted one any more (saved over or deleted), "
                                  "and nothing is guessed");
            m->handed = -1;
            continue;
        }
        RecordEntry e;
        bool from_bak = false;
        std::string bak_err;
        if (!content_record_lookup(record_path, entries, m->to_slot, m->conv_checksum, m->conv_payload, &e, &from_bak,
                                   &bak_err)) {
            if (!bak_err.empty()) {
                lines->push_back(at + "Glimpup Gems wait for the next start: the record's backup cannot be searched (" +
                                 bak_err + ")");
                continue;
            }
            /* No entry: the conversion's own, from the 1.5 save converted again (keyless for an Agumon with Gems,
             * for which Part 6 wrote none), only when that gives the card's save (checksum and hash): a pack changed
             * since (ids, stand-ins, move lists) would name keys the save does not hold. Else, or with that save
             * gone, its keys are lost, but never the Gems: an entry of the Gems alone, said so. */
            const uint8_t* src = source(*m);
            Converted c;
            if (src) c = convert_payload(src, ids, stock_moves, pack, false);
            if (src && c.e.checksum == m->conv_checksum && c.e.payload == m->conv_payload)
                e = c.e;
            else
                lines->push_back(at + "the converted save has no record entry and " +
                                 (src ? "converting its 1.5 save again no longer gives that save (the pack changed "
                                        "since)"
                                      : "the 1.5 save it came from is no longer on the 1.5 card") +
                                 ": any pack keys it held cannot be put back, and the Gems go into an entry of their "
                                 "own");
            e.slot = m->to_slot, e.checksum = m->conv_checksum, e.payload = m->conv_payload, e.packs = {pack};
        }
        int slot = -1;
        for (int i = 0; i < std::min<int>(q[P_SIZE], 30) && slot < 0; ++i)
            if (q[P_TYPES + i] == 0xFF) slot = i;
        /* An entry holding the Gem already: an earlier start wrote it and not the marker. */
        if (std::none_of(e.items.begin(), e.items.end(),
                         [&](const std::string& l) { return l.find(" " + key + " ") != std::string::npos; }))
            add_gems(&e.items, pack_id, slot < 0 ? 0 : slot, m->gems - m->handed);
        entries = content_record_add(entries, e);
        given.push_back({m, at + std::to_string(m->gems - m->handed) + " Glimpup Gems handed back as " + key +
                                (slot < 0 ? "; the bag has no free slot: they come back when it has one" : "")});
    }
    if (!given.empty() && !content_record_save(record_path, entries, &why, &read))
        return lines->push_back(head + "Glimpup Gems wait for the next start: the content record could not be "
                                "written (" + why + ")");
    for (const auto& [m, line] : given) m->handed = m->gems, lines->push_back(line);
}
}  // namespace

int dw15_stand_in(int level) {
    static const int k[5] = {1, 2, 3, 5, 12};
    return level >= 1 && level <= 5 ? k[level - 1] : AGUMON;
}

bool dw15_ids_parse(const std::string& text, Dw15Ids* out, std::string* err) try {
    ContentValue root;
    if (!content_parse_toml(text, &root, err, CONTENT_TOML_MAX_BYTES, CONTENT_TOML_FILE_ITEMS)) return false;
    if (toml::find<int>(root, "format") != 1) return *err = "format is not 1", false;
    Dw15Ids ids;
    for (const auto& v : toml::find<std::vector<std::string>>(root, "species")) {
        std::istringstream in(v);
        int id = -1;
        Dw15Species s;
        in >> id >> s.key >> s.level;
        for (int m, i = 0; i < 16 && in >> m; ++i) s.moves.push_back((uint8_t)m);
        std::string extra;
        if (!in.fail() && in >> extra) s.moves.clear();
        if (id < 0 || id > 255 || s.key.empty() || s.level < 1 || s.level > 5 || s.moves.size() != 16)
            return *err = "a bad species row: \"" + v + "\"", false;
        ids[id] = s;
    }
    *out = ids;
    return true;
} catch (const std::exception& ex) {
    return *err = ex.what(), false;
}

std::string dw15_marks_text(const std::vector<Dw15Mark>& marks) {
    std::string s = "# The Digimon World 1.5 saves already converted (content/dw15_saves.h): \"<card> <slot> <checksum> "
                    "<payload hash> <stock slot> <Glimpup Gems taken> <handed back, -1 never> <converted checksum> "
                    "<converted payload hash>\".\n# Delete a line to convert that save again.\nformat = 2\n"
                    "converted = [\n";
    for (const Dw15Mark& m : marks)
        s += "  \"" + std::to_string(m.card) + " " + std::to_string(m.slot) + " " + hex8(m.checksum) + " " +
             hex8(m.payload) + " " + std::to_string(m.to_slot) + " " + std::to_string(m.gems) + " " +
             std::to_string(m.handed) + " " + (m.conv ? hex8(m.conv_checksum) + " " + hex8(m.conv_payload) : "- -") +
             "\",\n";
    return s + "]\n";
}

bool dw15_marks_parse(const std::string& text, std::vector<Dw15Mark>* out, std::string* err) try {
    ContentValue root;
    if (!content_parse_toml(text, &root, err, CONTENT_TOML_MAX_BYTES, CONTENT_TOML_FILE_ITEMS)) return false;
    const int format = toml::find<int>(root, "format");
    if (format != 1 && format != 2) return *err = "format is not 1 or 2", false;
    std::vector<Dw15Mark> marks;
    for (const auto& v : toml::find<std::vector<std::string>>(root, "converted")) {
        std::istringstream in(v);
        Dw15Mark m;
        std::string cs, ph, ccs = "-", cph = "-", extra;
        in >> m.card >> m.slot >> cs >> ph >> m.to_slot >> m.gems;
        if (format == 2) in >> m.handed >> ccs >> cph;
        m.conv = ccs != "-" || cph != "-";
        if (in.fail() || (in >> extra) || cs.size() != 8 || ph.size() != 8 || m.handed < -1 || m.handed > m.gems ||
            (m.conv && (ccs.size() != 8 || cph.size() != 8)))
            return *err = "a bad line: \"" + v + "\"", false;
        m.checksum = (uint32_t)std::stoul(cs, nullptr, 16);
        m.payload = (uint32_t)std::stoul(ph, nullptr, 16);
        if (m.conv)
            m.conv_checksum = (uint32_t)std::stoul(ccs, nullptr, 16), m.conv_payload = (uint32_t)std::stoul(cph, nullptr, 16);
        marks.push_back(m);
    }
    *out = marks;
    return true;
} catch (const std::exception& ex) {
    return *err = ex.what(), false;
}

std::vector<uint8_t> dw15_blank_card() {
    std::vector<uint8_t> c(DW15_CARD_BYTES, 0xFF);
    std::fill(c.begin(), c.begin() + FRAME * 63, 0);
    c[0] = 'M', c[1] = 'C';
    for (int n = 1; n <= 35; ++n) {
        uint8_t* f = &c[FRAME * n];
        if (n <= 15) f[0] = 0xA0;
        else f[0] = f[1] = f[2] = f[3] = 0xFF;
        f[8] = f[9] = 0xFF;
    }
    for (int n = 0; n <= 35; ++n) c[FRAME * n + 0x7F] = frame_xor(&c[FRAME * n]);
    std::copy(c.begin(), c.begin() + FRAME, c.begin() + FRAME * 63);  /* the write test frame */
    return c;
}

Dw15Card dw15_saves_convert(const std::vector<uint8_t>& dw15_card, const std::vector<uint8_t>& stock_card,
                            const Dw15Ids& ids, const std::vector<std::vector<uint8_t>>& stock_moves,
                            const std::vector<Dw15Mark>& done, const std::string& pack, bool gem) {
    Dw15Card out;
    out.card = stock_card;
    if (!formatted(dw15_card)) return out.report.push_back("the 1.5 card is not a memory card image: left as it is"), out;
    if (!formatted(stock_card))
        return out.report.push_back("the stock card is not a memory card image: nothing converted into it"), out;
    if (stock_moves.size() <= 12 ||
        std::any_of(stock_moves.begin() + 1, stock_moves.begin() + 13, [](const auto& m) { return m.size() != 16; }))
        return out.report.push_back("the stock Digimon's move lists are unknown (no disc): nothing converted"), out;
    std::vector<std::pair<int, int>> saves;  /* (slot, frame) */
    for (int n = 1; n <= 15; ++n)
        if (const int s = slot_of_frame(dw15_card, n); s >= 0) saves.push_back({s, n});
    std::sort(saves.begin(), saves.end());
    bool unraised_said = false;
    for (const auto& sf : saves) {
        const int slot = sf.first, frame = sf.second;
        Dw15Save sv;
        sv.slot = slot;
        const std::string head = "1.5 slot " + std::to_string(slot + 1);
        const uint8_t* src = taken(dw15_card, frame);
        if (!src) {
            out.report.push_back(head + ": neither copy of the save is whole (checksum): not converted");
            out.saves.push_back(sv);
            continue;
        }
        sv.checksum = u32(src + P_CHECKSUM);
        sv.payload = content_payload_hash(src);
        if (std::any_of(done.begin(), done.end(), [&](const Dw15Mark& m) {
                return m.slot == slot && m.checksum == sv.checksum && m.payload == sv.payload;
            }))
            continue;
        Converted c = convert_payload(src, ids, stock_moves, pack, gem);
        sv.gems = c.gems;
        /* Already there (a start cut short after the card was written): the same save, by checksum and hash. */
        for (int n = 1; n <= 15 && sv.to_slot < 0; ++n) {
            const int s = slot_of_frame(out.card, n);
            const uint8_t* q = s >= 0 ? taken(out.card, n) : nullptr;
            if (q && u32(q + P_CHECKSUM) == c.e.checksum && content_payload_hash(q) == c.e.payload)
                sv.to_slot = s, sv.already = true;
        }
        if (!sv.already) {
            std::set<int> used;
            int free_frame = -1;
            for (int n = 1; n <= 15; ++n) {
                if (const int s = slot_of_frame(out.card, n); s >= 0) used.insert(s);
                if (free_frame < 0 && (out.card[FRAME * n] & 0xF0) == 0xA0) free_frame = n;
            }
            int to = 0;
            while (to < 15 && used.count(to)) ++to;
            if (to == 15 || free_frame < 0) {
                out.report.push_back(head + ": the stock card has no free slot: not converted (free one and start "
                                     "again)");
                out.saves.push_back(sv);
                continue;
            }
            uint8_t* b = &out.card[BLOCK * free_frame];
            std::memcpy(b, &dw15_card[BLOCK * frame], BLOCK);
            for (uint32_t at : COPY) std::memcpy(b + at, c.p.data(), PAYLOAD);
            for (const char* l = LABELS[to + 1], *e = l + 4; l < e && *l; ++l)  /* SAVEGAME_ID_LABEL[slot + 1] */
                b[TITLE_SLOT + (l - LABELS[to + 1])] = (uint8_t)*l;
            uint8_t* f = &out.card[FRAME * free_frame];
            std::memset(f, 0, FRAME);
            put32(f, 0x51);
            put32(f + 4, BLOCK);
            f[8] = f[9] = 0xFF;
            std::memcpy(f + 0x0A, NAME, sizeof NAME - 1);
            f[0x0A + sizeof NAME - 1] = (uint8_t)"0123456789ABCDE"[to];
            f[0x7F] = frame_xor(f);
            sv.to_slot = to;
            out.changed = true;
        }
        c.e.slot = sv.to_slot;
        sv.entry = c.e;
        /* Already there: its entry was written by a start that may not have had the Gem item; the hand-back looks. */
        sv.handed = gem && !sv.already ? sv.gems : 0;
        out.report.push_back(head + " -> stock slot " + std::to_string(sv.to_slot + 1) +
                             (sv.already ? " (already on the card)" : ""));
        for (const std::string& l : c.lines) out.report.push_back("  " + l);
        if (!unraised_said) {
            out.report.push_back("  1.5 never saved which of its other new Digimon you raised: the chart starts "
                                 "without them");
            unraised_said = true;
        }
        out.saves.push_back(sv);
    }
    return out;
}

std::vector<std::string> dw15_saves_run(const std::string& dw15_dir, const Dw15Target targets[2], const Dw15Ids& ids,
                                        const std::vector<std::vector<uint8_t>>& stock_moves, const std::string& pack,
                                        bool gem) {
    std::vector<std::string> lines;
    const fs::path dir = fs::u8path(dw15_dir), marker = dir / "converted.toml";
    std::error_code ec;
    std::vector<Dw15Mark> marks;
    bool ok = true;
    if (fs::exists(marker, ec)) {
        std::string err;
        const std::string text = slurp(marker, &ok);
        if (!ok || !dw15_marks_parse(text, &marks, &err)) {
            lines.push_back("the marker " + marker.u8string() + " cannot be read (" + (ok ? err : "unreadable") +
                            "): nothing converted, so nothing converts twice. Fix or delete it");
            ok = false;
        }
    }
    for (int n = 0; ok && n < 2; ++n) {
        const fs::path src = fs::u8path(targets[n].dw15_path);
        if (targets[n].dw15_path.empty() || !fs::exists(src, ec)) continue;
        const std::string head = "card " + std::to_string(n + 1) + ": ";
        bool read_ok = false;
        const std::string bytes = slurp(src, &read_ok);
        std::vector<Dw15Mark> done;
        for (const Dw15Mark& m : marks)
            if (m.card == n + 1) done.push_back(m);
        std::vector<uint8_t> stock;
        std::string why;
        if (!read_ok || !targets[n].read(&stock, &why)) {
            lines.push_back(head + (read_ok ? "the stock card cannot be read (" + why + ")" : "the 1.5 card cannot be "
                            "read") + ": nothing converted");
            continue;
        }
        const std::vector<uint8_t> dw15_card(bytes.begin(), bytes.end());
        const Dw15Card r = dw15_saves_convert(dw15_card, stock, ids, stock_moves, done, pack, gem);
        for (const std::string& l : r.report) lines.push_back(head + l);
        if (r.changed) {
            const std::string& rp = targets[n].record_path;
            std::vector<RecordEntry> entries;
            std::string err, note;
            if (rp.empty() || !content_record_load(rp, &entries, &err, &note)) {
                lines.push_back(head + "its content record " + rp + " cannot be read (" + (rp.empty() ? "no card file"
                                : err) + "): the card is left as it is");
                continue;
            }
            if (!note.empty()) lines.push_back(head + note);
            const std::vector<RecordEntry> read = entries;
            bool add = false;
            for (const Dw15Save& s : r.saves)
                if (s.to_slot >= 0 && !s.already && !s.entry.empty()) entries = content_record_add(entries, s.entry), add = true;
            if (add && !content_record_save(rp, entries, &why, &read)) {
                lines.push_back(head + "its content record could not be written (" + why + "): the card is left as it "
                                "is");
                continue;
            }
            const fs::path card = fs::u8path(targets[n].card_path), bak = fs::path(card) += ".bak";
            if (!targets[n].card_path.empty() && fs::exists(card, ec) && !fs::exists(bak, ec) &&
                !fs::copy_file(card, bak, ec)) {
                lines.push_back(head + "the stock card could not be backed up (" + ec.message() + "): left as it is");
                continue;
            }
            if (!targets[n].write(r.card, &why)) {
                lines.push_back(head + "the stock card could not be written (" + why + ")");
                continue;
            }
        }
        const std::string had = dw15_marks_text(marks);
        for (const Dw15Save& s : r.saves)
            if (s.to_slot >= 0)
                marks.push_back({n + 1, s.slot, s.to_slot, s.gems, s.handed, s.checksum, s.payload, s.entry.checksum,
                                 s.entry.payload, true});
        if (gem)
            hand_back(head, n + 1, dw15_card, r.changed ? r.card : stock, targets[n].record_path, ids, stock_moves, pack,
                      &marks, &lines);
        if (dw15_marks_text(marks) != had && !content_file_replace(marker.u8string(), dw15_marks_text(marks), &why))
            lines.push_back(head + "the marker could not be written (" + why + "): these saves convert again at the "
                            "next start, into the slots they already hold");
    }
    std::string block = "== Digimon World 1.5 save conversion\n";
    for (const std::string& l : lines) block += l + "\n";
    bool read_ok = false;
    const std::string old = slurp(dir / "conversion-report.txt", &read_ok);
    /* The same lines as last time (a save still waiting for a free slot, say) are not written again. */
    if (!lines.empty() && !(old.size() >= block.size() && !old.compare(old.size() - block.size(), block.size(), block))) {
        std::ofstream rep(dir / "conversion-report.txt", std::ios::binary | std::ios::app);
        rep << block;
        if (!rep.flush()) lines.push_back("the report " + (dir / "conversion-report.txt").u8string() + " could not be written");
    }
    return lines;
}

const char* dw15_start_toast(const std::vector<std::string>& lines) {
    bool converted = false, gave = false, kept = false, waited = false, failed = false, report = false;
    for (std::string l : lines) {
        if (l.compare(0, 5, "card ") == 0) {
            size_t i = 5;
            while (i < l.size() && std::isdigit((unsigned char)l[i])) ++i;
            if (i > 5 && l.compare(i, 2, ": ") == 0) l.erase(0, i + 2);
        }
        const auto has = [&](const char* w) { return l.find(w) != std::string::npos; };
        converted |= has(" -> stock slot ") && !has("(already on the card)");
        gave |= has("Glimpup Gems handed back");
        kept |= has("Glimpup Gems not handed back");
        waited |= has("Glimpup Gems wait");
        /* the report itself unwritable: said instead of "see report", and no failure of the conversion */
        const bool rep = l.compare(0, 11, "the report ") == 0 && has("could not be written");
        report |= rep;
        if (rep) continue;
        /* the record-restored note ("the content record ... was put back") is a success; so is an indented detail */
        failed |= !has("Glimpup Gems") && l.compare(0, 2, "  ") != 0 && l.compare(0, 19, "the content record ") != 0 &&
                  (has("not converted") || has("nothing converted") || has("cannot be read") || has("could not be") ||
                   has("not a memory card") || has("left as it is"));
    }
    if (lines.empty()) return nullptr;
    if (report)
        return converted ? "1.5 saves converted; the report could not be written"
               : failed  ? "1.5 saves not converted; the report could not be written"
               : gave && !kept ? "Glimpup Gems handed back; the report could not be written"
                               : "The 1.5 save report could not be written: see the log";
    return converted ? kept   ? "1.5 saves converted, Glimpup Gems not handed back: see report"
                             : gave ? "1.5 saves converted; Glimpup Gems handed back"
                                    : "1.5 saves converted: saves/dw15/conversion-report.txt"
           : kept ? "Glimpup Gems not handed back: see conversion-report.txt"
           : gave ? (failed ? "1.5 saves not converted, Glimpup Gems handed back: see report"
                            : "Glimpup Gems handed back: see saves/dw15/conversion-report.txt")
           : waited && !failed ? "Glimpup Gems come at the next start: see conversion-report.txt"
                               : "1.5 saves not converted: see saves/dw15/conversion-report.txt";
}
