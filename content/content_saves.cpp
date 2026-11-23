/* Saves and pack variables (content_saves.h; docs/INTERNALS.md 3.6, "Saves and pack variables"). */
#include "content_saves.h"
#include "content_slots.h"

#include "cpu_state.h"
#include "host_osd.h"
#include "memcard.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <sstream>
#include <vector>

extern "C" void dw_roster_saves_remap_moves(uint32_t at, uint32_t from, uint32_t to, int fin_too);  /* dw_roster_saves.c */

namespace {
namespace fs = std::filesystem;

constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t VARS = A + CONTENT_OFF_PACK_VARS;
static_assert(CONTENT_VAR_ROWS * CONTENT_VAR_ROW == CONTENT_ROWS_PACK_VARS * CONTENT_STRIDE_PACK_VARS,
              "the variable rows fill the layout's variable area exactly");
static_assert(CONTENT_VAR_NAME_MAX + 8 == CONTENT_VAR_ROW, "a row is 8 bytes of header and the name");

/* SAVE_FILE (docs/GAME.md 9.1): saves[0] and saves[1], 0xF00 each; payload offsets. */
constexpr uint32_t S0 = 0x80131B2Cu, S1 = S0 + 0xF00u;
constexpr uint32_t P_TYPE = 0x1B8u, P_MOVES = 0x27Cu, P_PSTAT4 = 0x3EDu, P_PSTAT5 = 0x3EEu, P_CHECKSUM = 0x4FCu;
constexpr uint32_t P_REGS = 0x500u, R_ID = 0x1Cu, R_SIZE = 0x40u, N_REGS = 40u;
/* Return addresses (docs/GAME.md 9.2): createSavegameChecksum's save calls, MemCardSync after each save's write, and
 * Continue's two compares (menu 0x19, main_menu.c:3757-3776: copy 0, then copy 1). */
constexpr uint32_t RA_SLEEP = 0x801114A4u, RA_MACHINE = 0x80112060u;
constexpr uint32_t RA_SLEEP_SYNC = 0x80111528u, RA_MACHINE_SYNC = 0x801120E4u;
constexpr uint32_t RA_CONTINUE0 = 0x80110D98u, RA_CONTINUE1 = 0x80110DC8u;
/* The menu's card state (decomp config/us/symbols.txt). */
constexpr uint32_t MEMORY_CARD_SLOT = 0x8013503Cu, MEMORY_CARD_ERROR = 0x80135040u, MEMORY_CARD_ID = 0x80135044u;
constexpr uint32_t TARGET_MENU = 0x80135068u, MEMORY_CARD_RETURN_MENU = 0x8013506Cu;
constexpr int32_t MENU_ERROR = 3, MENU_CARD_CHOICE = 0x14;  /* the error box; Continue's card choice (main_menu.c:3659) */
constexpr int SPECIAL_FORMS[] = {6, 11, 39, 53};          /* never a stand-in (tools/gen_roster_mod.py SPECIAL_FORMS) */
constexpr int LAST_STOCK_PARTNER = 61;                     /* stock partner types 1..61 */

const ContentRegistry* g_reg;
int (*g_bind)(const std::string&, std::string*);
void (*g_log)(const std::string&);
std::mutex g_mu;
std::string g_text;  /* `content save log` */

void say(const std::string& s) {
    if (g_log) g_log(s);
    std::lock_guard<std::mutex> lock(g_mu);
    g_text += s + "\n";
}

/* ---- pack variables ------------------------------------------------------------------------------------------- */
uint32_t var_row(uint32_t i) { return VARS + i * CONTENT_VAR_ROW; }

int pack_index(const std::string& pack) {
    if (!g_reg) return 0;
    for (size_t i = 0; i < g_reg->packs.size() && i < 255; ++i)
        if (g_reg->packs[i].id == pack) return (int)i + 1;
    return 0;
}

std::string var_name(uint32_t i) {
    const uint32_t n = std::min<uint32_t>(psx_mod_read_byte(var_row(i) + 1), CONTENT_VAR_NAME_MAX);
    std::string s;
    for (uint32_t k = 0; k < n; ++k) s += (char)psx_mod_read_byte(var_row(i) + 8 + k);
    return s;
}

int var_find(int pack, const std::string& name) {
    for (uint32_t i = 0; i < CONTENT_VAR_ROWS; ++i)
        if (psx_mod_read_byte(var_row(i)) == pack && var_name(i) == name) return (int)i;
    return -1;
}

uint32_t vars_of(int pack) {
    uint32_t n = 0;
    for (uint32_t i = 0; i < CONTENT_VAR_ROWS; ++i) n += psx_mod_read_byte(var_row(i)) == pack;
    return n;
}

void vars_clear() {
    for (uint32_t o = 0; o < CONTENT_VAR_ROWS * CONTENT_VAR_ROW; o += 4) psx_mod_write_word(VARS + o, 0);
}

bool var_set(int pack, const std::string& name, int32_t value, std::string* why) {
    const int at = var_find(pack, name);
    if (at >= 0) return psx_mod_write_word(var_row((uint32_t)at) + 4, (uint32_t)value), true;
    if (vars_of(pack) >= CONTENT_VAR_PER_PACK)
        return *why = "the pack has " + std::to_string(CONTENT_VAR_PER_PACK) + " variables, the most a pack can have",
               false;
    for (uint32_t i = 0; i < CONTENT_VAR_ROWS; ++i) {
        if (psx_mod_read_byte(var_row(i))) continue;
        psx_mod_write_word(var_row(i), (uint32_t)pack | (uint32_t)name.size() << 8);
        psx_mod_write_word(var_row(i) + 4, (uint32_t)value);
        for (uint32_t k = 0; k < CONTENT_VAR_NAME_MAX; ++k)
            psx_mod_write_byte(var_row(i) + 8 + k, k < name.size() ? (uint8_t)name[k] : 0);
        return true;
    }
    return *why = "all " + std::to_string(CONTENT_VAR_ROWS) + " variables are in use", false;
}

/* ---- stand-ins ------------------------------------------------------------------------------------------------ */
uint8_t dd_byte(uint32_t t, uint32_t at) {
    return psx_mod_read_byte(A + CONTENT_OFF_DIGIMON_DATA + t * CONTENT_STRIDE_DIGIMON_DATA + at);
}

bool slot_value(uint32_t v) { return v >= CONTENT_N_STOCK && v < CONTENT_N_ROWS; }

/* The stock partner of v's level that shares the most move ids with it (the lowest id on a tie): a stock partner is
 * type 1..61 with a real RAISE row, never a special form (the roster's rule, tools/gen_roster_mod.py
 * save_stand_ins 3-4, read from the arena's rows). The card is written for the stock game, which raises it on that
 * species' rhythm and keeps the equipped moves the two lists share. */
uint32_t stand_in(uint32_t v) {
    const uint8_t level = dd_byte(v, 29);
    std::vector<uint8_t> mine;
    for (uint32_t i = 0; i < 16; ++i)
        if (dd_byte(v, 35 + i) != 0xFF) mine.push_back(dd_byte(v, 35 + i));
    int best = -1, best_n = -1;
    for (int t = 1; t <= LAST_STOCK_PARTNER; ++t) {
        if (std::find(std::begin(SPECIAL_FORMS), std::end(SPECIAL_FORMS), t) != std::end(SPECIAL_FORMS)) continue;
        if (dd_byte((uint32_t)t, 29) != level) continue;
        const uint32_t raise = A + CONTENT_OFF_RAISE + (uint32_t)t * CONTENT_STRIDE_RAISE;
        bool real = psx_mod_read_byte(raise + 8) > 0, hours = false;
        for (uint32_t i = 0; i < 8; ++i) hours |= psx_mod_read_byte(raise + i) != 0;
        if (!real || !hours) continue;
        int n = 0;
        for (uint32_t i = 0; i < 16; ++i)
            n += dd_byte((uint32_t)t, 35 + i) != 0xFF &&
                 std::find(mine.begin(), mine.end(), dd_byte((uint32_t)t, 35 + i)) != mine.end();
        if (n > best_n) best = t, best_n = n;
    }
    return best > 0 ? (uint32_t)best : 3u;  /* no stock partner of that level (none is missing one): Agumon */
}

uint32_t fnv(uint32_t at, uint32_t n) {
    uint32_t h = 2166136261u;
    for (uint32_t i = 0; i < n; ++i) h = (h ^ psx_mod_read_byte(at + i)) * 16777619u;
    return h;
}

/* ---- the record ----------------------------------------------------------------------------------------------- */
struct Place {
    std::string key;     /* empty: the place held no slot value */
    int stand_in = -1;
    std::vector<int> moves;  /* the partner's equipped slots (+27C), or a registration's three */
};
struct Reg {
    int index = -1;
    Place p;
    uint32_t hash = 0;   /* FNV-1a of the registration's first 0x20 bytes as written */
};
struct Entry {
    int slot = -1;
    uint32_t checksum = 0;
    std::vector<std::string> packs;  /* "id version" */
    Place partner, pstat4, pstat5;
    std::vector<Reg> regs;
    std::vector<std::string> vars;   /* "pack name value" */
    bool empty() const {
        return partner.key.empty() && pstat4.key.empty() && pstat5.key.empty() && regs.empty() && vars.empty();
    }
};

std::string record_path(int card) {
    const char* path = nullptr;
    uint8_t magic[2];
    int present = 0, dirty = 0;
    if (memcard_debug_info(card, &path, magic, &present, &dirty) != 0 || !path || !*path) return {};
    std::string p = path;
    const size_t dot = p.find_last_of('.'), sep = p.find_last_of("/\\");
    if (dot != std::string::npos && (sep == std::string::npos || dot > sep)) p.erase(dot);
    return p + ".content.toml";
}

int card_now() { return psx_mod_read_word(MEMORY_CARD_ID) == 0x10u ? 1 : 0; }

std::string hex_bytes(const std::vector<int>& b) {
    static const char d[] = "0123456789abcdef";
    std::string s;
    for (int x : b) s += d[(x >> 4) & 15], s += d[x & 15];
    return s;
}

std::vector<int> unhex(const std::string& s) {
    std::vector<int> out;
    for (size_t i = 0; i + 1 < s.size(); i += 2) out.push_back(std::stoi(s.substr(i, 2), nullptr, 16));
    return out;
}

std::string quote(const std::string& s) {
    std::string out = "\"";
    for (char c : s) {
        if (c == '"' || c == '\\') out += '\\';
        if ((unsigned char)c >= 0x20) out += c;
    }
    return out + "\"";
}

Place read_place(const ContentValue& t) {
    Place p;
    if (!t.is_table()) return p;
    const auto& m = t.as_table();
    if (m.count("key") && m.at("key").is_string()) p.key = m.at("key").as_string().str;
    if (m.count("stand_in") && m.at("stand_in").is_integer()) p.stand_in = (int)m.at("stand_in").as_integer();
    if (m.count("moves") && m.at("moves").is_array())
        for (const auto& x : m.at("moves").as_array())
            if (x.is_integer()) p.moves.push_back((int)x.as_integer() & 0xFF);
    return p;
}

/* Every entry of the record at path; a file that cannot be read or parsed gives none (and says so). */
std::vector<Entry> read_record(const std::string& path) {
    std::vector<Entry> out;
    std::error_code ec;
    if (path.empty() || !fs::exists(fs::u8path(path), ec)) return out;
    std::ifstream in(fs::u8path(path), std::ios::binary);
    std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    ContentValue root;
    std::string err;
    if (!content_parse_toml(text, &root, &err)) {
        say("ERROR: the content record " + path + " cannot be read (" + err + "): its saves load as the card holds them");
        psx_mod_counter_add("content.save.record_unreadable", 1);
        return out;
    }
    try {
        const auto& t = root.as_table();
        if (!t.count("save") || !t.at("save").is_array()) return out;
        for (const auto& s : t.at("save").as_array()) {
            if (!s.is_table()) continue;
            const auto& m = s.as_table();
            Entry e;
            if (!m.count("slot") || !m.at("slot").is_integer() || !m.count("checksum") || !m.at("checksum").is_integer())
                continue;
            e.slot = (int)m.at("slot").as_integer();
            e.checksum = (uint32_t)m.at("checksum").as_integer();
            const auto strings = [&](const char* k, std::vector<std::string>* v) {
                if (m.count(k) && m.at(k).is_array())
                    for (const auto& x : m.at(k).as_array())
                        if (x.is_string()) v->push_back(x.as_string().str);
            };
            strings("packs", &e.packs);
            strings("vars", &e.vars);
            if (m.count("partner")) e.partner = read_place(m.at("partner"));
            if (m.count("pstat4")) e.pstat4 = read_place(m.at("pstat4"));
            if (m.count("pstat5")) e.pstat5 = read_place(m.at("pstat5"));
            std::vector<std::string> regs;
            strings("registrations", &regs);
            for (const std::string& r : regs) {  /* "<index> <key> <stand-in> <slots hex> <hash hex>" */
                std::istringstream rs(r);
                Reg g;
                std::string mv, h;
                if (!(rs >> g.index >> g.p.key >> g.p.stand_in >> mv >> h)) continue;
                g.p.moves = unhex(mv);
                g.hash = (uint32_t)std::stoul(h, nullptr, 16);
                e.regs.push_back(g);
            }
            out.push_back(e);
        }
    } catch (const std::exception& ex) {
        say(std::string("ERROR: the content record ") + path + " is malformed (" + ex.what() + ")");
    }
    return out;
}

std::string place_text(const char* name, const Place& p) {
    if (p.key.empty()) return {};
    std::string s = std::string(name) + " = { key = " + quote(p.key) + ", stand_in = " + std::to_string(p.stand_in);
    if (!p.moves.empty()) {
        s += ", moves = [";
        for (size_t i = 0; i < p.moves.size(); ++i) s += (i ? ", " : "") + std::to_string(p.moves[i]);
        s += "]";
    }
    return s + " }\n";
}

bool write_record(const std::string& path, const std::vector<Entry>& entries) {
    std::string t = "# The content record of the memory card beside it, written by the port (docs/CONTENT.md, Saves).\n"
                    "# Each save names the packs it was made with and the key of every pack Digimon the card holds a\n"
                    "# stock stand-in for. Keyed by slot and by the checksum the save holds. Do not edit.\n"
                    "format = 1\n";
    for (const Entry& e : entries) {
        t += "\n[[save]]\nslot = " + std::to_string(e.slot) + "\nchecksum = " + std::to_string(e.checksum) + "\n";
        t += "packs = [";
        for (size_t i = 0; i < e.packs.size(); ++i) t += (i ? ", " : "") + quote(e.packs[i]);
        t += "]\n";
        t += place_text("partner", e.partner) + place_text("pstat4", e.pstat4) + place_text("pstat5", e.pstat5);
        if (!e.regs.empty()) {
            t += "registrations = [";
            for (size_t i = 0; i < e.regs.size(); ++i) {
                char h[16];
                std::snprintf(h, sizeof h, "%08x", (unsigned)e.regs[i].hash);
                t += (i ? ", " : "") + quote(std::to_string(e.regs[i].index) + " " + e.regs[i].p.key + " " +
                                             std::to_string(e.regs[i].p.stand_in) + " " + hex_bytes(e.regs[i].p.moves) +
                                             " " + h);
            }
            t += "]\n";
        }
        if (!e.vars.empty()) {
            t += "vars = [";
            for (size_t i = 0; i < e.vars.size(); ++i) t += (i ? ", " : "") + quote(e.vars[i]);
            t += "]\n";
        }
    }
    /* Written whole beside it, then moved over the old file: a crash leaves the old record or the new one. */
    const fs::path to = fs::u8path(path), tmp = fs::u8path(path + ".tmp");
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        out.write(t.data(), (std::streamsize)t.size());
        if (!out) return false;
    }
    std::error_code ec;
    fs::rename(tmp, to, ec);
    return !ec;
}

const Entry* find_entry(const std::vector<Entry>& es, int slot, uint32_t checksum) {
    for (auto it = es.rbegin(); it != es.rend(); ++it)
        if (it->slot == slot && it->checksum == checksum) return &*it;
    return nullptr;
}

std::string key_pack(const std::string& key) { return key.substr(0, key.find(':')); }

/* Why key cannot be bound in this session: its pack is not loaded, or the pack lacks it. Empty: it can. *toast, when
 * given, gets the same said in the host OSD's one line (63 characters: the key goes when it does not fit). */
std::string missing(const Entry& e, const std::string& key, std::string* toast = nullptr) {
    const std::string pack = key_pack(key);
    std::string ver, t, why;
    for (const std::string& p : e.packs)
        if (!p.compare(0, pack.size() + 1, pack + " ")) ver = p.substr(pack.size() + 1);
    if (!pack_index(pack)) {
        why = "it needs the content pack " + pack + (ver.empty() ? "" : " " + ver) + " (" + key + "), which is not installed";
        t = "Not loaded: needs pack " + pack;
    } else if (!g_reg->entries.count(key)) {
        why = "the content pack " + pack + " is installed but no longer has " + key;
        t = "Not loaded: " + pack + " lacks";
    }
    if (toast) *toast = t.size() + key.size() + 3 <= 63 ? t + " (" + key + ")" : t;
    return why;
}

/* ---- the save ------------------------------------------------------------------------------------------------- */
struct Pending {
    bool on = false;
    Place partner, pstat4, pstat5;
    std::vector<Reg> regs;
};
Pending g_pending;

/* A slot value at a place, as its stand-in: the key held. */
Place take(uint32_t v, uint32_t s) {
    Place p;
    const ContentEntry* e = content_slot_entry((uint8_t)v);
    p.key = e ? e->key : "";
    p.stand_in = (int)s;
    if (!e) say("ERROR: value " + std::to_string(v) + " is not bound to any key: the card names its stand-in " +
                std::to_string(s) + " and nothing restores it");
    return p;
}

/* ---- the load ------------------------------------------------------------------------------------------------- */
bool g_refusing;     /* Continue's copy 0 was refused: copy 1 is the same save */
bool g_error_menu;   /* the refusal's error box returns to the card choice */
}  // namespace

void content_saves_activate(const ContentRegistry* reg, int (*bind_key)(const std::string&, std::string*),
                            void (*log)(const std::string&)) {
    g_reg = reg;
    g_bind = bind_key;
    g_log = log;
    g_pending = {};
    g_refusing = g_error_menu = false;
    std::lock_guard<std::mutex> lock(g_mu);
    g_text.clear();
}

bool content_var_get(const std::string& pack, const std::string& name, int32_t* value) {
    const int p = pack_index(pack), at = p ? var_find(p, name) : -1;
    if (at < 0) return false;
    *value = (int32_t)psx_mod_read_word(var_row((uint32_t)at) + 4);
    return true;
}

bool content_var_set(const std::string& pack, const std::string& name, int32_t value, std::string* why) {
    const int p = pack_index(pack);
    if (!p) return *why = "no loaded pack " + pack, false;
    if (name.empty() || name.size() > CONTENT_VAR_NAME_MAX || !content_name_valid(name))
        return *why = "a name is 1-" + std::to_string(CONTENT_VAR_NAME_MAX) + " of a-z, 0-9 and _", false;
    return var_set(p, name, value, why);
}

std::string content_var_list() {
    std::string rows;
    uint32_t n = 0;
    for (uint32_t i = 0; i < CONTENT_VAR_ROWS; ++i) {
        const uint8_t p = psx_mod_read_byte(var_row(i));
        if (!p || !g_reg || p > g_reg->packs.size()) continue;
        ++n;
        rows += g_reg->packs[p - 1].id + " " + var_name(i) + " " +
                std::to_string((int32_t)psx_mod_read_word(var_row(i) + 4)) + "\n";
    }
    return "vars " + std::to_string(n) + " of " + std::to_string(CONTENT_VAR_ROWS) + "\n" + rows;
}

void content_save_remap(uint32_t ra) {
    if (!g_reg || (ra != RA_SLEEP && ra != RA_MACHINE)) return;
    g_pending = {};
    g_pending.on = true;
    const uint32_t type = psx_mod_read_word(S0 + P_TYPE);
    uint32_t partner_s = 0;
    if (slot_value(type)) {
        partner_s = stand_in(type);
        g_pending.partner = take(type, partner_s);
        for (uint32_t i = 0; i < 4; ++i) g_pending.partner.moves.push_back(psx_mod_read_byte(S0 + P_MOVES + i));
        dw_roster_saves_remap_moves(S0 + P_MOVES, type, partner_s, 1);
        psx_mod_write_word(S0 + P_TYPE, partner_s);
    }
    /* pstat 5: Sukamon's backup, whatever the partner; pstat 4: the tournament entry (docs/GAME.md 9.4). */
    for (int n : {4, 5}) {
        const uint32_t at = S0 + (n == 4 ? P_PSTAT4 : P_PSTAT5), v = psx_mod_read_byte(at);
        if (!slot_value(v)) continue;
        const uint32_t s = v == type && partner_s ? partner_s : stand_in(v);
        (n == 4 ? g_pending.pstat4 : g_pending.pstat5) = take(v, s);
        psx_mod_write_byte(at, (uint8_t)s);
    }
    /* Registrations: a slot value becomes its stand-in here and stays one in RAM. One the card already holds as a
     * stand-in keeps its key while the record's hash of it matches (it is the registration that was saved). */
    std::vector<Entry> old;
    bool old_read = false;
    for (uint32_t i = 0; i < N_REGS; ++i) {
        const uint32_t r = S0 + P_REGS + i * R_SIZE, id = psx_mod_read_byte(r + R_ID);
        Reg g;
        g.index = (int)i;
        if (slot_value(id)) {
            const uint32_t s = stand_in(id);
            g.p = take(id, s);
            for (uint32_t k = 1; k <= 3; ++k) g.p.moves.push_back(psx_mod_read_byte(r + R_ID + k));
            dw_roster_saves_remap_moves(r + R_ID + 1, id, s, 0);
            psx_mod_write_byte(r + R_ID, (uint8_t)s);
            g.hash = fnv(r, 0x20);
            if (!g.p.key.empty()) g_pending.regs.push_back(g);
            continue;
        }
        if (!old_read) old = read_record(record_path(card_now())), old_read = true;
        const uint32_t h = fnv(r, 0x20);
        for (const Entry& e : old) {
            const auto it = std::find_if(e.regs.begin(), e.regs.end(), [&](const Reg& x) {
                return x.index == (int)i && x.hash == h && x.p.stand_in == (int)id;
            });
            if (it == e.regs.end()) continue;
            g_pending.regs.push_back(*it);
            break;
        }
    }
}

void content_save_record(uint32_t ra) {
    if (!g_reg || !g_pending.on || (ra != RA_SLEEP_SYNC && ra != RA_MACHINE_SYNC)) return;
    Entry e;
    e.slot = (int)psx_mod_read_word(MEMORY_CARD_SLOT);
    e.checksum = psx_mod_read_word(S0 + P_CHECKSUM);
    for (const ContentPack& p : g_reg->packs) e.packs.push_back(p.id + " " + p.version);
    e.partner = g_pending.partner, e.pstat4 = g_pending.pstat4, e.pstat5 = g_pending.pstat5;
    e.regs = g_pending.regs;
    g_pending = {};
    for (uint32_t i = 0; i < CONTENT_VAR_ROWS; ++i) {
        const uint8_t p = psx_mod_read_byte(var_row(i));
        if (p && p <= g_reg->packs.size())
            e.vars.push_back(g_reg->packs[p - 1].id + " " + var_name(i) + " " +
                             std::to_string((int32_t)psx_mod_read_word(var_row(i) + 4)));
    }
    const int card = card_now();
    const std::string path = record_path(card);
    std::vector<Entry> all = read_record(path);
    const bool had = std::any_of(all.begin(), all.end(), [&](const Entry& x) { return x.slot == e.slot; });
    if (e.empty() && !had) return;  /* nothing the stock card cannot say, and nothing said before: no record */
    if (path.empty()) {
        say("ERROR: memory card " + std::to_string(card + 1) + " has no file, so slot " + std::to_string(e.slot) +
            "'s keys are not recorded: it loads with its stand-ins");
        psx_mod_counter_add("content.save.unrecorded", 1);
        return;
    }
    /* This slot keeps its newest other entry (the save the card held until this write lands) and this one. */
    std::vector<Entry> keep;
    const Entry* prev = nullptr;
    for (const Entry& x : all)
        if (x.slot == e.slot && x.checksum != e.checksum) prev = &x;
    for (const Entry& x : all)
        if (x.slot != e.slot || &x == prev) keep.push_back(x);
    keep.push_back(e);
    std::string what = e.partner.key.empty() ? "" : " partner " + e.partner.key + " as " +
                                                     std::to_string(e.partner.stand_in) + ";";
    if (!e.pstat4.key.empty()) what += " pstat 4 " + e.pstat4.key + ";";
    if (!e.pstat5.key.empty()) what += " pstat 5 " + e.pstat5.key + ";";
    if (!e.regs.empty()) what += " " + std::to_string(e.regs.size()) + " registrations;";
    what += " " + std::to_string(e.vars.size()) + " variables";
    char cs[16];
    std::snprintf(cs, sizeof cs, "%08x", (unsigned)e.checksum);
    if (!write_record(path, keep)) {
        say("ERROR: the content record " + path + " could not be written: slot " + std::to_string(e.slot) +
            " loads with its stand-ins");
        psx_mod_counter_add("content.save.unrecorded", 1);
        return;
    }
    say("saved slot " + std::to_string(e.slot) + " (checksum " + cs + "):" + what + "; record " + path);
    psx_mod_counter_add("content.save.recorded", 1);
}

int content_load_check(struct CPUState* cpu) {
    const uint32_t ra = cpu->gpr[31];
    if (!g_reg || (ra != RA_CONTINUE0 && ra != RA_CONTINUE1)) return 0;
    const uint32_t copy = cpu->gpr[4] ? 1u : 0u, stored = psx_mod_read_word(S0 + copy * 0xF00u + P_CHECKSUM);
    if (ra == RA_CONTINUE0) g_refusing = false;  /* a new attempt */
    if (!(ra == RA_CONTINUE1 && g_refusing)) {
        const int slot = (int)psx_mod_read_word(MEMORY_CARD_SLOT);
        const std::vector<Entry> all = read_record(record_path(card_now()));
        const Entry* e = find_entry(all, slot, stored);
        std::string toast;
        const std::string why = e && !e->partner.key.empty() ? missing(*e, e->partner.key, &toast) : std::string();
        if (why.empty()) return 0;  /* the stock compare runs */
        say("refused slot " + std::to_string(slot) + ": this save was not loaded: " + why + ". Its partner comes from "
            "that pack; the memory card is unchanged.");
        host_osd_push(toast.c_str(), 10000);
        psx_mod_counter_add("content.save.refused", 1);
        g_refusing = true;
    }
    if (ra == RA_CONTINUE1) g_error_menu = true;  /* both compares fail: setMemoryCardReadError(2, 0) comes next */
    cpu->gpr[2] = stored ^ 1u;                    /* not the stored sum: the game's own "load failed" path */
    return 1;
}

int content_load_error(struct CPUState* cpu) {
    if (!g_error_menu) return 0;
    g_error_menu = g_refusing = false;
    psx_mod_write_word(TARGET_MENU, (uint32_t)MENU_ERROR);  /* setMemoryCardReadError's body, return menu changed */
    psx_mod_write_word(MEMORY_CARD_ERROR, cpu->gpr[4]);
    psx_mod_write_word(MEMORY_CARD_RETURN_MENU, (uint32_t)MENU_CARD_CHOICE);
    return 1;
}

void content_load_restore(uint32_t p) {
    if (!g_reg) return;
    g_refusing = g_error_menu = false;
    vars_clear();  /* a new game or another save: only this save's variables */
    if (p != S0 && p != S1) return;
    const int slot = (int)psx_mod_read_word(MEMORY_CARD_SLOT);
    const uint32_t checksum = psx_mod_read_word(p + P_CHECKSUM);
    const std::vector<Entry> all = read_record(record_path(card_now()));
    const Entry* e = find_entry(all, slot, checksum);
    if (!e) {
        if (std::any_of(all.begin(), all.end(), [&](const Entry& x) { return x.slot == slot; })) {
            say("WARNING: slot " + std::to_string(slot) + "'s save matches no entry of its content record (saved "
                "elsewhere since, or the record write did not finish): it loads as the card holds it, stand-ins included");
            psx_mod_counter_add("content.save.record_mismatch", 1);
        }
        return;
    }
    std::string done;
    const auto put = [&](const Place& pl, uint32_t at, int width, const char* what) {
        if (pl.key.empty()) return false;
        const uint32_t now = width == 4 ? psx_mod_read_word(at) : psx_mod_read_byte(at);
        std::string why = missing(*e, pl.key);
        if (why.empty() && (int)now != pl.stand_in)
            why = "the save holds " + std::to_string(now) + " there, not the stand-in " + std::to_string(pl.stand_in);
        const int v = why.empty() ? g_bind(pl.key, &why) : -1;
        if (v < 0) {
            say(std::string("WARNING: ") + what + " stays its stand-in " + std::to_string(now) + ": " + why);
            psx_mod_counter_add("content.save.stand_in_kept", 1);
            return false;
        }
        if (width == 4) psx_mod_write_word(at, (uint32_t)v);
        else psx_mod_write_byte(at, (uint8_t)v);
        done += std::string(" ") + what + " " + pl.key + " -> " + std::to_string(v) + ";";
        return true;
    };
    if (put(e->partner, p + P_TYPE, 4, "the partner"))  /* its own move slots back with it */
        for (size_t i = 0; i < 4 && i < e->partner.moves.size(); ++i)
            psx_mod_write_byte(p + P_MOVES + (uint32_t)i, (uint8_t)e->partner.moves[i]);
    put(e->pstat4, p + P_PSTAT4, 1, "pstat 4");
    put(e->pstat5, p + P_PSTAT5, 1, "pstat 5");
    /* Variables: the limits asserted (a hand-edited record could hold more); a pack that is not loaded keeps none. */
    uint32_t n = 0, dropped = 0;
    for (const std::string& v : e->vars) {
        std::istringstream in(v);
        std::string pack, name;
        long long value = 0;
        std::string why;
        if (!(in >> pack >> name >> value)) continue;
        if (!pack_index(pack)) {
            ++dropped;
            say("WARNING: variable " + pack + " " + name + " is not loaded: the pack is not installed");
            continue;
        }
        if (!content_var_set(pack, name, (int32_t)value, &why)) {
            say("ERROR: variable " + pack + " " + name + " is not loaded: " + why);
            psx_mod_counter_add("content.save.var_over_limit", 1);
            continue;
        }
        ++n;
    }
    if (dropped) psx_mod_counter_add("content.save.var_pack_missing", dropped);
    char cs[16];
    std::snprintf(cs, sizeof cs, "%08x", (unsigned)checksum);
    say("loaded slot " + std::to_string(slot) + " (checksum " + cs + "):" + done + " " + std::to_string(n) +
        " variables; " + std::to_string(e->regs.size()) + " registrations keep their stand-ins");
    psx_mod_counter_add("content.save.loaded", 1);
}

std::string content_save_log(size_t from) {
    std::lock_guard<std::mutex> lock(g_mu);
    return from < g_text.size() ? g_text.substr(from) : std::string();
}
