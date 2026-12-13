/* Saves and pack variables (content_saves.h; docs/INTERNALS.md 3.6, "Saves and pack variables"). */
#include "content_saves.h"
#include "content_assets.h"
#include "content_flags.h"
#include "content_items.h"
#include "content_maps.h"
#include "content_move_lend.h"
#include "content_moves.h"
#include "content_record.h"
#include "content_slots.h"

#include "cpu_state.h"
#include "host_osd.h"
#include "memcard.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_moves.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <iterator>
#include <map>
#include <mutex>
#include <sstream>
#include <vector>

extern "C" void dw_roster_saves_remap_moves(uint32_t at, uint32_t from, uint32_t to, int fin_too);  /* dw_roster_saves.c */

namespace {

constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t VARS = A + CONTENT_OFF_PACK_VARS;
static_assert(CONTENT_VAR_ROWS * CONTENT_VAR_ROW == CONTENT_ROWS_PACK_VARS * CONTENT_STRIDE_PACK_VARS,
              "the variable rows fill the layout's variable area exactly");
static_assert(CONTENT_VAR_NAME_MAX + 8 == CONTENT_VAR_ROW, "a row is 8 bytes of header and the name");
static_assert(CONTENT_VAR_ROWS <= CONTENT_TOML_ITEMS, "an entry's vars list holds every row (flags have their own list)");

/* SAVE_FILE (docs/GAME.md 9.1): saves[0] and saves[1], 0xF00 each; payload offsets. */
constexpr uint32_t S0 = 0x80131B2Cu, S1 = S0 + 0xF00u;
constexpr uint32_t P_TYPE = 0x1B8u, P_LEARNED = 0x1BCu, P_MOVES = 0x27Cu, P_PSTAT4 = 0x3EDu, P_PSTAT5 = 0x3EEu,
                   P_CHECKSUM = 0x4FCu;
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

/* A place holds a slot value only when it names a bound value: a value past the stock count that nothing binds (a row
 * another mod wrote, which the fill reserves) is left as it is. */
bool slot_value(uint32_t v) { return v >= CONTENT_N_STOCK && v < CONTENT_N_ROWS && content_slot_entry((uint8_t)v); }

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

/* ---- the record (content_record.h) --------------------------------------------------------------------------- */
using Place = RecordPlace;
using Reg = RecordReg;
using Entry = RecordEntry;

/* What a record file holds: ok with its entries (none when there is no file), or not ok when neither it nor its
 * backup can be read (content_record_load); then it is never written over and no save on that card loads until it is
 * moved away. */
struct Record {
    bool ok = true, restored = false;  /* restored: the backup was put back (and told on screen) */
    std::string err;
    std::vector<Entry> entries;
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

Record read_record(const std::string& path) {
    Record r;
    std::string note;
    r.ok = content_record_load(path, &r.entries, &r.err, &note);
    if (!note.empty()) {  /* the main file was unreadable and its backup was put back */
        say("WARNING: " + note);
        host_osd_push("Content record restored from its backup", 10000);
        r.restored = true;
        psx_mod_counter_add("content.save.record_restored", 1);
    }
    if (!r.ok) psx_mod_counter_add("content.save.record_unreadable", 1);
    return r;
}

/* Flushed to the disk and moved over the old file, then <record>.bak refreshed to it (content_record_save). A backup
 * that could not be refreshed (an unreadable one with no free name to move it to, say) is an ERROR, though the record
 * itself landed. */
bool write_record(const std::string& path, const std::vector<Entry>& entries, std::string* why,
                  const std::vector<Entry>* read) {
    if (!content_record_save(path, entries, why, read)) return false;
    if (!why->empty()) say("ERROR: the content record " + path + " was written, but " + *why);
    return true;
}

/* FNV-1a of the payload at p as the card holds it, over +000..+4E0 (what the checksum also sums, but for the spare
 * block) less the places this and dw_roster_saves.c put back at a load: +1B8..+1BB, +27C..+27F, +3ED and +3EE. The
 * registrations are left out too (the roster restores some at a load). With the checksum it is what an entry matches:
 * a byte sum alone collides. */
uint32_t payload_hash(uint32_t p) {
    uint8_t b[0x4E1];
    for (uint32_t o = 0; o < sizeof b; ++o) b[o] = psx_mod_read_byte(p + o);
    return content_payload_hash(b);  /* content_record.h: the 1.5 save converter computes the same */
}

/* The entry of the save at p in a record that reads (rec.ok): content_record_lookup, the record's own, else one its
 * .bak holds, read only. One lookup for the refusal, the load and Versus mode, so they never disagree. */
bool find_save(const std::vector<Entry>& es, const std::string& path, int slot, uint32_t p, Entry* out,
               bool* from_bak = nullptr) {
    bool bak = false;
    std::string err;
    const bool found = content_record_lookup(path, es, slot, psx_mod_read_word(p + P_CHECKSUM), payload_hash(p), out,
                                             &bak, &err);
    if (!err.empty())
        say("ERROR: slot " + std::to_string(slot) + "'s save has no entry in the content record and " + err);
    if (from_bak) *from_bak = bak;
    return found;
}

/* ---- the stamp (Ruling R11) --------------------------------------------------------------------------------------
 * The record entry this game came from (the save loaded, or the last one written), in the arena so savestates, rewind
 * and new sessions carry it: word 0 = 1 | card << 8 | slot << 16 (0: none), word 1 the checksum, word 2 the payload
 * hash. A save copies the raised and learned keys this session cannot set from that entry, as the record on disk
 * holds it (the stamped card's record, then .bak; another card's is only read). Once the entry has rotated out of
 * the record (four a slot), they are gone. */
constexpr uint32_t STAMP = A + CONTENT_OFF_SAVE_STAMP;

void stamp_set(int card, const Entry& e) {
    psx_mod_write_word(STAMP, 1u | (uint32_t)card << 8 | (uint32_t)e.slot << 16);
    psx_mod_write_word(STAMP + 4, e.checksum);
    psx_mod_write_word(STAMP + 8, e.payload);
}

void stamp_clear() { psx_mod_write_word(STAMP, 0); }

/* ITEMS_KEPT: the stamped entry's item lines that are not in the bag (a pack missing, no room, the rest of a capped
 * stack), in the arena so savestates, rewind and new sessions carry them with the stamp. Words 0-2: the stamp's words
 * it is tied to (set by the load that kept them, or re-tied by the save that carried them, so a line kept for want of
 * room is carried by every save after it); word 3: n; then n pairs {u8 index into the tied entry's items, u8 count
 * still to put back}. Not tied to the stamp (an older state, a new game): the stamped entry's lines whose key this
 * session lacks are carried instead. */
constexpr uint32_t KEPT = A + CONTENT_OFF_ITEMS_KEPT;
static_assert((CONTENT_ROWS_ITEMS_KEPT * CONTENT_STRIDE_ITEMS_KEPT - 16) / 2 >= CONTENT_RECORD_ITEMS_MAX,
              "ITEMS_KEPT holds a pair for every line an entry can have");
using KeptPairs = std::vector<std::pair<uint32_t, uint32_t>>;

void kept_clear() {
    for (uint32_t i = 0; i < 4; ++i) psx_mod_write_word(KEPT + 4 * i, 0);
}

void kept_set(const KeptPairs& pairs) {  /* tied to the stamp as it is now */
    for (uint32_t i = 0; i < 3; ++i) psx_mod_write_word(KEPT + 4 * i, psx_mod_read_word(STAMP + 4 * i));
    psx_mod_write_word(KEPT + 12, (uint32_t)pairs.size());
    for (size_t i = 0; i < pairs.size(); ++i) {
        psx_mod_write_byte(KEPT + 16 + 2 * (uint32_t)i, (uint8_t)pairs[i].first);
        psx_mod_write_byte(KEPT + 17 + 2 * (uint32_t)i, (uint8_t)pairs[i].second);
    }
}

bool kept_tied() {
    if (!(psx_mod_read_word(STAMP) & 1)) return false;
    for (uint32_t i = 0; i < 3; ++i)
        if (psx_mod_read_word(KEPT + 4 * i) != psx_mod_read_word(STAMP + 4 * i)) return false;
    return true;
}

/* An item line's parts ("<bag slot> <key> <count>"), and the line with another count. */
std::string item_key(const std::string& line) {
    std::istringstream in(line);
    std::string slot, key;
    in >> slot >> key;
    return key;
}

uint32_t item_count(const std::string& line) {
    const size_t sp = line.find_last_of(' ');
    return sp == std::string::npos ? 0 : (uint32_t)std::strtoul(line.c_str() + sp + 1, nullptr, 10);
}

std::string item_with(const std::string& line, uint32_t count) {
    return line.substr(0, line.find_last_of(' ') + 1) + std::to_string(count);
}

/* The kept lines of st, the tied entry (kept_tied: the stamped one), with the counts still to put back. */
std::vector<std::string> kept_lines(const Entry& st) {
    std::vector<std::string> out;
    const uint32_t n = std::min<uint32_t>(psx_mod_read_word(KEPT + 12), CONTENT_RECORD_ITEMS_MAX);
    for (uint32_t i = 0; i < n; ++i) {
        const uint32_t at = psx_mod_read_byte(KEPT + 16 + 2 * i), c = psx_mod_read_byte(KEPT + 17 + 2 * i);
        if (at < st.items.size() && c >= 1 && c <= 99) out.push_back(item_with(st.items[at], c));
    }
    return out;
}

/* The stamped entry, from the record of the card the stamp names (this card's, as read: es; the other card's read
 * only, content_record_read_only), record then .bak: its raised and learned strings. Empty when there is no stamp or
 * no such entry (said, with why: content_record_missing). */
Entry stamped_entry(const std::vector<Entry>& es, const std::string& path, int card) {
    const uint32_t w = psx_mod_read_word(STAMP);
    if (!(w & 1)) return {};
    const int scard = (int)(w >> 8 & 0xFF);
    const std::string spath = scard == card ? path : record_path(scard);
    std::string unread;
    const std::vector<Entry> other = scard == card ? std::vector<Entry>() : content_record_read_only(spath, &unread);
    Entry got;
    bool bak = false;
    std::string err;
    if (content_record_lookup(spath, scard == card ? es : other, (int)(w >> 16 & 0xFF), psx_mod_read_word(STAMP + 4),
                              psx_mod_read_word(STAMP + 8), &got, &bak, &err))
        return got;
    say("WARNING: " + content_record_missing(spath.empty() ? "memory card " + std::to_string(scard + 1) + "'s record"
                                                           : spath, unread, err));
    return {};
}

/* "<pack> <name> <name>..." strings of keys "<pack>:<type>/<name>", one per pack, in pack order. */
std::map<std::string, std::string> by_pack(const std::vector<std::string>& keys) {
    std::map<std::string, std::string> out;
    for (const std::string& k : keys) {
        const size_t colon = k.find(':'), slash = k.find('/');
        std::string& s = out[k.substr(0, colon)];
        s += (s.empty() ? k.substr(0, colon) : std::string()) + " " + k.substr(slash + 1);
    }
    return out;
}

/* The stamped entry's "<pack> <name>..." strings merged into the session's (by_pack's map): every name the session's
 * set lacks is carried, of a pack not loaded, of one that no longer has that Digimon or move, or of stock with no disc
 * catalog. A key the session can set was set when the save loaded, so the merge only adds what it cannot set: a pack
 * change never loses a save's progress (mods compatible with everything). */
void carry(std::map<std::string, std::string>* m, const std::vector<std::string>& stamped) {
    for (const std::string& s : stamped) {
        std::istringstream in(s);
        std::string pack, name;
        in >> pack;
        std::vector<std::string> have;
        const auto it = m->find(pack);
        if (it != m->end()) {
            std::istringstream h(it->second);
            for (h >> name; h >> name;) have.push_back(name);
        }
        while (in >> name)
            if (std::find(have.begin(), have.end(), name) == have.end()) {
                std::string& out = (*m)[pack];
                out += (out.empty() ? pack : std::string()) + " " + name;
                have.push_back(name);
            }
    }
}

/* content_record_flags with this session's packs: their ids, and those with a map folder refused at load. */
RecordFlags read_flags(const std::vector<std::string>& flags, const std::vector<std::string>& vars) {
    std::vector<std::string> ids, partial;
    for (const ContentPack& p : g_reg->packs) {
        ids.push_back(p.id);
        if (p.maps_refused) partial.push_back(p.id);
    }
    return content_record_flags(g_reg->calls, ids, partial, flags, vars);
}

/* A list's strings, the first CONTENT_RECORD_RAISED_MAX (256 packs: more than one record list holds) with an ERROR. */
std::vector<std::string> capped(const std::map<std::string, std::string>& m, int slot, const char* what,
                                const char* counter) {
    std::vector<std::string> out;
    for (const auto& kv : m) out.push_back(kv.second);
    if (out.size() > (size_t)CONTENT_RECORD_RAISED_MAX) {
        say("ERROR: slot " + std::to_string(slot) + "'s save has " + what + " of " + std::to_string(out.size()) +
            " packs; the record keeps the first " + std::to_string(CONTENT_RECORD_RAISED_MAX) + " by pack id");
        psx_mod_counter_add(counter, 1);
        out.resize((size_t)CONTENT_RECORD_RAISED_MAX);
    }
    return out;
}

/* A move slot as the record holds it, before it goes into guest memory: an index into a move list (0x2E..0x3D) or
 * empty (0xFF). */
bool move_slot(int m) { return (m >= 0x2E && m <= 0x3D) || m == 0xFF; }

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

/* ---- equipped pack moves (Part 9 spec section 4; dw_moves.h) ------------------------------------------------ */
constexpr uint32_t MOVE_DATA = 0x8012623Cu;            /* 16 B a technique; +4 its power (i16) */
constexpr uint32_t EQUIP = A + CONTENT_OFF_MOVE_EQUIP;  /* dw_moves.cpp's MOVE_EQUIP: three {u16 move index, u8 species,
                                                         * u8 pad} */

/* A record line, "<slot 0-2> <pack> <name>", and its move key "<pack>:move/<name>". */
std::string equip_line(int slot, const std::string& key) {
    return std::to_string(slot) + " " + key_pack(key) + " " + key.substr(key.find('/') + 1);
}
std::string line_key(const std::string& line, int* slot) {
    std::istringstream in(line);
    std::string pack, name;
    in >> *slot >> pack >> name;
    return pack + ":move/" + name;
}

/* The list index of the pack move key names in this session (dw_moves.h), or 0. */
uint32_t pack_move(const std::string& key) {
    for (uint32_t i = DW_MOVE_FIRST_EXTRA; i < dw_move_count(); ++i)
        if (const ContentMove* mv = dw_move_pack(i))
            if (mv->key == key) return i;
    return 0;
}

/* MOVE_EQUIP's spare bytes 12-15 (dw_moves.cpp uses 0-11; tools/gen_content_core.py): what the last load kept, for
 * the next save's carry. +12: the partner's species at that load; +13: bit `slot` set for each line it kept (its move
 * missing); +14: 1 + the slot holding Ruling M9's fill as it left it (0: none); +15: that slot's byte, the fill.
 * Cleared at every load and new game; savestates carry them with the stamp. */
constexpr uint32_t KEPT_EQUIP = EQUIP + 12;

/* The slots of record lines, as bits; the lowest slot of a nonzero set. */
unsigned line_slots(const std::vector<std::string>& lines) {
    unsigned bits = 0;
    for (const std::string& l : lines) {
        int slot = -1;
        line_key(l, &slot);
        if (slot >= 0 && slot <= 2) bits |= 1u << slot;
    }
    return bits;
}
int lowest(unsigned bits) { return bits & 1 ? 0 : bits & 2 ? 1 : 2; }

/* Ruling M9's move for species t with its learned bits at `learned` (a payload's +0x1BC, or the live partner's): the
 * first move of its row that is a stock move (0x00-0x39) with power and learned, else the first learned one without
 * power (controller ruling, fix round 1); 0xFF when none is learned. A row's 0x30 is learned as cell 0x2C and 0x39 as
 * 0x37: equipMove tests hasMove of the cell's id, then takes the row's 0x30 for 0x2C and 0x39 for 0x37
 * (game_menu.c:2324-2350). */
uint32_t fill_move(uint32_t t, uint32_t learned) {
    for (int any = 0; any < 2 && t < CONTENT_N_ROWS; ++any)
        for (uint32_t k = 0; k < 16; ++k) {
            const uint32_t m = dd_byte(t, 35 + k), b = m == 0x30 ? 0x2C : m == 0x39 ? 0x37 : m;
            if (m <= 0x39 && (any || psx_mod_read_half(MOVE_DATA + 16 * m + 4)) &&
                psx_mod_read_byte(learned + b / 8) >> (b & 7) & 1)
                return 0x2E + k;
        }
    return 0xFF;
}

/* Ruling M9: a card copy (payload p) whose slots 0-2 are all 0xFF while pack lines name `slots` gets fill_move in the
 * lowest of them (controller ruling, fix round 1), so a load without the pack, or the stock game, can fight and a
 * tournament intro does not wait on CONFIRM (docs/GAME.md 15.7), and a load with the pack puts the line's move back
 * over it: the loadout round-trips. */
void card_fill(uint32_t p, unsigned slots) {
    if (!slots) return;
    for (uint32_t s = 0; s < 3; ++s)
        if (psx_mod_read_byte(p + P_MOVES + s) != 0xFF) return;
    const uint32_t m = fill_move(psx_mod_read_word(p + P_TYPE), p + P_LEARNED);
    if (m != 0xFF) psx_mod_write_byte(p + P_MOVES + (uint32_t)lowest(slots), (uint8_t)m);
}

/* ---- registrations' pack moves (Part 9 Phase B, Ruling M7) ----------------------------------------------------------
 * REG_EQUIP row i: the pack moves registration i of SAVE_FILE copy 0 was made with, {u16 move index x 3 (0: none),
 * u32 stamp}, the stamp the FNV-1a of the registration's first 0x20 bytes in RAM as the row was set (at +6, so read
 * and written a byte at a time). Set by registerBattleData's wrap and a load, judged and spent by a save (a row whose
 * registration no longer hashes to it was made over by code that does not set rows). The record keeps each as a
 * registration_moves line stamped with the bytes as written to the card instead (the two stamps are never compared).
 * VS_EQUIP row card x 40 + i: Versus mode's copy of a card's registration i, for the lend (LendSource::Versus). */
constexpr uint32_t REG_EQUIP = A + CONTENT_OFF_REG_EQUIP, VS_EQUIP = A + CONTENT_OFF_VS_EQUIP;
constexpr uint32_t PARTNER_TYPE = 0x801557A8u, PARTNER_LEARNED = 0x80155800u;  /* PARTNER_ENTITY, its +0x58 */
static_assert(CONTENT_ROWS_REG_EQUIP == N_REGS && CONTENT_STRIDE_REG_EQUIP == 10 &&
              CONTENT_ROWS_VS_EQUIP == 2 * N_REGS && CONTENT_STRIDE_VS_EQUIP == 6, "REG_EQUIP and VS_EQUIP rows");

uint32_t reg_at(uint32_t copy, uint32_t i) { return copy + P_REGS + i * R_SIZE; }
uint32_t req_row(uint32_t i) { return REG_EQUIP + i * CONTENT_STRIDE_REG_EQUIP; }
uint32_t req_index(uint32_t i, uint32_t slot) { return psx_mod_read_half(req_row(i) + 2 * slot); }
uint32_t req_stamp(uint32_t i) {
    uint32_t h = 0;
    for (uint32_t k = 0; k < 4; ++k) h |= (uint32_t)psx_mod_read_byte(req_row(i) + 6 + k) << 8 * k;
    return h;
}
void req_set(uint32_t i, uint32_t slot, uint32_t index) { psx_mod_write_half(req_row(i) + 2 * slot, (uint16_t)index); }
void req_stamp_set(uint32_t i, uint32_t h) {
    for (uint32_t k = 0; k < 4; ++k) psx_mod_write_byte(req_row(i) + 6 + k, (uint8_t)(h >> 8 * k));
}
void req_clear(uint32_t i) {
    for (uint32_t k = 0; k < CONTENT_STRIDE_REG_EQUIP; ++k) psx_mod_write_byte(req_row(i) + k, 0);
}
bool req_any(uint32_t i) { return req_index(i, 0) || req_index(i, 1) || req_index(i, 2); }

/* A registration_moves line, "<reg> <slot> <stamp> <pack> <name>", and its parts. */
std::string reg_line(uint32_t reg, uint32_t slot, uint32_t stamp, const std::string& key) {
    char h[16];
    std::snprintf(h, sizeof h, "%08x", (unsigned)stamp);
    return std::to_string(reg) + " " + std::to_string(slot) + " " + h + " " + key_pack(key) + " " +
           key.substr(key.find('/') + 1);
}
std::string reg_line_key(const std::string& line, int* reg, int* slot, uint32_t* stamp) {
    std::istringstream in(line);
    std::string h, pack, name;
    in >> *reg >> *slot >> h >> pack >> name;
    *stamp = (uint32_t)std::strtoul(h.c_str(), nullptr, 16);
    return pack + ":move/" + name;
}

/* Ruling M8 for a carried line: of the stamped entry's lines, those the last load kept (KEPT_EQUIP) go on into *out
 * while still true: the partner is that species, this session lacks the move, no live pack move holds the slot, and
 * the slot's card byte is 0xFF, or is the fill that load left there. Anything else (a stock move equipped there, an
 * evolution) voids it as it voids an at-rest equip; what the other slots hold does not matter. S0: the card copy
 * before its stand-in, the live partner's. */
void carry_equipped(std::vector<std::string>* out) {
    const uint32_t kept = psx_mod_read_byte(KEPT_EQUIP + 1) & 7u;
    if (!kept) return;
    const int card = card_now();
    const std::string path = record_path(card);
    const Record rec = read_record(path);
    if (!rec.ok) return;
    const Entry st = stamped_entry(rec.entries, path, card);
    if (psx_mod_read_byte(KEPT_EQUIP) != (psx_mod_read_word(S0 + P_TYPE) & 0xFFu)) return;  /* an evolution since */
    const int fill_slot = (int)psx_mod_read_byte(KEPT_EQUIP + 2) - 1;
    unsigned taken = line_slots(*out);
    for (const std::string& l : st.moves_equipped) {
        int slot = -1;
        const std::string key = line_key(l, &slot);
        if (slot < 0 || slot > 2 || !(kept >> slot & 1) || taken >> slot & 1 || pack_move(key)) continue;
        const uint8_t now = psx_mod_read_byte(S0 + P_MOVES + (uint32_t)slot);
        if (now != 0xFF && !(slot == fill_slot && now == psx_mod_read_byte(KEPT_EQUIP + 3))) continue;
        out->push_back(l);
        taken |= 1u << slot;
    }
}

/* ---- the save ------------------------------------------------------------------------------------------------- */
struct Pending {
    bool on = false;
    Place partner, pstat4, pstat5;
    std::vector<Reg> regs;
    std::vector<std::string> items;  /* the card copy's pack stacks, stripped (content_items_strip) */
    std::string map;                 /* the record's map line: saved on a pack screen */
    std::vector<std::string> moves_equipped;  /* the pack moves equipped at rest, the card's slots 0xFF */
    std::vector<std::pair<uint32_t, std::string>> reg_moves;  /* REG_EQUIP's live moves: {reg * 3 + slot, key} */
};
Pending g_pending;

/* ---- pack screens (docs/GAME.md 9.3, 9.5) --------------------------------------------------------------------------
 * A card never names a pack row: a save there names its folder's [save] (content_map_save_spot), as dw_newmaps.c did
 * for its fixed rows until Part 8, and the record's map line says where the tamer stood. Only the payload fields it
 * rewrote are written (+04..+1C, worldPoop, +49A..+49D, +4DA..+4E0), which the roster's payload hash leaves out
 * (GAME.md 9.4), so its hash holds whichever hook runs first. */
constexpr uint32_t P_POS = 0x04u, P_PARTNER_POS = 0x14u, P_POOP = 0x24u, P_TILES = 0x4DAu;
constexpr uint32_t P_SCREEN = 0x49Au, P_PREV_SCREEN = 0x49Bu, P_EXIT = 0x49Cu, P_PREV_EXIT = 0x49Du;
constexpr uint32_t POOP_FREE = 0x00FFFFFFu;  /* what an eaten pile and the save default hold */
constexpr uint32_t TAMER_ENTITY = 0x8015576Cu;  /* posData at +4: location +0x78, rotation +0x70 (y the facing) */

int8_t tile_x(int32_t x) { return (int8_t)(x / 100 + 50 - (x < 0)); }  /* getModelTile */
int8_t tile_y(int32_t z) { return (int8_t)(50 - z / 100 - (z > 0)); }

/* The tamer at (x, y, z) in payload p, the partner 200 off by the facing as a warp places him (tamer.c
 * loadMapEntities), the waypoint bytes the tiles there with count and active 0 (Continue restores them). */
void place_tamer(uint32_t p, int32_t x, int32_t y, int32_t z, int32_t rot) {
    int32_t px = x, pz = z;
    if (rot <= 0x200 || rot > 0xE00) pz += 200;
    else if (rot <= 0x600) px += 200;
    else if (rot <= 0xA00) pz -= 200;
    else px -= 200;
    const int32_t v[6] = {x, y, z, px, y, pz};
    for (uint32_t i = 0; i < 3; ++i) {
        psx_mod_write_word(p + P_POS + 4 * i, (uint32_t)v[i]);
        psx_mod_write_word(p + P_PARTNER_POS + 4 * i, (uint32_t)v[3 + i]);
    }
    const uint8_t t[7] = {(uint8_t)tile_x(x), (uint8_t)tile_y(z), 0, 0, (uint8_t)tile_x(x), (uint8_t)tile_y(z), 0};
    for (uint32_t i = 0; i < 7; ++i) psx_mod_write_byte(p + P_TILES + i, t[i]);
}

/* A map key's folder, maps/<name>/, exists in its pack (loaded, so its id is in the registry). */
bool folder_there(const std::string& key) {
    const std::string pack = key_pack(key);
    for (const ContentPack& p : g_reg->packs)
        if (p.id == pack)
            return std::filesystem::is_directory(std::filesystem::u8path(p.root + "/" + p.folder + "/maps/" +
                                                                       key.substr(key.find('/') + 1)));
    return false;
}

/* The save's remap (the old dw_newmaps.c remap, its rows any bound pack row): piles on pack rows freed; a save on one names
 * its host, exit and spawn and leaves the map line in *line; a previous screen that is one becomes the screen; a host
 * named by an entrance's slot names stock exit 0 instead (the stock file has no such exit). */
void remap_map(std::string* line) {
    for (uint32_t i = 0; i < 100; ++i)
        if (content_map_entry(psx_mod_read_byte(S0 + P_POOP + 4 * i)))
            psx_mod_write_word(S0 + P_POOP + 4 * i, POOP_FREE);
    const int screen = psx_mod_read_byte(S0 + P_SCREEN);
    if (const ContentEntry* e = content_map_entry(screen)) {
        MapSaveSpot s;
        if (!content_map_save_spot(screen, &s)) {  /* the registry refuses such a folder: never reached */
            s.host_row = 2;                         /* MAYO03, the village (docs/GAME.md 3.1) */
            say("ERROR: " + e->key + " has no stock screen for a card: this save names MAYO03");
        }
        const uint32_t pos = psx_mod_read_word(TAMER_ENTITY + 4);
        const int facing = pos >= 0x80000000u && pos < 0x80200000u ? psx_mod_read_half(pos + 0x72) & 0xFFF : 0;
        const int32_t x = (int32_t)psx_mod_read_word(S0 + P_POS), z = (int32_t)psx_mod_read_word(S0 + P_POS + 8);
        if (x < -32768 || x > 32767 || z < -32768 || z > 32767) {  /* the record reads i16: keep the entry, not this */
            say("ERROR: " + e->key + ": the tamer stands at (" + std::to_string(x) + ", " + std::to_string(z) +
                "), outside a map line's range: this save's record has no map line and loads at the host");
            psx_mod_counter_add("content.save.map_unrecorded", 1);
        } else {
            *line = e->key + " - " + std::to_string(x) + " " + std::to_string(z) + " " + std::to_string(facing);
        }
        psx_mod_write_byte(S0 + P_SCREEN, (uint8_t)s.host_row);
        psx_mod_write_byte(S0 + P_EXIT, (uint8_t)s.exit);
        place_tamer(S0, s.x, s.y, s.z, s.facing);
    }
    if (content_map_entry(psx_mod_read_byte(S0 + P_PREV_SCREEN))) {  /* walked out, then saved next door */
        psx_mod_write_byte(S0 + P_PREV_SCREEN, psx_mod_read_byte(S0 + P_SCREEN));
        psx_mod_write_byte(S0 + P_PREV_EXIT, psx_mod_read_byte(S0 + P_EXIT));
    }
    for (uint32_t at : {P_SCREEN, P_PREV_SCREEN})
        if (content_map_entrance_slot(psx_mod_read_byte(S0 + at), psx_mod_read_byte(S0 + at + 2)))
            psx_mod_write_byte(S0 + at + 2, 0);
}

/* A bound slot value at a place, as its stand-in: the key held. */
Place take(uint32_t v, uint32_t s) {
    Place p;
    p.key = content_slot_entry((uint8_t)v)->key;
    p.stand_in = (int)s;
    return p;
}

/* ---- the load ------------------------------------------------------------------------------------------------- */
bool g_refusing;     /* Continue's copy 0 was refused: copy 1 is the same save */
bool g_error_menu;   /* the refusal's error box returns to the card choice */

/* The copy the game took: copy 0 when its stored checksum is its byte sum, else copy 1 (createSavegameChecksum,
 * main_menu.c:5004-5014; the compares at :3757-3776 and :4157-4166). */
uint32_t copy_taken() {
    uint32_t sum = 0;
    for (uint32_t o = 0; o < 0x4E4u; ++o) sum += psx_mod_read_byte(S0 + o);
    for (uint32_t o = 0; o < 0xA00u; ++o) sum += psx_mod_read_byte(S0 + P_REGS + o);
    return sum == psx_mod_read_word(S0 + P_CHECKSUM) ? S0 : S1;
}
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

void content_saves_savestate() {
    g_pending = {};
    g_refusing = g_error_menu = false;
}

void content_saves_flag_rows() {
    if (!g_reg) return;
    for (uint32_t i = 0; i < CONTENT_VAR_ROWS; ++i) {
        const uint8_t p = psx_mod_read_byte(var_row(i));
        const int bit = p ? content_flag_bit(p, var_name(i)) : -1;
        if (bit < 0) continue;
        content_flag_put(bit, psx_mod_read_word(var_row(i) + 4) != 0);
        for (uint32_t o = 0; o < CONTENT_VAR_ROW; o += 4) psx_mod_write_word(var_row(i) + o, 0);
        psx_mod_counter_add("content.save.flag_row_moved", 1);
    }
}

/* A name a loaded script uses as a flag is its bit (content_flags.h), never a row: a record line, `content var` and the
 * savestate above all route through here. */
bool content_var_get(const std::string& pack, const std::string& name, int32_t* value) {
    const int p = pack_index(pack), bit = p ? content_flag_bit(p, name) : -1;
    if (bit >= 0) return *value = content_flag_get(bit), true;
    const int at = p ? var_find(p, name) : -1;
    if (at < 0) return false;
    *value = (int32_t)psx_mod_read_word(var_row((uint32_t)at) + 4);
    return true;
}

bool content_var_set(const std::string& pack, const std::string& name, int32_t value, std::string* why) {
    const int p = pack_index(pack);
    if (!p) return *why = "no loaded pack " + pack, false;
    if (name.empty() || name.size() > CONTENT_VAR_NAME_MAX || !content_name_valid(name))
        return *why = "a name is 1-" + std::to_string(CONTENT_VAR_NAME_MAX) + " of a-z, 0-9 and _", false;
    if (const int bit = content_flag_bit(p, name); bit >= 0) return content_flag_put(bit, value != 0), true;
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
    remap_map(&g_pending.map);
    std::vector<std::string> unbound;
    g_pending.items = content_items_strip(S0, &unbound);  /* the card never holds a pack item (docs/GAME.md 17.1) */
    for (const std::string& u : unbound) say("ERROR: " + u);
    for (int s = 0; s < 3; ++s)  /* at rest their slot bytes are 0xFF (Ruling M8), on the card too */
        if (const ContentMove* mv = dw_move_pack((uint32_t)dw_move_equipped(s)))
            g_pending.moves_equipped.push_back(equip_line(s, mv->key));
    carry_equipped(&g_pending.moves_equipped);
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
    card_fill(S0, line_slots(g_pending.moves_equipped));  /* the species the card holds, after its stand-in */
    /* Registrations' pack moves (Ruling M7): a REG_EQUIP row counts while its registration hashes to its stamp; its
     * moves this session has become the record's lines (stamped with the bytes as written: content_save_record). */
    bool req_live[N_REGS] = {};
    for (uint32_t i = 0; i < N_REGS; ++i) {
        if (!req_any(i)) continue;
        if (req_stamp(i) != fnv(reg_at(S0, i), 0x20)) {  /* registered again where no wrap ran: stale */
            req_clear(i);
            continue;
        }
        for (uint32_t s = 0; s < 3; ++s)
            if (const ContentMove* mv = dw_move_pack(req_index(i, s)))
                g_pending.reg_moves.emplace_back(i * 3 + s, mv->key), req_live[i] = true;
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
        if (!old_read) old = read_record(record_path(card_now())).entries, old_read = true;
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
    for (uint32_t i = 0; i < N_REGS; ++i)  /* a pack Digimon's stand-in stays in RAM: the row follows it */
        if (req_live[i]) req_stamp_set(i, fnv(reg_at(S0, i), 0x20));
}

void content_registration_made(uint32_t slot) {
    if (!g_reg || slot >= N_REGS) return;
    const uint32_t r = reg_at(S0, slot);
    unsigned bits = 0;
    req_clear(slot);
    for (uint32_t s = 0; s < 3; ++s) {
        const uint32_t index = (uint32_t)dw_move_equipped((int)s);
        if (!dw_move_pack(index)) continue;
        req_set(slot, s, index);
        bits |= 1u << s;
    }
    if (!bits) return;
    /* Ruling M9: a registration of pack moves alone gets the fill in the lowest of their slots, so it fights where the
     * pack is missing; Versus mode with the pack puts the line's move back over it (content_versus) */
    bool empty = true;
    for (uint32_t s = 0; s < 3; ++s) empty = empty && psx_mod_read_byte(r + R_ID + 1 + s) == 0xFF;
    const uint32_t m = empty ? fill_move(psx_mod_read_word(PARTNER_TYPE), PARTNER_LEARNED) : 0xFF;
    if (m != 0xFF) psx_mod_write_byte(r + R_ID + 1 + (uint32_t)lowest(bits), (uint8_t)m);
    req_stamp_set(slot, fnv(r, 0x20));
    psx_mod_counter_add("content.save.registration_moves", 1);
}

void content_save_record(uint32_t ra) {
    if (!g_reg || !g_pending.on || (ra != RA_SLEEP_SYNC && ra != RA_MACHINE_SYNC)) return;
    Entry e;
    e.slot = (int)psx_mod_read_word(MEMORY_CARD_SLOT);
    e.checksum = psx_mod_read_word(S0 + P_CHECKSUM);
    e.payload = payload_hash(S0);
    for (const ContentPack& p : g_reg->packs) e.packs.push_back(p.id + " " + p.version);
    e.partner = g_pending.partner, e.pstat4 = g_pending.pstat4, e.pstat5 = g_pending.pstat5;
    e.regs = g_pending.regs;
    e.items = g_pending.items;
    e.map = g_pending.map;
    e.moves_equipped = g_pending.moves_equipped;
    unsigned reg_held[N_REGS] = {};  /* each line stamped with its registration as written (the card's bytes) */
    for (const auto& rm : g_pending.reg_moves) {
        const uint32_t i = rm.first / 3, s = rm.first % 3;
        e.registration_moves.push_back(reg_line(i, s, fnv(reg_at(S0, i), 0x20), rm.second));
        reg_held[i] |= 1u << s;
    }
    g_pending = {};
    for (uint32_t i = 0; i < CONTENT_VAR_ROWS; ++i) {
        const uint8_t p = psx_mod_read_byte(var_row(i));
        if (p && p <= g_reg->packs.size())
            e.vars.push_back(g_reg->packs[p - 1].id + " " + var_name(i) + " " +
                             std::to_string((int32_t)psx_mod_read_word(var_row(i) + 4)));
    }
    std::map<std::string, std::string> flags;  /* the set pack flags, one "<pack> <name>..." string per pack */
    for (const CallEntry& c : g_reg->calls)
        if (c.kind == CallKind::Flag && content_flag_get(c.bit)) {
            const std::string& pack = g_reg->packs[(size_t)c.pack - 1].id;
            std::string& s = flags[pack];
            s += (s.empty() ? pack : std::string()) + " " + c.var;
        }
    const int card = card_now();
    const std::string path = record_path(card);
    const Record rec = read_record(path);
    const std::vector<Entry>& all = rec.entries;
    /* Raised and learned: one string per pack from the arena's sets, plus every key this session cannot set carried
     * from the entry of the save this game came from (the stamp; carry above). */
    std::map<std::string, std::string> raised = by_pack(dw_content_raised_keys());
    std::map<std::string, std::string> learned = by_pack(dw_content_learned_keys());
    /* Items: the stamped entry's lines that are not in the bag are carried after the bag's own (ITEMS_KEPT above). */
    /* An unreadable record still has kept lines resolved, for the side file: stamped_entry then searches the .bak (or
     * the other card's record) read only. */
    std::vector<std::string> carried;
    const bool tied = kept_tied();
    uint32_t kept_lost = 0;  /* tied kept lines whose entry cannot be found: not carried */
    if (rec.ok || tied) {
        const Entry st = stamped_entry(all, path, card);
        if (rec.ok) {
            carry(&raised, st.raised);
            carry(&learned, st.moves_learned);
            /* registration lines this session cannot resolve, while their registration as written is the one they
             * were stamped with and no live line holds their slot */
            for (const std::string& l : st.registration_moves) {
                int i = -1, s = -1;
                uint32_t stamp = 0;
                const std::string key = reg_line_key(l, &i, &s, &stamp);
                if (i < 0 || i >= (int)N_REGS || s < 0 || s > 2 || reg_held[i] >> s & 1 || pack_move(key) ||
                    fnv(reg_at(S0, (uint32_t)i), 0x20) != stamp)
                    continue;
                e.registration_moves.push_back(l);
                reg_held[i] |= 1u << s;
            }
            /* flags: a pack not loaded is carried whole; a pack with maps refused, its names the table lacks (a loaded
             * pack's clear flag stays clear, a stale name stays gone) */
            const RecordFlags rc = read_flags(st.flags, {});
            for (const std::string& s : rc.unloaded) flags.emplace(s.substr(0, s.find(' ')), s);
            for (const std::string& k : rc.kept) {
                const std::string pack = k.substr(0, k.find(' '));
                std::string& s = flags[pack];
                s += (s.empty() ? pack : std::string()) + k.substr(pack.size());
            }
        }
        if (tied && st.slot >= 0) carried = kept_lines(st);
        else if (tied) kept_lost = std::min<uint32_t>(psx_mod_read_word(KEPT + 12), CONTENT_RECORD_ITEMS_MAX);
        else
            for (const std::string& l : st.items)
                if (!content_items_known(item_key(l))) carried.push_back(l);
    }
    if (kept_lost) psx_mod_counter_add("content.save.items_lost", kept_lost);
    if (kept_lost && rec.ok) {
        say("ERROR: slot " + std::to_string(e.slot) + "'s save carries none of the " + std::to_string(kept_lost) +
            " item lines kept from the save this game came from: that save's record entry is gone from the record and "
            "its .bak (rotated out), and the lines named their keys only there. They are lost");
        host_osd_push("Kept pack items lost: their record entry is gone", 10000);
    }
    e.raised = capped(raised, e.slot, "raised Digimon", "content.save.raised_over_limit");
    e.moves_learned = capped(learned, e.slot, "learned moves", "content.save.learned_over_limit");
    e.flags = capped(flags, e.slot, "pack flags", "content.save.flags_over_limit");
    /* The bag's 30 at most: carried ones go, the oldest first. Each save writes its bag's lines, then the carried ones,
     * and a load keeps lines in record order, so the newest kept lines lead the carried ones and the oldest end them. */
    if (e.items.size() + carried.size() > CONTENT_RECORD_ITEMS_MAX) {
        const size_t drop = e.items.size() + carried.size() - CONTENT_RECORD_ITEMS_MAX;
        say("ERROR: slot " + std::to_string(e.slot) + "'s save has " + std::to_string(e.items.size() + carried.size()) +
            " item lines; the record keeps " + std::to_string(CONTENT_RECORD_ITEMS_MAX) + ": the oldest " +
            std::to_string(drop) + " carried ones are dropped");
        host_osd_push("Record full: the oldest kept pack items are dropped", 10000);
        psx_mod_counter_add("content.save.items_over_limit", 1);
        carried.erase(carried.end() - (std::ptrdiff_t)drop, carried.end());
    }
    const size_t bag_lines = e.items.size();
    e.items.insert(e.items.end(), carried.begin(), carried.end());
    const bool had = std::any_of(all.begin(), all.end(), [&](const Entry& x) { return x.slot == e.slot; });
    if (rec.ok && e.empty() && !had) return;  /* nothing the stock card cannot say, nothing said before: no record */
    if (!rec.ok) {  /* never written over: the other slots' keys are in it. This save's go to a file of their own */
        const std::string side = path + ".slot" + std::to_string(e.slot) + ".toml";
        std::string why;
        const bool kept = content_record_save_new(side, {e}, &why);  /* one already there is moved aside, not lost */
        say("ERROR: the content record " + path + " cannot be read (" + rec.err + "): it is left as it is. Slot " +
            std::to_string(e.slot) + "'s keys " + (kept ? "are written to " + side + " instead: move the unreadable "
            "record away and rename that file to " + path + " to load this save with its pack Digimon"
            : "could not be written to " + side + " either (" + why + "): it holds stand-ins") +
            (kept_lost ? ". " + std::to_string(kept_lost) + " item lines kept from the save this game came from are "
                         "not in it: their record entry cannot be read. Keep the unreadable record (do not rename "
                         "over it or delete it): they are only there" : std::string()));
        host_osd_push(kept_lost ? "Record unreadable: keep it, kept pack items are in it"  /* not to be renamed over */
                      : kept ? "Content record unreadable: keys saved aside" : "Content record unreadable: keys not saved",
                      10000);
        psx_mod_counter_add(kept ? "content.save.recorded_aside" : "content.save.unrecorded", 1);
        return;
    }
    if (path.empty()) {
        say("ERROR: memory card " + std::to_string(card + 1) + " has no file, so slot " + std::to_string(e.slot) +
            "'s keys are not recorded: it loads with its stand-ins");
        psx_mod_counter_add("content.save.unrecorded", 1);
        return;
    }
    /* The slot keeps its three newest other entries (any of them may be the save the card still holds, after card
     * writes that failed) and this one (content_record_add; a 4th failed write in a row loses the oldest). */
    const std::vector<Entry> keep = content_record_add(all, e);
    std::string what = e.partner.key.empty() ? "" : " partner " + e.partner.key + " as " +
                                                     std::to_string(e.partner.stand_in) + ";";
    if (!e.pstat4.key.empty()) what += " pstat 4 " + e.pstat4.key + ";";
    if (!e.pstat5.key.empty()) what += " pstat 5 " + e.pstat5.key + ";";
    if (!e.regs.empty()) what += " " + std::to_string(e.regs.size()) + " registrations;";
    what += " " + std::to_string(e.vars.size()) + " variables; raised of " + std::to_string(e.raised.size()) +
            " packs; learned moves of " + std::to_string(e.moves_learned.size()) + " packs; flags of " +
            std::to_string(e.flags.size()) + " packs; " +
            std::to_string(e.items.size()) + " items (" + std::to_string(carried.size()) + " carried); " +
            std::to_string(e.moves_equipped.size()) + " equipped moves; " +
            std::to_string(e.registration_moves.size()) + " registration moves";
    char cs[16];
    std::snprintf(cs, sizeof cs, "%08x", (unsigned)e.checksum);
    std::string why;
    if (!write_record(path, keep, &why, &all)) {
        say("ERROR: the content record " + path + " could not be written (" + why + "): slot " +
            std::to_string(e.slot) + " loads with its stand-ins");
        psx_mod_counter_add("content.save.unrecorded", 1);
        return;
    }
    stamp_set(card, e);  /* this game now comes from the entry just written */
    KeptPairs pairs;     /* its carried lines follow its bag's */
    for (size_t j = 0; j < carried.size(); ++j) pairs.emplace_back((uint32_t)(bag_lines + j), item_count(carried[j]));
    kept_set(pairs);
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
        const uint32_t p = S0 + copy * 0xF00u;
        const std::string path = record_path(card_now());
        const Record rec = read_record(path);
        Entry found;
        const Entry* e = rec.ok && find_save(rec.entries, path, slot, p, &found) ? &found : nullptr;
        std::string toast, why;
        if (!rec.ok) {  /* whether this save needs a pack cannot be told */
            why = "the content record " + path + " cannot be read (" + rec.err + "); move it away to load the card as "
                  "it holds it";
            toast = "Not loaded: content record unreadable";
        } else if (e && !e->partner.key.empty() && (int)psx_mod_read_word(p + P_TYPE) == e->partner.stand_in) {
            why = missing(*e, e->partner.key, &toast);
            /* The key resolves, but its row may still be refused (another pack's override past 16 moves, no model
             * donor, every slot bound): bound now, as the load would, so a partner that cannot come back is refused
             * here, not loaded as its stand-in. A bind of a refused load is freed by the next sweep. */
            std::string bind_why;
            if (why.empty() && g_bind(e->partner.key, &bind_why) < 0) {
                why = "its partner " + e->partner.key + " cannot be given a slot: " + bind_why;
                toast = "Not loaded: partner cannot be bound";
                if (toast.size() + e->partner.key.size() + 3 <= 63) toast += " (" + e->partner.key + ")";
            }
        }
        if (why.empty()) return 0;  /* the stock compare runs */
        say("refused slot " + std::to_string(slot) + ": this save was not loaded: " + why + ". The memory card is "
            "unchanged.");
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
    vars_clear();  /* a new game or another save: only this save's variables, flags and raised keys */
    content_flags_clear();
    dw_content_raised_clear();
    dw_content_learned_clear();
    psx_mod_write_word(KEPT_EQUIP, 0);  /* the kept equipped lines (carry_equipped) are that save's too */
    for (uint32_t i = 0; i < N_REGS; ++i) req_clear(i);  /* and the registrations' pack moves */
    stamp_clear();  /* a new game, or a save with no entry, came from no entry */
    kept_clear();
    if (p != S0 && p != S1) return;
    const int slot = (int)psx_mod_read_word(MEMORY_CARD_SLOT);
    const uint32_t checksum = psx_mod_read_word(p + P_CHECKSUM);
    const std::string path = record_path(card_now());
    const Record rec = read_record(path);
    if (!rec.ok) {  /* Continue refused this; New Game over an unreadable record lands here */
        say("ERROR: the content record " + path + " cannot be read (" + rec.err + "): slot " + std::to_string(slot) +
            " loads as the card holds it");
        return;
    }
    const std::vector<Entry>& all = rec.entries;
    Entry found;
    bool from_bak = false;
    const Entry* e = find_save(all, path, slot, p, &found, &from_bak) ? &found : nullptr;
    if (!e) {
        if (std::any_of(all.begin(), all.end(), [&](const Entry& x) { return x.slot == slot; })) {
            say("WARNING: slot " + std::to_string(slot) + "'s save matches no entry of its content record (saved "
                "elsewhere since, or the record write did not finish): it loads as the card holds it, stand-ins included");
            psx_mod_counter_add("content.save.record_mismatch", 1);
            /* The player is told when the partner may be a pack Digimon's stand-in: an entry of this slot named one
             * whose stand-in is the species the save holds. */
            const int type = (int)psx_mod_read_word(p + P_TYPE);
            if (std::any_of(all.begin(), all.end(), [&](const Entry& x) {
                    return x.slot == slot && !x.partner.key.empty() && x.partner.stand_in == type;
                }))
                host_osd_push("Record mismatch: partner loaded as its stand-in", 10000);
        }
        return;
    }
    std::string done;
    /* Saved on a pack screen (record format 6): its row bound now (a record's map key binds at a load) and the tamer
     * put back where he stood, after find_save hashed the payload. The card names the host, so a screen that cannot
     * come back never blocks the load: he stands at the host and the log says why. */
    if (!e->map.empty()) {
        std::istringstream in(e->map);
        std::string key, arrival, why;
        int32_t x = 0, z = 0, facing = 0;
        in >> key >> arrival >> x >> z >> facing;
        const std::string pack = key_pack(key);
        int v = -1;
        if (!pack_index(pack)) why = "whose pack is not installed";
        else if (!g_reg->entries.count(key))  /* its folder still there: refused at load (the report says why) */
            why = "which the content pack " + pack + (folder_there(key) ? " refused at load" : " no longer has");
        else if ((v = content_map_bind(key, &why)) < 0) why = "which cannot be given a row (" + why + ")";
        if (v < 0) {
            say("slot " + std::to_string(slot) + ": saved on " + key + ", " + why + ": back at " +
                content_map_stock_key(psx_mod_read_byte(p + P_SCREEN)));
            psx_mod_counter_add("content.save.map_at_host", 1);
        } else {
            psx_mod_write_byte(p + P_SCREEN, (uint8_t)v);
            place_tamer(p, x, (int32_t)psx_mod_read_word(p + P_POS + 4), z, facing);  /* y: the card's (no y saved) */
            done += " map " + key + " -> " + std::to_string(v) + ";";
        }
    }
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
            if (move_slot(e->partner.moves[i]))
                psx_mod_write_byte(p + P_MOVES + (uint32_t)i, (uint8_t)e->partner.moves[i]);
    put(e->pstat4, p + P_PSTAT4, 1, "pstat 4");
    put(e->pstat5, p + P_PSTAT5, 1, "pstat 5");
    /* Flags: each set name to its bit, a vars line naming a current flag included (a card from before record format 7).
     * A loaded pack's name that is no longer one of its flags is dropped; a pack not loaded, and a name of a pack whose
     * maps were refused that the table lacks, are carried by the next save (its string in this entry, the stamp). */
    const RecordFlags rf = read_flags(e->flags, e->vars);
    for (const int b : rf.set) content_flag_put(b, true);
    if (!rf.dropped.empty()) {
        std::string names;
        for (const std::string& d : rf.dropped) names += (names.empty() ? "" : ", ") + d;
        const bool one = rf.dropped.size() == 1;
        say("WARNING: " + std::to_string(rf.dropped.size()) + (one ? " flag is" : " flags are") + " forgotten: no "
            "loaded script names " + (one ? "it as a flag" : "them as flags") + " any more (" + names.substr(0, 400) +
            (names.size() > 400 ? " ..." : "") + ")");
        psx_mod_counter_add("content.save.flag_dropped", (uint32_t)rf.dropped.size());
    }
    if (!rf.unloaded.empty() || !rf.kept.empty())
        say("WARNING: the flags of " + std::to_string(rf.unloaded.size()) + " packs that are not installed, and " +
            std::to_string(rf.kept.size()) + " of packs whose maps were refused at load, are not set; carried into the "
            "next save");
    /* Variables: the limits asserted (a hand-edited record could hold more); a pack that is not loaded keeps none. */
    uint32_t n = 0, dropped = 0;
    for (const std::string& v : rf.vars) {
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
    /* Raised: a key this session cannot set never blocks the load. It stays in the record, and the stamp lets the
     * next save copy it from this entry (carry). */
    uint32_t raised = 0, kept = 0;
    for (const std::string& r : e->raised) {
        std::istringstream in(r);
        std::string pack, name;
        uint32_t unset = 0;
        in >> pack;
        while (in >> name) {
            const bool set = dw_content_raise_key(pack + ":digimon/" + name);
            raised += set, unset += !set;
        }
        kept += unset;
        if (unset)
            say("WARNING: " + std::to_string(unset) + " raised Digimon of " + pack + " are not set: no such Digimon in "
                "this session" + (pack == "stock" || pack_index(pack) ? "" : " (the pack is not loaded)") +
                "; carried into the next save");
    }
    /* Learned moves past 63, the same way: a key with no such move in this session stays in the record. */
    uint32_t learned = 0, learned_kept = 0;
    for (const std::string& r : e->moves_learned) {
        std::istringstream in(r);
        std::string pack, name;
        uint32_t unset = 0;
        in >> pack;
        while (in >> name) {
            const bool set = dw_content_learn_key(pack + ":move/" + name);
            learned += set, unset += !set;
        }
        learned_kept += unset;
        if (unset)
            say("WARNING: " + std::to_string(unset) + " learned moves of " + pack + " are not set: no such move in "
                "this session; carried into the next save");
    }
    /* Equipped pack moves (record format 8): each back in its slot at rest (the payload's byte 0xFF over the card's,
     * Ruling M9's fill included; MOVE_EQUIP {index, the payload's species}) when this session has the move and the
     * partner can learn it by the rule. A move this session lacks leaves the slot as the card holds it, and the next
     * save carries its line (the stamp); one the partner cannot learn is dropped and stays learned. */
    uint32_t equips = 0, equips_kept = 0, equips_dropped = 0;
    const uint32_t ptype = psx_mod_read_word(p + P_TYPE);
    for (const std::string& l : e->moves_equipped) {
        int slot = -1;
        const std::string key = line_key(l, &slot);
        const uint32_t index = pack_move(key);
        const ContentMove* mv = index ? dw_move_pack(index) : nullptr;
        if (!mv) {
            ++equips_kept;
            psx_mod_write_byte(KEPT_EQUIP, (uint8_t)ptype);
            psx_mod_write_byte(KEPT_EQUIP + 1, (uint8_t)(psx_mod_read_byte(KEPT_EQUIP + 1) | 1u << slot));
            say("WARNING: equipped move " + key + " (slot " + std::to_string(slot) + ") is not put back: " +
                missing(*e, key) + "; the next save keeps its line while the slot stays as loaded");
            continue;
        }
        uint8_t row[16];
        for (uint32_t i = 0; i < 16; ++i) row[i] = ptype < CONTENT_N_ROWS ? dd_byte(ptype, 35 + i) : 0xFF;
        const ContentEntry* pe = slot_value(ptype) ? content_slot_entry((uint8_t)ptype) : nullptr;
        if (!content_move_learnable(*g_reg, g_reg->stock, *mv, (int)ptype, row, content_guest_effect_type(ptype),
                                    pe ? pe->key.c_str() : nullptr, content_moves_kept((int)ptype))) {
            ++equips_dropped;
            say("WARNING: equipped move " + key + " (slot " + std::to_string(slot) + ") is dropped: partner " +
                std::to_string(ptype) + " cannot learn it; it stays learned");
            continue;
        }
        psx_mod_write_byte(p + P_MOVES + (uint32_t)slot, 0xFF);
        psx_mod_write_word(EQUIP + 4u * (uint32_t)slot, index | (ptype & 0xFFu) << 16);
        ++equips;
    }
    /* Registrations' pack moves (record format 9): the entry matched this save, registrations included (its checksum
     * covers them), so each line this session resolves goes back into REG_EQUIP, stamped with the registration as it
     * now is in RAM; one it does not stays in the record (the next save carries it by its stamp). */
    uint32_t reg_moves = 0;
    for (const std::string& l : e->registration_moves) {
        int i = -1, s = -1;
        uint32_t stamp = 0;
        const uint32_t index = pack_move(reg_line_key(l, &i, &s, &stamp));
        if (!index || i < 0 || i >= (int)N_REGS || s < 0 || s > 2) continue;
        req_set((uint32_t)i, (uint32_t)s, index);
        req_stamp_set((uint32_t)i, fnv(reg_at(p, (uint32_t)i), 0x20));
        ++reg_moves;
    }
    /* Ruling M9 again when no pack move came back, kept or dropped (a restored one fights through the lend, and a fill
     * in its slot would void it): a pack partner's put() wrote the record's 0xFF over the card's fill */
    if (!equips && (equips_kept || equips_dropped)) card_fill(p, line_slots(e->moves_equipped));
    for (uint32_t s = 0; s < 3; ++s)  /* the fill as this load leaves it: in a kept line's slot (carry_equipped) */
        if (psx_mod_read_byte(KEPT_EQUIP + 1) >> s & 1 && psx_mod_read_byte(p + P_MOVES + s) != 0xFF) {
            psx_mod_write_byte(KEPT_EQUIP + 2, (uint8_t)(s + 1));
            psx_mod_write_byte(KEPT_EQUIP + 3, psx_mod_read_byte(p + P_MOVES + s));
        }
    /* Items: each line back into the payload's bag before the game copies it (after find_save hashed it). A line that
     * cannot go in never blocks the load: it is kept, and the next save carries it (Kept). */
    uint32_t items = 0, in_part = 0;
    KeptPairs items_kept;
    bool for_room = false;
    for (size_t i = 0; i < e->items.size(); ++i) {
        const std::string& l = e->items[i];
        std::string why, left;
        if (content_items_restore(p, l, &why, &left)) {
            ++items;
            continue;
        }
        if (left != l) ++items, ++in_part;  /* a capped stack took some */
        const std::string key = item_key(l), gone = content_items_known(key) ? "" : missing(*e, key);
        say("WARNING: item " + l + " is not put back whole: " + (gone.empty() ? why : gone) + "; \"" + left +
            "\" is kept for the next save");
        items_kept.emplace_back((uint32_t)i, item_count(left));
        for_room |= gone.empty();
    }
    /* Told on screen when a line waits (for room or for a free slot); one toast, so a restored record keeps its notice
     * in the combined text. No partner-refusal toast can have fired in this load: a refusal never
     * gets here, and the record-mismatch toast returned above. */
    if (for_room)
        host_osd_push(rec.restored ? "Record restored from backup; some pack items kept"
                                   : "Pack items kept for now: they come back next load", 10000);
    if (!items_kept.empty()) psx_mod_counter_add("content.save.items_kept", (uint32_t)items_kept.size());
    stamp_set(card_now(), *e);
    kept_set(items_kept);
    char cs[16];
    std::snprintf(cs, sizeof cs, "%08x", (unsigned)checksum);
    say("loaded slot " + std::to_string(slot) + " (checksum " + cs +
        (from_bak ? "; its entry from the record's backup" : "") + "):" + done + " " + std::to_string(n) +
        " variables; " + std::to_string(rf.set.size()) + " flags; " + std::to_string(raised) + " raised (" + std::to_string(kept) + " kept); " +
        std::to_string(learned) + " learned moves (" + std::to_string(learned_kept) + " kept); " +
        std::to_string(equips) + " equipped moves (" + std::to_string(equips_kept) + " kept, " +
        std::to_string(equips_dropped) + " dropped); " + std::to_string(reg_moves) + " of " +
        std::to_string(e->registration_moves.size()) + " registration moves; " +
        std::to_string(items) + " items (" + std::to_string(in_part) + " in part; " +
        std::to_string(items_kept.size()) + " lines kept); " +
        std::to_string(e->regs.size()) + " registrations keep their stand-ins until Versus mode reads "
        "them");
    psx_mod_counter_add("content.save.loaded", 1);
}

void content_versus(uint32_t buf) {
    if (!g_reg) return;
    const int card = card_now();  /* player 1 is card 1 (records 0-39), player 2 card 2 (docs/GAME.md 15.6) */
    for (uint32_t o = 0; o < N_REGS * CONTENT_STRIDE_VS_EQUIP; o += 2)  /* this card's rows: what it now says only */
        psx_mod_write_half(VS_EQUIP + (uint32_t)card * N_REGS * CONTENT_STRIDE_VS_EQUIP + o, 0);
    const uint32_t p = copy_taken();
    const int slot = (int)psx_mod_read_word(MEMORY_CARD_SLOT);
    const std::string path = record_path(card);
    const Record rec = read_record(path);
    if (!rec.ok) {
        say("ERROR: the content record " + path + " cannot be read (" + rec.err + "): Versus mode shows the stand-ins");
        return;
    }
    Entry found;
    const Entry* e = find_save(rec.entries, path, slot, p, &found) ? &found : nullptr;
    if (!e) return;
    std::string done;
    bool bound[N_REGS] = {}, keyed[N_REGS] = {};
    for (const Reg& g : e->regs) {
        const uint32_t r = buf + (uint32_t)g.index * R_SIZE;
        if (g.index >= 0 && g.index < (int)N_REGS) keyed[g.index] = true;
        if (psx_mod_read_byte(r + R_ID) != g.p.stand_in || fnv(r, 0x20) != g.hash) continue;  /* registered again */
        std::string why = missing(*e, g.p.key);
        const int v = why.empty() ? g_bind(g.p.key, &why) : -1;
        if (v < 0) {
            say("WARNING: Versus registration " + std::to_string(g.index) + " stays its stand-in: " + why);
            continue;
        }
        psx_mod_write_byte(r + R_ID, (uint8_t)v);
        for (size_t k = 0; k < 3 && k < g.p.moves.size(); ++k)
            if (move_slot(g.p.moves[k])) psx_mod_write_byte(r + R_ID + 1 + (uint32_t)k, (uint8_t)g.p.moves[k]);
        done += " " + std::to_string(g.index) + " " + g.p.key + " -> " + std::to_string(v) + ";";
        if (g.index >= 0 && g.index < (int)N_REGS) bound[g.index] = true;
        psx_mod_counter_add("content.save.versus_bound", 1);
    }
    if (!done.empty()) say("versus: slot " + std::to_string(slot) + "'s registrations" + done);
    /* Registrations' pack moves (Ruling M7): a line whose registration as written still hashes to its stamp and whose
     * move this session has and the fighter's species can learn: its slot 0xFF in the buffer (over the fill, if there)
     * and VS_EQUIP names the move, for the lend. Else the slot stays as the card holds it: the fill or a stock move.
     * Skipped whole: a registration whose bytes are still a stand-in's (a pack Digimon not bound above, or the
     * roster's tag not read back: the roster off), whose slots the stand-in's list renumbered. */
    std::string moves;
    for (const std::string& l : e->registration_moves) {
        int i = -1, s = -1;
        uint32_t stamp = 0;
        const std::string key = reg_line_key(l, &i, &s, &stamp);
        if (i < 0 || i >= (int)N_REGS || s < 0 || s > 2) continue;
        const uint32_t r = buf + (uint32_t)i * R_SIZE, w = reg_at(p, (uint32_t)i);
        if (fnv(w, 0x20) != stamp) continue;  /* registered again since */
        /* the roster's tag counts only while its hash is this registration's (restore_reg's rule): a stale one, left
         * by a re-registration with the roster off, is not a stand-in */
        const bool tagged = psx_mod_read_byte(w + 0x20) == 'R' && psx_mod_read_byte(w + 0x21) == 'V' &&
                            psx_mod_read_byte(r + R_ID) == psx_mod_read_byte(w + R_ID) &&
                            psx_mod_read_word(w + 0x26) == stamp;
        const uint32_t index = pack_move(key);
        const ContentMove* mv = index ? dw_move_pack(index) : nullptr;
        std::string why = (keyed[i] && !bound[i]) || tagged ? "its Digimon is still a stand-in"
                          : mv ? "" : missing(*e, key);
        const uint32_t t = psx_mod_read_byte(r + R_ID);
        if (why.empty()) {
            uint8_t row[16];
            for (uint32_t k = 0; k < 16; ++k) row[k] = t < CONTENT_N_ROWS ? dd_byte(t, 35 + k) : 0xFF;
            const ContentEntry* pe = slot_value(t) ? content_slot_entry((uint8_t)t) : nullptr;
            if (!content_move_learnable(*g_reg, g_reg->stock, *mv, (int)t, row, content_guest_effect_type(t),
                                        pe ? pe->key.c_str() : nullptr, content_moves_kept((int)t)))
                why = "Digimon " + std::to_string(t) + " cannot learn it";
        }
        if (!why.empty()) {
            say("WARNING: Versus registration " + std::to_string(i) + "'s move " + key + " (slot " + std::to_string(s) +
                ") fights as the card holds the slot: " + why);
            continue;
        }
        psx_mod_write_byte(r + R_ID + 1 + (uint32_t)s, 0xFF);
        psx_mod_write_half(VS_EQUIP + ((uint32_t)card * N_REGS + (uint32_t)i) * CONTENT_STRIDE_VS_EQUIP + 2u * (uint32_t)s,
                           (uint16_t)index);
        moves += " " + std::to_string(i) + "/" + std::to_string(s) + " " + key + ";";
        psx_mod_counter_add("content.save.versus_moves", 1);
    }
    if (!moves.empty()) say("versus: slot " + std::to_string(slot) + "'s registration moves" + moves);
}

std::string content_save_flags(bool set) {
    if (set) g_refusing = g_error_menu = true;  /* never g_pending: a save with nothing pending records no entry */
    return "refusing " + std::to_string(g_refusing) + " error_menu " + std::to_string(g_error_menu) + " pending " +
           std::to_string(g_pending.on) + "\n";
}

std::string content_save_log(size_t from) {
    std::lock_guard<std::mutex> lock(g_mu);
    return from < g_text.size() ? g_text.substr(from) : std::string();
}

std::string content_saves_record_path(int card) { return record_path(card); }
