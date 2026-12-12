/* Entrances into stock screens at run time, and pack screens on rotating rows (content_maps.h; docs/GAME.md 3.1-3.9,
 * 4.1). */
#include "content_maps.h"
#include "content_flags.h"
#include "content_items.h"
#include "content_mapscript.h"
#include "content_record.h"  /* content_fnv */
#include "content_registry.h"
#include "content_services.h"
#include "content_slots.h"

#include "cpu_state.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_moves.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>
#include <mutex>
#include <set>
#include <sstream>

int dw_content_key_value(const std::string& key);                  /* dw_content.cpp */
int dw_content_bind_key(const std::string& key, std::string* why);  /* dw_content.cpp */

namespace {

constexpr uint32_t MAP_ENTRIES = 0x801292D4u;      /* MapEntry[255], 16 B: filename[10], n8, n4, flags, ... */
constexpr uint32_t CURRENT_SCREEN_ID = 0x80134FFEu;  /* u16: op FB stores it, then calls loadMap(it) */
constexpr int ROWS = 255;
constexpr uint32_t WARPS_SIZE = 120, COLLISION_SIZE = 10000;  /* GAME.md 3.7, 3.9 */

std::vector<MapEntrance> g_entrances;

/* The row whose MAP is being read and written (a stock host's entrances, a pack screen's exits and warps), else -1:
 * a bind that finds the pool full then reclaims first (content_map_bind). */
int g_loading = -1;
struct Loading {
    explicit Loading(int row) { g_loading = row; }
    ~Loading() { g_loading = -1; }
};

std::string file_of(int row) {
    std::string s;
    for (uint32_t i = 0; i < 10; ++i) {
        const char c = (char)psx_mod_read_byte(MAP_ENTRIES + (uint32_t)row * 16 + i);
        if (!c) break;
        s += c;
    }
    return s;
}

/* stock:map/<FILE>, or stock:map/<FILE>.<row> when several rows use the file (the key rule). */
std::string host_key(int row) {
    const std::string f = file_of(row);
    int uses = 0;
    for (int r = 0; r < ROWS; ++r) uses += file_of(r) == f;
    return "stock:map/" + f + (uses > 1 ? "." + std::to_string(row) : "");
}

std::string guest_str(uint32_t at, size_t max) {
    std::string s;
    for (size_t i = 0; i < max; ++i) {
        const char c = (char)psx_mod_read_byte(at + (uint32_t)i);
        if (!c) break;
        s += c;
    }
    return s;
}

int16_t half(uint32_t at) { return (int16_t)psx_mod_read_half(at); }

}  // namespace

void content_maps_set_entrances(std::vector<MapEntrance> e) { g_entrances = std::move(e); }
void content_maps_add_entrance(MapEntrance e) { g_entrances.push_back(std::move(e)); }

std::string content_maps_path(int row) {
    if (row < 0 || row >= ROWS) return "";
    const std::string f = file_of(row);
    return f.empty() ? "" : "\\MAP\\MAP" + std::to_string(row / 15 + 1) + "\\" + f + ".MAP";
}

bool content_maps_host_read(uint32_t path_ptr) {
    if (g_entrances.empty()) return false;
    const int row = psx_mod_read_half(CURRENT_SCREEN_ID);
    bool named = false;
    for (const MapEntrance& e : g_entrances) named |= e.host_row == row;
    return named && guest_str(path_ptr, 48) == content_maps_path(row);
}

bool content_maps_stock_hash(int row, uint32_t* out) {
    const std::string p = content_maps_path(row);
    uint32_t size = 0;
    if (p.empty() || !psx_mod_read_disc_file(p.c_str(), nullptr, 0, &size) || !size) return false;
    std::vector<uint8_t> b(size);
    if (!psx_mod_read_disc_file(p.c_str(), b.data(), size, &size)) return false;
    *out = content_fnv(b.data(), size);
    return true;
}

bool content_maps_patch_host(uint32_t path_ptr, uint32_t buffer, uint32_t size, std::string* log) {
    const int row = psx_mod_read_half(CURRENT_SCREEN_ID);
    if (guest_str(path_ptr, 48) != content_maps_path(row)) return false;
    const Loading loading(row);
    std::vector<uint8_t> b(size);
    for (uint32_t i = 0; i < size; ++i) b[i] = psx_mod_read_byte(buffer + i);
    const uint32_t hash = content_fnv(b.data(), size);
    /* The offsets loadMap consumes (src/main/map.c:4039-4080): setup, n8 + n4 TIMs, objects if any TIM, entities,
     * collision. */
    const uint8_t n8 = psx_mod_read_byte(MAP_ENTRIES + (uint32_t)row * 16 + 10);
    const uint8_t n4 = psx_mod_read_byte(MAP_ENTRIES + (uint32_t)row * 16 + 11);
    const uint32_t at = 4u * (1u + n8 + n4 + (n8 || n4 ? 1u : 0u));
    const uint32_t ent = at + 8 <= size ? psx_mod_read_word(buffer + at) : ~0u;
    const uint32_t col = at + 8 <= size ? psx_mod_read_word(buffer + at + 4) : ~0u;
    const bool shaped = ent <= size && size - ent >= WARPS_SIZE && col <= size && size - col >= COLLISION_SIZE;
    const std::string host = host_key(row);
    bool changed = false;
    for (const MapEntrance& e : g_entrances) {
        if (e.host_row != row) continue;
        std::string why;
        char hx[64];
        if (hash != e.host_hash) {
            std::snprintf(hx, sizeof hx, "the file read hashes to %08x, not the stock %08x", hash, e.host_hash);
            why = hx;
        } else if (!shaped) {
            why = "its entity and collision blocks are not where the file's offsets say";
        } else if (e.slot < 0 || e.slot > 9) {
            why = "warp slot " + std::to_string(e.slot) + " is not 0-9";
        } else if (half(buffer + ent + 0x50 + (uint32_t)e.slot * 2) != -1) {
            why = "warp slot " + std::to_string(e.slot) + " is not empty (targetMap " +
                  std::to_string(half(buffer + ent + 0x50 + (uint32_t)e.slot * 2)) + ")";
        }
        for (const auto& [r, c] : e.cells)
            if (why.empty() && (r < 0 || r > 99 || c < 0 || c > 99))
                why = "cell [" + std::to_string(r) + ", " + std::to_string(c) + "] is outside 0-99";
        int target = e.target_row;
        if (why.empty() && !e.target_key.empty() && (target = content_map_bind(e.target_key, &why)) < 0)
            why = e.target_key + " has no row: " + why;  /* bound before targetMap is written, or not applied */
        if (!why.empty()) {
            psx_mod_counter_add("content.map.entrance_refused", 1);
            *log += "entrance " + e.key + " -> " + host + ": not applied: " + why + "\n";
            continue;
        }
        /* MapWarps: six parallel i16[10] arrays (GAME.md 3.7). */
        const int16_t fields[6] = {e.back_x, e.back_y, e.back_z, e.back_facing, (int16_t)target, (int16_t)e.target_exit};
        for (uint32_t k = 0; k < 6; ++k)
            psx_mod_write_half(buffer + ent + k * 0x14 + (uint32_t)e.slot * 2, (uint16_t)fields[k]);
        for (const auto& [r, c] : e.cells)  /* warp cell 110 + slot (GAME.md 3.9; src/main/tamer.c:695) */
            psx_mod_write_byte(buffer + col + (uint32_t)(c + r * 100), (uint8_t)(110 + e.slot));
        psx_mod_counter_add("content.map.entrance_applied", 1);
        *log += "entrance " + e.key + " -> " + host + ": applied, slot " + std::to_string(e.slot) + " to row " +
                std::to_string(target) + " exit " + std::to_string(e.target_exit) + "\n";
        changed = true;
    }
    return changed;
}

/* ---- Pack screens on rotating rows (content_maps.h) ------------------------------------------------------------- */
namespace {
namespace fs = std::filesystem;

constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t FIRST = CONTENT_MAP_FIRST, COUNT = CONTENT_N_MAP_SLOTS;  /* values 239-252 */
constexpr uint32_t MAPHEAD = 0x801B1D30u;     /* MAPHEAD_SCRIPT_BUFFER (docs/GAME.md 4.1) */
constexpr uint32_t SECTIONS = 0x65A8u;        /* MAPHEAD offset of pool index 0's section: table entry 256 */
constexpr uint32_t SECTION_MAX = CONTENT_MAP_SECTION_MAX;  /* the registry's limit: one place to change it */
static_assert(SECTIONS + 11 * SECTION_MAX <= 0x69A8u, "the 11 pool sections end within table entries 256-511 (0x65A8-0x69A7), before entry 512");
constexpr uint32_t CURRENT_SCREEN = 0x80134DA8u, PREVIOUS_SCREEN = 0x80134DA9u, TARGET_MAP = 0x80134DE0u;
constexpr uint32_t MAP_WARPS = 0x80138730u;   /* live: six i16[10], targetMap at +0x50 (GAME.md 3.7) */
constexpr uint32_t WORLD_POOP = 0x80138504u;  /* 100 x {u8 map, x, y; i8 size} (GAME.md 8.5) */
constexpr uint32_t POOP_FREE = 0x00FFFFFFu;   /* the save default: map, x, y 0xFF, size 0 */
constexpr uint32_t GET_SCRIPT = 0x80106218u;  /* getScript(u16 id) (src/main/script_interp.c:647-668) */
constexpr uint32_t ACTIVE_MAP_SCRIPT = 0x80134FC2u, MAP_SCRIPT_PTR = 0x80134FB4u;
constexpr uint32_t SCRIPT_MAX = 0x4000u;
constexpr uint32_t ENTITY_TABLE = 0x8012F344u, NPC_ENTITIES = 0x80155828u;  /* [2..9] map NPCs; 0x68 B, scriptId +0x65 */

const StockCatalog* g_stock;
const ContentRegistry* g_reg;
SlotTable g_pool;
bool g_filled;                                          /* the pool was reset this session: binds may run */
#ifdef DW_TEST_HOOKS
std::map<std::string, std::string> g_test_scripts;      /* `content map test-script`: pack screen key -> its tokens */
#endif
std::vector<std::vector<std::string>> g_warp_keys;      /* by entry index - 1: the pack screens its script warps to */

bool pool_row(uint32_t v) { return (v >= 239 && v <= 246) || (v >= 250 && v <= 252); }
uint32_t pool_index(uint32_t v) { return v <= 246 ? v - 239 : v - 242; }
uint32_t script_id(uint32_t v) { return v <= 246 ? 241 + (v - 239) : 249 + (v - 250); }
uint32_t slot_row_at(uint32_t v) { return A + CONTENT_OFF_MAP_SLOT_TABLE + (v - FIRST) * CONTENT_SLOT_ROW; }

void loud(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

const ContentValue* get(const ContentValue& t, const char* k) {
    if (!t.is_table()) return nullptr;
    const auto it = t.as_table().find(k);
    return it == t.as_table().end() ? nullptr : &it->second;
}
long long num(const ContentValue& t, const char* k, long long def) {
    const ContentValue* v = get(t, k);
    return v && v->is_integer() ? v->as_integer() : def;
}
std::string text(const ContentValue& t, const char* k) {
    const ContentValue* v = get(t, k);
    return v && v->is_string() ? v->as_string().str : "";
}
const ContentValue::array_type& list(const ContentValue& t, const char* k) {
    static const ContentValue::array_type none;
    const ContentValue* v = get(t, k);
    return v && v->is_array() ? v->as_array() : none;
}

/* A folder's files, read once a session (the plan fingerprint covers them: an edit on disk waits for the next launch).
 * Any thread: the sliver reads TFS bytes too. */
std::mutex g_files_mu;
std::map<std::string, std::vector<uint8_t>> g_files;
bool file_bytes(const std::string& path, std::vector<uint8_t>* out) {
    std::lock_guard<std::mutex> lock(g_files_mu);
    auto it = g_files.find(path);
    if (it == g_files.end()) {
        std::ifstream in(fs::u8path(path), std::ios::binary);
        if (!in) return false;
        it = g_files.emplace(path, std::vector<uint8_t>(std::istreambuf_iterator<char>(in),
                                                        std::istreambuf_iterator<char>())).first;
    }
    *out = it->second;
    return true;
}

/* The stock row of a stock:map key, or -1. */
int stock_row(const std::string& key) {
    if (!g_stock || key.compare(0, 10, "stock:map/")) return -1;
    const auto it = g_stock->map_rows.find(key.substr(10));
    return it == g_stock->map_rows.end() ? -1 : it->second;
}

uint32_t entry_index(const std::string& key) {
    for (size_t i = 0; i < g_pool.entries.size(); ++i)
        if (g_pool.entries[i]->key == key) return (uint32_t)i + 1;
    return 0;
}

int arrival_of(const ContentEntry& e, const std::string& name) {
    const std::vector<std::string> a = content_map_arrivals(e);
    const auto it = std::find(a.begin(), a.end(), name);
    return it == a.end() ? -1 : (int)(it - a.begin());
}

/* An exit's target: (row, exit number), row -1 when its pack screen could not be bound. bind: bind it now. */
std::pair<int, int> exit_target(const ContentValue& x, bool bind) {
    const std::string to = text(x, "to"), arrival = text(x, "arrival");
    if (!to.compare(0, 6, "stock:")) return {stock_row(to), std::atoi(arrival.c_str())};
    std::string why;
    const int row = bind ? content_map_bind(to, &why) : content_map_row(to);
    const ContentEntry* t = row >= 0 ? content_map_entry(row) : nullptr;
    return {row, t ? arrival_of(*t, arrival) : -1};
}

/* e's pack, 1-based in load order, as the call table names it (0: none). */
int pack_of(const ContentEntry& e) {
    for (size_t i = 0; i < g_reg->packs.size(); ++i)
        if (g_reg->packs[i].id == e.pack) return (int)i + 1;
    return 0;
}

/* The (screen key, character name) pairs `content map unbind-character` forces unplaced (test builds; else empty). */
std::set<std::pair<std::string, std::string>> g_unplaced;

/* Each record's placed type as row v's MAPHEAD section says (its SET_DIGIMONs, those inside an IF too), -1 for a
 * record it never places: guest memory, so a savestate's binding serves its own cast. */
std::vector<int> section_types(uint32_t v, size_t records) {
    std::vector<int> out(records, -1);
    const uint32_t sec = MAPHEAD + SECTIONS + SECTION_MAX * pool_index(v);
    for (uint32_t o = 0; o < SECTION_MAX;) {
        const uint8_t op = psx_mod_read_byte(sec + o);
        const uint32_t len = op == 0xFB ? 6 : op == 0x1E || op == 0x47 ? 4 : op == 0x5D || op == 0x46 ? 2 : op == 0x19 ? 12 : 0;
        if (!len) break;  /* FE 00, or a byte fill_row never writes */
        const uint8_t slot = psx_mod_read_byte(sec + o + 2);
        if (op == 0x47 && slot < records) out[slot] = psx_mod_read_byte(sec + o + 1);
        o += len;
    }
    return out;
}

/* SlotTable::fill: MAP_ENTRIES[v] and v's MAPHEAD section (content_maps.h). A character's Digimon binds here (a stock
 * key is its stock id); one that cannot is not placed, loudly, and the rest of the screen still binds. */
bool fill_row(uint32_t v, const ContentEntry& e, std::string* why) {
    std::vector<uint8_t> b;
    MapShape shape;
    std::string bad;
    if (!file_bytes(content_map_files(e).map_path, &b)) return *why = e.key + ": screen.map cannot be read", false;
    if (!(bad = content_map_shape(b.data(), b.size(), &shape)).empty())
        return *why = e.key + ": screen.map is not a built MAP: " + bad, false;
    /* Both files are read now and kept (file_bytes): a bound row's are in memory whenever the game asks for them. */
    std::vector<uint8_t> t;
    if (!file_bytes(content_map_files(e).tfs_path, &t)) return *why = e.key + ": screen.tfs cannot be read", false;
    if (!(bad = content_tfs_problem(t.data(), t.size(), shape.tiles)).empty())
        return *why = e.key + ": screen.tfs is not its MAP's built TFS: " + bad, false;
    if (psx_mod_read_half(MAPHEAD + 2 + 4 * v) != v)
        return *why = "MAPHEAD's section table has no entry for row " + std::to_string(v) + " where the stock one is", false;
    const ContentValue& d = e.data;
    const ContentValue* music = get(d, "music");
    const ContentValue none{ContentValue::table_type{}};
    const ContentValue& m = music ? *music : none;
    const int pack = pack_of(e);
    const auto value = [&](const MapCharacter& c) {
        std::string w;
        int t = g_unplaced.count({e.key, c.name}) ? -1 : dw_content_key_value(c.digimon);
        if (t < 0 && !g_unplaced.count({e.key, c.name})) t = dw_content_bind_key(c.digimon, &w);
        if (t < 0) {
            psx_mod_counter_add("content.map.character_unbound", 1);
            loud("ERROR: map " + e.key + ": character " + c.name + " (" + c.digimon + ") not placed: no slot");
        }
        return t;
    };
    const auto flag = [&](const std::string& n) { return content_call_find(g_reg->calls, pack, {CallKind::Flag, n}); };
    const std::vector<MapPlace> recs = content_map_places(e, shape, value, flag, &bad);
    const uint32_t at = SECTIONS + SECTION_MAX * pool_index(v);
    std::vector<uint8_t> s;
    if (bad.empty()) bad = content_map_section(v, script_id(v), at, (int)num(m, "variant", 0), (int)num(m, "font", 0), recs, &s);
    if (!bad.empty()) return *why = e.key + ": " + bad, false;
    for (size_t i = 0; i < s.size(); ++i) psx_mod_write_byte(MAPHEAD + at + (uint32_t)i, s[i]);
    psx_mod_write_half(MAPHEAD + 4 + 4 * v, (uint16_t)at);
    const uint32_t row = MAP_ENTRIES + 16 * v;  /* GAME.md 3.1 */
    const std::string name = "PK" + std::to_string(v);
    for (uint32_t i = 0; i < 10; ++i) psx_mod_write_byte(row + i, i < name.size() ? (uint8_t)name[i] : 0);
    const ContentValue* tod = get(d, "time_of_day");
    const bool day_night = !tod || !tod->is_boolean() || tod->as_boolean();
    const uint8_t tail[6] = {(uint8_t)shape.n8, (uint8_t)shape.n4,
                             (uint8_t)((num(m, "bank", 0) & 0x1F) | (day_night ? 0 : 0x40) | 0x80), 0, 0,
                             (uint8_t)num(d, "loading_name", 0)};
    for (uint32_t i = 0; i < 6; ++i) psx_mod_write_byte(row + 10 + i, tail[i]);
    return true;
}

/* SlotTable::scan (content_maps.h, WHAT HOLDS). A reserved row is not this table's: never counted, never broken. */
void (*g_add)(uint32_t, const char*, bool);
void hold(uint32_t v, const char* where) {
    if (v >= FIRST && v < FIRST + COUNT && !(psx_mod_read_byte(slot_row_at(v) + 6) & CONTENT_SLOT_RESERVED))
        g_add(v, where, true);
}
void scan_rows(void (*add)(uint32_t, const char*, bool)) {
    g_add = add;
    hold(psx_mod_read_half(CURRENT_SCREEN_ID), "the row loading (CURRENT_SCREEN_ID)");
    hold(psx_mod_read_byte(CURRENT_SCREEN), "CURRENT_SCREEN");
    hold(psx_mod_read_byte(PREVIOUS_SCREEN), "PREVIOUS_SCREEN");
    hold(psx_mod_read_byte(TARGET_MAP), "TARGET_MAP");
    for (uint32_t k = 0; k < 10; ++k) {
        const int16_t t = (int16_t)psx_mod_read_half(MAP_WARPS + 0x50 + 2 * k);
        if (t >= 0) hold((uint32_t)t, "a warp of the screen loading (MAP_WARPS)");
    }
    /* The pack screens the loading screen's script warps to: bound when its MAP was served, compiled by getScript
     * after this sweep (src/main/script_interp.c:2701) and at every talk while it stays. */
    const ContentEntry* here = slot_entry(g_pool, psx_mod_read_half(CURRENT_SCREEN_ID));
    const uint32_t i = here ? entry_index(here->key) : 0;
    for (const std::string& k : i ? g_warp_keys[i - 1] : std::vector<std::string>{}) {
        const int r = slot_of(g_pool, entry_index(k));
        if (r >= 0) hold((uint32_t)r, "a warp of the loading screen's script");
    }
}

/* The reclaim's holds (content_map_bind): what scan_rows holds but the live MAP_WARPS, which at a MAP read are still
 * the screen being left's, and in their place what the loading row names: its entrances' targets on a stock host,
 * its [[exit]]s and its script's warps for a pack screen. */
void scan_loading(void (*add)(uint32_t, const char*, bool)) {
    g_add = add;
    hold((uint32_t)g_loading, "the row loading");
    hold(psx_mod_read_half(CURRENT_SCREEN_ID), "the row loading (CURRENT_SCREEN_ID)");
    hold(psx_mod_read_byte(CURRENT_SCREEN), "CURRENT_SCREEN");
    hold(psx_mod_read_byte(PREVIOUS_SCREEN), "PREVIOUS_SCREEN");
    hold(psx_mod_read_byte(TARGET_MAP), "TARGET_MAP");
    const auto held = [](const std::string& k, const char* where) {
        const int r = slot_of(g_pool, entry_index(k));
        if (r >= 0) hold((uint32_t)r, where);
    };
    for (const MapEntrance& e : g_entrances)
        if (e.host_row == g_loading && !e.target_key.empty()) held(e.target_key, "an entrance of the host loading");
    const ContentEntry* here = g_loading >= 0 ? slot_entry(g_pool, (uint32_t)g_loading) : nullptr;
    if (!here) return;
    for (const ContentValue& x : list(here->data, "exit")) held(text(x, "to"), "an exit of the screen loading");
    for (const std::string& k : g_warp_keys[entry_index(here->key) - 1]) held(k, "a warp of the loading screen's script");
}

/* A sweep over t, then every freed row's MAP_ENTRIES row zeroed and its poop piles removed. */
std::vector<std::string> sweep(const SlotTable& t) {
    std::vector<uint32_t> before(COUNT);
    for (uint32_t v = FIRST; v < FIRST + COUNT; ++v) before[v - FIRST] = psx_mod_read_word(slot_row_at(v));
    std::vector<std::string> lines = slot_sweep(t);
    for (uint32_t v = FIRST; v < FIRST + COUNT; ++v) {
        if (!before[v - FIRST] || psx_mod_read_word(slot_row_at(v))) continue;
        for (uint32_t i = 0; i < 16; ++i) psx_mod_write_byte(MAP_ENTRIES + 16 * v + i, 0);  /* freed: the row is empty */
        for (uint32_t i = 0; i < 100; ++i)
            if (psx_mod_read_byte(WORLD_POOP + 4 * i) == v) psx_mod_write_word(WORLD_POOP + 4 * i, POOP_FREE);
    }
    return lines;
}

/* The script id's row, or -1. */
int row_of_script(uint32_t id) {
    if (id >= 241 && id <= 248) return (int)id - 2;
    if (id >= 249 && id <= 251) return (int)id + 1;
    return -1;
}

void serve_script_bytes(struct CPUState* cpu, uint16_t id, const std::vector<uint8_t>* b) {
    static const uint8_t k_empty[] = {0x08, 0, 0, 0, 0x08, 0, 0xFF, 0xFF, 0xFF, 0};  /* first body 8, {0, 8}, end, END */
    const uint32_t dst = psx_mod_read_word(MAP_SCRIPT_PTR);
    const uint8_t* p = b ? b->data() : k_empty;
    const size_t n = b ? b->size() : sizeof k_empty;
    for (size_t o = 0; o < n; ++o) psx_mod_write_byte(dst + (uint32_t)o, p[o]);
    psx_mod_write_half(ACTIVE_MAP_SCRIPT, b ? id : 0xFFFF);
    cpu->gpr[2] = dst;
}

/* getScript (a filter hook): SERVICE_SCRIPT_ID is the service talk (content_services.h), served afresh for the owner a
 * `service` left in SERVICE_OWNER_PSTAT, even while the id is active (the owner may differ from the last talk's).
 * Ids 241-251 are the pool rows' (content_maps.h), always answered here. A bound row's
 * script is compiled now; an unbound row's, or one that fails, is an empty section table (getScriptSection returns 0
 * for every section), said loudly: the stock body would read DG.SCN's table past its end. A key the session knows
 * with no value now (a pack screen with no row, a pack item that cannot bind) answers MAP_KEY_UNBOUND: only its
 * statement compiles to nothing, a WARN line each serve (content.map.script_skipped), and the rest is served. */
int map_get_script(struct CPUState* cpu, uint32_t) try {
    const uint16_t id = (uint16_t)cpu->gpr[4];
    if (id == SERVICE_SCRIPT_ID) {
        const int owner = psx_mod_read_byte(0x801BE031u + SERVICE_OWNER_PSTAT);  /* PSTATS (docs/GAME.md 4.7) */
        const std::vector<uint8_t> b = content_service_script(owner);
        serve_script_bytes(cpu, id, &b);
        psx_mod_counter_add("content.serve.service", 1);
        loud("script " + std::to_string(id) + ": service market_evolution served for talk section " + std::to_string(owner));
        return 1;
    }
    const int row = row_of_script(id);
    if (row < 0) return 0;
    const ContentEntry* e = g_filled ? content_map_entry(row) : nullptr;
#ifdef DW_TEST_HOOKS
    if (e && g_test_scripts.count(e->key)) {  /* `content map test-script`: the tokens assembled now, at the serve */
        std::vector<uint8_t> b;
        std::string w, tok;
        std::istringstream in(g_test_scripts[e->key]);
        while (in >> tok) {
            if (!tok.compare(0, 5, "flag:")) {
                const int f = content_call_find(g_reg->calls, pack_of(*e), {CallKind::Flag, tok.substr(5)});
                b.push_back((uint8_t)f), b.push_back((uint8_t)(f >> 8));
            } else if (!tok.compare(0, 5, "item:")) {
                const std::string k = tok.substr(5);
                b.push_back((uint8_t)(!k.compare(0, 6, "stock:") ? content_mapscript_offline(g_stock).item(k)
                                                                 : content_items_bind(k, &w)));
            } else {
                for (size_t i = 0; i + 1 < tok.size(); i += 2) b.push_back((uint8_t)std::stoul(tok.substr(i, 2), nullptr, 16));
            }
        }
        std::string hex;
        for (uint8_t c : b) hex += "0123456789abcdef"[c >> 4], hex += "0123456789abcdef"[c & 15];
        loud("script " + std::to_string(id) + ": test script served for " + e->key + ": " + hex);
        serve_script_bytes(cpu, id, &b);
        return 1;
    }
#endif
    std::string why = "row " + std::to_string(row) + " is not bound";
    MapScriptOut out;
    std::vector<uint8_t> src;
    if (e && file_bytes(content_map_files(*e).script_path, &src)) {
        MapKeyResolver keys = content_mapscript_offline(g_stock);
        const MapKeyResolver stock = keys;
        keys.item = [&](const std::string& k) {
            if (!k.compare(0, 6, "stock:")) return stock.item(k);
            std::string w;
            const int v = content_items_bind(k, &w);
            return v < 0 && content_items_known(k) ? MAP_KEY_UNBOUND : v;
        };
        keys.map_row = [&](const std::string& k) {
            if (!k.compare(0, 6, "stock:")) return stock.map_row(k);
            const int r = content_map_row(k);
            return r < 0 && entry_index(k) ? MAP_KEY_UNBOUND : r;
        };
        keys.arrival = [&](const std::string& k, const std::string& name) {
            const int r = content_map_row(k);
            const ContentEntry* t = r >= 0 ? content_map_entry(r) : nullptr;
            return t ? arrival_of(*t, name) : -1;
        };
        const int pack = pack_of(*e);
        /* a character not standing now (no slot, its `when` false at the load, or gone) answers MAP_KEY_UNBOUND, as
         * scriptIdToEntityId finds fighters only among the Digimon placed (src/main/script_value.c:143-146); for a row
         * not on view (none is asked for so far) the record's script id stands */
        keys.character = [&](const std::string& n) {
            const int sid = content_map_character_sid(*e, n);
            if (sid < 0 || psx_mod_read_half(CURRENT_SCREEN_ID) != (uint32_t)row) return sid;
            for (uint32_t i = 0; i < 8; ++i)
                if (psx_mod_read_word(ENTITY_TABLE + 8 + 4 * i) && psx_mod_read_byte(NPC_ENTITIES + 0x68 * i + 0x65) == sid)
                    return sid;
            return MAP_KEY_UNBOUND;
        };
        keys.call = [&](const CallUse& u) { return content_call_find(g_reg->calls, pack, u); };
        keys.flag_set = [&](const std::string& n) { return content_flag_get(content_flag_bit(pack, n)); };
        keys.item_name = [&](int v) {  /* as the game prints it: the arena's ITEM_PARA row, name first */
            std::string n;
            for (uint32_t i = 0; i < 20; ++i) {
                const char c = (char)psx_mod_read_byte(A + CONTENT_OFF_ITEM_PARA + (uint32_t)v * CONTENT_STRIDE_ITEM_PARA + i);
                if (!c) break;
                n += c;
            }
            return n;
        };
        const std::vector<MapChest> chests = content_map_chests(*e);
        const std::vector<MapPickup> pickups = content_map_pickups(*e);
        const std::vector<MapShop> shops = content_map_shops(*e);
        MapSpawns spawns;
        spawns.chests = &chests;
        spawns.pickups = &pickups;
        spawns.shops = &shops;
        if (content_mapscript_compile(std::string(src.begin(), src.end()), "script.txt", keys, &out, &why, spawns) &&
            out.bytes.size() <= SCRIPT_MAX) {
            for (const std::string& s : out.skipped) {
                psx_mod_counter_add("content.map.script_skipped", 1);
                loud("WARN: script " + std::to_string(id) + ": " + e->key + "'s " + s);
            }
            serve_script_bytes(cpu, id, &out.bytes);
            psx_mod_counter_add("content.serve.map_script", 1);
            return 1;
        }
        if (why.empty()) why = "over 0x4000 bytes";
        why = e->key + "'s script: " + why;
    }
    psx_mod_counter_add("content.map.script_failed", 1);
    loud("ERROR: script " + std::to_string(id) + ": " + why + "; an empty script is served");
    serve_script_bytes(cpu, id, nullptr);
    return 1;
} catch (...) {
    if ((uint16_t)cpu->gpr[4] != SERVICE_SCRIPT_ID && row_of_script((uint16_t)cpu->gpr[4]) < 0) return 0;
    psx_mod_counter_add("content.map.script_failed", 1);
    loud("ERROR: script " + std::to_string((uint16_t)cpu->gpr[4]) + ": an exception while compiling it; an empty "
         "script is served");
    serve_script_bytes(cpu, (uint16_t)cpu->gpr[4], nullptr);
    return 1;
}

}  // namespace

void content_maps_activate(const StockCatalog* stock, const ContentRegistry* reg, std::vector<std::string>* log) {
    g_stock = stock;
    g_reg = reg;
    g_filled = false;
    {
        std::lock_guard<std::mutex> lock(g_files_mu);
        g_files.clear();
    }
    g_pool = SlotTable{"map row", A + CONTENT_OFF_MAP_SLOT_TABLE, FIRST, COUNT, {}, fill_row, scan_rows};
    g_warp_keys.clear();
    g_unplaced.clear();
    std::vector<MapEntrance> doors;
    if (!reg) return content_maps_set_entrances({});
    std::map<std::string, std::vector<std::string>> arrivals;
    for (const auto& [key, e] : reg->entries)
        if (e.type && !std::strcmp(e.type->type, "map")) {
            g_pool.entries.push_back(&e);
            arrivals[key] = content_map_arrivals(e);
        }
    MapKeyResolver offline = content_mapscript_offline(stock, &arrivals);
    for (const ContentEntry* e : g_pool.entries) {
        std::vector<uint8_t> src;
        MapScriptOut out;
        std::string err;
        std::vector<std::string> warps;
        /* as getScript compiles it, but for the values bound (placeholders here): its characters and its pack's flags */
        offline.character = [&](const std::string& n) { return content_map_character_sid(*e, n); };
        const int pack = pack_of(*e);
        offline.call = [&](const CallUse& u) { return content_call_find(reg->calls, pack, u); };
        const std::vector<MapPickup> pickups = content_map_pickups(*e);
        const std::vector<MapShop> shops = content_map_shops(*e);
        if (!file_bytes(content_map_files(*e).script_path, &src))
            err = "script.txt cannot be read";
        else if (const std::vector<MapChest> chests = content_map_chests(*e);
                 content_mapscript_compile(std::string(src.begin(), src.end()), "", offline, &out, &err,
                                           MapSpawns{&chests, &pickups, &shops}))
            for (const std::string& k : out.map_keys)
                if (k.compare(0, 6, "stock:")) warps.push_back(k);
        if (!err.empty()) {  /* the load compiled it: a fault here is the port's, said loudly */
            log->push_back("map " + e->key + ": its script does not compile at activation (" + err + "): the screens "
                           "it warps to are not bound ahead of it");
            psx_mod_counter_add("content.map.activation_script_failed", 1);
        }
        g_warp_keys.push_back(warps);
        const auto& ents = list(e->data, "entrance");
        for (size_t i = 0; i < ents.size(); ++i) {
            const ContentValue& x = ents[i];
            MapEntrance m{};
            m.key = e->key;
            m.target_key = e->key;
            m.target_row = -1;
            const std::string host = text(x, "host");
            m.host_row = stock_row(host);
            m.slot = (int)num(x, "slot", -1);
            for (const ContentValue& c : list(x, "cells"))
                m.cells.emplace_back((int)c.as_array().at(0).as_integer(), (int)c.as_array().at(1).as_integer());
            const ContentValue* back = get(x, "back");
            if (back)
                m.back_x = (int16_t)num(*back, "x", 0), m.back_y = (int16_t)num(*back, "y", 0),
                m.back_z = (int16_t)num(*back, "z", 0), m.back_facing = (int16_t)num(*back, "facing", 0);
            m.target_exit = arrival_of(*e, text(x, "to"));
            const std::string file = host.size() > 10 ? host.substr(10, host.find('.', 10) - 10) : "";
            const bool hashed = stock && stock->map_hashes.count(file);
            if (m.host_row < 0 || !hashed) {
                log->push_back("entrance " + e->key + " -> " + host + ": not applied: the host's stock file hash is "
                               "unknown (it is read from the disc)");
                psx_mod_counter_add("content.map.entrance_refused", 1);
                continue;
            }
            m.host_hash = stock->map_hashes.at(file);
            doors.push_back(m);
        }
    }
    content_maps_set_entrances(doors);
}

std::string content_maps_fill() {
    /* The pool (content_maps.h): a pool row whose MAP_ENTRIES row is zero, or holds this port's "PK<row>" (a state's
     * binding from before this fill, unbound now), is free; every other row 239-252 is reserved. */
    std::vector<bool> used(FIRST + COUNT, false);
    std::string reserved;
    uint32_t free = 0;
    for (uint32_t v = FIRST; v < FIRST + COUNT; ++v) {
        const uint32_t row = MAP_ENTRIES + 16 * v;
        bool zero = true, ours = guest_str(row, 10) == "PK" + std::to_string(v);
        for (uint32_t i = 0; i < 16; ++i) zero = zero && !psx_mod_read_byte(row + i);
        if (ours)
            for (uint32_t i = 0; i < 16; ++i) psx_mod_write_byte(row + i, 0);
        used[v] = !pool_row(v) || !(zero || ours);
        if (used[v] && pool_row(v)) reserved += " " + std::to_string(v);
        free += !used[v];
    }
    slot_reset(g_pool, used);
    g_filled = true;
    return "map rows: " + std::to_string(free) + " free of 239-246, 250-252 for " + std::to_string(g_pool.entries.size()) +
           " pack screens" + (reserved.empty() ? "" : "; held by packages:" + reserved);
}

std::vector<std::string> content_maps_map_loaded() { return g_filled ? sweep(g_pool) : std::vector<std::string>{}; }

void content_maps_species(void (*add)(uint32_t, const char*, bool)) {
    if (!g_filled) return;
    for (uint32_t v = FIRST; v < FIRST + COUNT; ++v)
        if (pool_row(v) && psx_mod_read_word(slot_row_at(v)) && !(psx_mod_read_byte(slot_row_at(v) + 6) & CONTENT_SLOT_RESERVED))
            for (int t : section_types(v, 8))
                if (t >= 0) add((uint32_t)t, "a character of a bound pack screen", true);
}

#ifdef DW_TEST_HOOKS
std::string content_map_unbind_character_test(const std::string& key, const std::string& name) {
    const uint32_t i = entry_index(key);
    if (!i) return " refused: " + key + " is not a loaded pack screen";
    const std::vector<MapCharacter> cast = content_map_characters(*g_pool.entries[i - 1]);
    if (std::none_of(cast.begin(), cast.end(), [&](const MapCharacter& c) { return c.name == name; }))
        return " refused: " + key + " has no character " + name;
    g_unplaced.insert({key, name});
    const int v = content_map_row(key);  /* a bound row's section is written again now; else at its bind */
    std::string why;
    if (v >= 0 && !fill_row((uint32_t)v, *g_pool.entries[i - 1], &why)) return " refused: " + why;
    return v >= 0 ? " -> row " + std::to_string(v) + " refilled" : " -> at its bind";
}

std::string content_map_test_script(const std::string& key, const std::string& tokens) {
    if (!entry_index(key)) return " refused: " + key + " is not a loaded pack screen";
    if (tokens.empty()) return g_test_scripts.erase(key), " cleared";
    std::istringstream in(tokens);  /* what the serve cannot assemble is refused now, and nothing is kept */
    for (std::string tok; in >> tok;) {
        if (!tok.compare(0, 5, "flag:")) {
            if (content_call_find(g_reg->calls, pack_of(*g_pool.entries[entry_index(key) - 1]), {CallKind::Flag, tok.substr(5)}) < 0)
                return " refused: " + tok + ": " + key + "'s pack has no such flag";
        } else if (tok.compare(0, 5, "item:") &&
                   (tok.size() % 2 || tok.find_first_not_of("0123456789abcdefABCDEF") != std::string::npos)) {
            return " refused: " + tok + ": not whole hex bytes";
        }
    }
    g_test_scripts[key] = tokens;
    return " ok";
}
#endif

int content_map_row(const std::string& key) {
    if (!g_filled) return -1;
    const uint32_t i = entry_index(key);
    return i ? slot_of(g_pool, i) : -1;
}

const ContentEntry* content_map_entry(int row) { return g_filled && row >= 0 ? slot_entry(g_pool, (uint32_t)row) : nullptr; }

void content_map_picked_up(uint8_t v, int cx, int cy) {
    const uint32_t row = psx_mod_read_half(CURRENT_SCREEN_ID);
    const ContentEntry* e = pool_row(row) ? content_map_entry((int)row) : nullptr;
    if (!e) return;
    const ContentEntry* item = content_items_entry(v);  /* a pack value's key; a stock id's from the catalog */
    const std::string key = item ? item->key : g_stock && v < g_stock->items.size() ? "stock:item/" + g_stock->items[v] : "";
    for (const MapPickup& p : content_map_pickups(*e))
        if (p.once && p.item == key && content_pickup_cell(p.x, p.z) == std::make_pair(cx, cy)) {
            content_flag_put(content_flag_bit(pack_of(*e), p.flag), true);
            loud("pickup " + p.name + " of " + e->key + " taken: flag " + p.flag + " set");
        }
}

std::string content_map_key(int row) {
    const ContentEntry* e = content_map_entry(row);
    return e ? e->key : "";
}

int content_map_bind(const std::string& key, std::string* why) {
    if (!g_filled) return *why = "dw.content is inert", -1;
    const uint32_t i = entry_index(key);
    if (!i) return *why = key + " is not a loaded pack screen", -1;
    const int bound = slot_of(g_pool, i);
    if (bound >= 0) return bound;
    const auto free_row = [] {
        for (uint32_t v = FIRST; v < FIRST + COUNT; ++v)
            if (!psx_mod_read_word(slot_row_at(v)) && !(psx_mod_read_byte(slot_row_at(v) + 6) & CONTENT_SLOT_RESERVED))
                return true;
        return false;
    };
    bool any = free_row();  /* a free row: else the loud error, without reusing one */
    if (!any && g_loading >= 0) {
        /* A MAP read binds before the map-load sweep, while rows are still held by the screen being left (its exits,
         * its script's warps): sweep now holding what the loading row names instead, so its exits get rows. */
        SlotTable t = g_pool;
        t.scan = scan_loading;
        for (const std::string& l : sweep(t)) loud("reclaim for " + key + ": " + l);
        psx_mod_counter_add("content.map.rows_reclaimed", 1);
        any = free_row();
    }
    if (!any) {
        *why = "ERROR: map rows exhausted: " + key + " not bound";
        slot_log_once(*why);
        psx_mod_counter_add("content.map.rows_exhausted", 1);
        return -1;
    }
    const int v = slot_bind(g_pool, i, why);
    if (v < 0) slot_log_once("ERROR: " + key + " not bound: " + *why);
    return v;
}

bool content_map_save_spot(int row, MapSaveSpot* out) {
    const ContentEntry* e = content_map_entry(row);
    if (!e) return false;
    const ContentValue* save = get(e->data, "save");
    const auto& doors = list(e->data, "entrance");
    const ContentValue* from = save ? save : doors.empty() ? nullptr : &doors[0];
    const ContentValue* spot = from ? get(*from, save ? "spawn" : "back") : nullptr;
    if (!spot) return false;
    out->host_row = stock_row(text(*from, "host"));
    out->exit = save ? (int)num(*save, "exit", 0) : 0;
    out->x = (int)num(*spot, "x", 0), out->y = (int)num(*spot, "y", 0), out->z = (int)num(*spot, "z", 0);
    out->facing = (int)num(*spot, "facing", 0);
    return out->host_row >= 0;
}

bool content_map_entrance_slot(int host_row, int slot) {
    return std::any_of(g_entrances.begin(), g_entrances.end(),
                       [&](const MapEntrance& e) { return e.host_row == host_row && e.slot == slot; });
}

std::string content_map_stock_key(int row) { return file_of(row).empty() ? "" : host_key(row); }

std::string content_map_rows_text() {
    std::string out;
    for (uint32_t v = FIRST; v < FIRST + COUNT; ++v) {
        const uint32_t r = slot_row_at(v);
        const ContentEntry* e = g_filled ? slot_entry(g_pool, v) : nullptr;
        const bool reserved = psx_mod_read_byte(r + 6) & CONTENT_SLOT_RESERVED;
        if (!pool_row(v)) continue;
        out += "row " + std::to_string(v) + " " + (e ? e->key : reserved ? "reserved" : "free") + " refs " +
               std::to_string(psx_mod_read_half(r + 4)) + "\n";
    }
    return out;
}

namespace {
/* A bound row whose files cannot be served (content_maps.h, SERVING): never the disc's PK<row> path, which does not
 * exist and which loadMap cannot fail. The row becomes the stock MAYO03 for this load: its MAP_ENTRIES row is copied
 * (file name, TIM counts, flags: readMapTFS then reads MAYO03.TFS from the disc), the row's section stops after its
 * music (no cast placed: its records are not this file's), and MAYO03's disc file is served. */
bool serve_bound(const ContentEntry& entry, const std::string& ext, std::vector<uint8_t>* out, std::string* why);
bool serve_failed(int row, const std::string& ext, const std::string& why, std::vector<uint8_t>* out) {
    psx_mod_counter_add("content.map.serve_failed", 1);
    loud("ERROR: row " + std::to_string(row) + " (" + content_map_key(row) + "): its " + ext + " cannot be served: " +
         why + "; the stock MAYO03 loads in its place");
    for (uint32_t i = 0; i < 16; ++i)
        psx_mod_write_byte(MAP_ENTRIES + 16 * (uint32_t)row + i, psx_mod_read_byte(MAP_ENTRIES + 16 * 2 + i));
    const uint32_t sec = MAPHEAD + SECTIONS + SECTION_MAX * pool_index((uint32_t)row);
    psx_mod_write_byte(sec + 12, 0xFE);  /* after FB, the pstat and SET_BGM (fill_row) */
    psx_mod_write_byte(sec + 13, 0x00);
    psx_mod_write_half(A + CONTENT_OFF_CHAR_EQUIP, 0xFFFF);  /* no map id: its characters' moves are not this file's */
    const std::string path = "\\MAP\\MAP1\\MAYO03" + ext;
    uint32_t size = 0;
    out->clear();
    if (!psx_mod_read_disc_file(path.c_str(), nullptr, 0, &size) || !size) return false;
    out->resize(size);
    return psx_mod_read_disc_file(path.c_str(), out->data(), size, &size);
}
}  // namespace

bool content_maps_serve(uint32_t path_ptr, std::vector<uint8_t>* out) {
    if (!g_filled) return false;
    const std::string p = guest_str(path_ptr, 48);
    /* \MAP\MAP<row/15+1>\PK<row>.MAP or .TFS (buildMapPath, src/main/map.c:4101) */
    const size_t pk = p.rfind("\\PK");
    if (pk == std::string::npos || p.size() < pk + 8 || p.compare(0, 8, "\\MAP\\MAP")) return false;
    const std::string ext = p.substr(p.size() - 4);
    const int row = std::atoi(p.c_str() + pk + 3);
    const ContentEntry* e = content_map_entry(row);
    if (!e || p != "\\MAP\\MAP" + std::to_string(row / 15 + 1) + "\\PK" + std::to_string(row) + ext) return false;
    if (ext != ".MAP" && ext != ".TFS") return false;
    std::string why;
    const Loading loading(row);
    try {
        if (serve_bound(*e, ext, out, &why)) return true;
    } catch (const std::exception& x) {
        why = std::string("an exception: ") + x.what();
    } catch (...) {
        why = "an exception";
    }
    try {
        if (serve_failed(row, ext, why, out)) return true;
        loud("ERROR: row " + std::to_string(row) + ": MAYO03" + ext + " could not be read from the disc either");
    } catch (...) {
    }
    return false;
}

namespace {
/* The characters' `moves` (Part 9 Phase B): each placed record's moves[4] and movesPrio[4] (content_character_moves over
 * its species' arena row), and CHAR_EQUIP, written whole at every serve: this row's id, then each record's pack moves by
 * list index (0 none), which the fight's lend reads while the screen loaded is this row (content_move_lend.h). */
void serve_moves(const ContentEntry& e, int row, const MapShape& shape, const std::vector<int>& types, uint8_t* b) {
    uint16_t equip[CONTENT_STRIDE_CHAR_EQUIP / 2] = {(uint16_t)row};
    for (const MapCharacter& c : content_map_characters(e)) {
        const size_t r = (size_t)c.record;
        if (c.moves.empty() || r >= 8 || r >= types.size() || types[r] < 0 || types[r] >= (int)CONTENT_N_ROWS) continue;
        uint8_t live[16];
        for (uint32_t k = 0; k < 16; ++k)
            live[k] = psx_mod_read_byte(A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)types[r] * CONTENT_STRIDE_DIGIMON_DATA + 35 + k);
        uint8_t* at = b + shape.record_at[r];
        int16_t built[4], out[8];
        for (int j = 0; j < 4; ++j) built[j] = (int16_t)(at[0x34 + 2 * j] | at[0x35 + 2 * j] << 8);
        if (!content_character_moves(c, g_reg->stock, live, built, out)) continue;
        for (int j = 0; j < 8; ++j) at[0x2C + 2 * j] = (uint8_t)out[j], at[0x2D + 2 * j] = (uint8_t)((uint16_t)out[j] >> 8);
        for (size_t j = 0; j < c.moves.size(); ++j)
            for (uint32_t i = DW_MOVE_FIRST_EXTRA; i < dw_move_count() && c.moves[j].compare(0, 6, "stock:"); ++i)
                if (dw_move_pack(i) && dw_move_get(i)->key == c.moves[j]) {
                    equip[2 + r * 4 + j] = (uint16_t)i;
                    break;
                }
    }
    for (uint32_t i = 0; i < CONTENT_STRIDE_CHAR_EQUIP / 2; ++i)
        psx_mod_write_half(A + CONTENT_OFF_CHAR_EQUIP + 2 * i, equip[i]);
}

bool serve_bound(const ContentEntry& entry, const std::string& ext, std::vector<uint8_t>* out, std::string* why) {
    const ContentEntry* e = &entry;
    const MapFiles f = content_map_files(*e);
    if (ext == ".TFS")
        return file_bytes(f.tfs_path, out) || (*why = f.tfs_path + " cannot be read", false);
    if (!file_bytes(f.map_path, out)) return *why = f.map_path + " cannot be read", false;
    MapShape shape;
    if (!(*why = content_map_shape(out->data(), out->size(), &shape)).empty()) return *why = "not a built MAP: " + *why, false;
    uint8_t* b = out->data();
    /* each record's type as the row's section places it (bound at the row's bind, never here: SET_DIGIMON needs the
     * record's type to match, GAME.md 3.2), -1 for a record it does not place */
    const int row = content_map_row(e->key);
    const std::vector<int> types = section_types((uint32_t)row, shape.record_at.size());
    for (size_t i = 0; i < types.size(); ++i)
        b[shape.record_at[i]] = (uint8_t)types[i], b[shape.record_at[i] + 1] = (uint8_t)(types[i] >> 8);
    serve_moves(*e, row, shape, types, b);
    const auto put = [&](uint32_t field, uint32_t slot, int v) {  /* MapWarps field k of slot n (GAME.md 3.7) */
        b[shape.entities + field * 0x14 + slot * 2] = (uint8_t)v;
        b[shape.entities + field * 0x14 + slot * 2 + 1] = (uint8_t)(v >> 8);
    };
    const auto& arr = list(e->data, "arrival");
    for (uint32_t i = 0; i < arr.size() && i < 10; ++i) {
        const long long xyzf[4] = {num(arr[i], "x", 0), num(arr[i], "y", 0), num(arr[i], "z", 0), num(arr[i], "facing", 0)};
        for (uint32_t k = 0; k < 4; ++k) put(k, i, (int)xyzf[k]);
    }
    bool live[10] = {false};
    for (const ContentValue& x : list(e->data, "exit")) {
        const uint32_t slot = (uint32_t)num(x, "slot", 0);
        const auto [to, exit] = exit_target(x, true);
        if (slot > 9 || to < 0 || exit < 0) continue;
        put(4, slot, to);
        put(5, slot, exit);
        live[slot] = true;
    }
    for (const std::string& k : g_warp_keys[entry_index(e->key) - 1]) {  /* bound before getScript compiles them */
        std::string why;
        content_map_bind(k, &why);
    }
    for (uint32_t slot = 0; slot < 10; ++slot) {
        if (live[slot]) continue;
        put(4, slot, -1);
        put(5, slot, -1);
        for (uint32_t c = 0; c < 10000; ++c)  /* a warp cell reads targetMap unchecked: no cell leads to -1 */
            if (b[shape.collision + c] == 110 + slot) b[shape.collision + c] = 0x80;
    }
    return true;
}
}  // namespace

extern "C" int dw_content_map_tfs(int32_t row, uint8_t* buf, uint32_t cap, uint32_t* size) try {
    const ContentEntry* e = content_map_entry(row);
    if (!e) return 0;
    std::vector<uint8_t> b;
    const char* bad = !file_bytes(content_map_files(*e).tfs_path, &b) ? "cannot be read"
                      : b.size() > cap                                ? "is larger than the 21:9 edges' copy"
                                                                      : nullptr;
    if (bad) {
        psx_mod_counter_add("content.map.sliver_tfs_failed", 1);
        loud("ERROR: row " + std::to_string(row) + " (" + e->key + "): its screen.tfs " + bad + "; no 21:9 edges");
        return -1;
    }
    std::copy(b.begin(), b.end(), buf);
    *size = (uint32_t)b.size();
    return 1;
} catch (...) {
    psx_mod_counter_add("content.map.sliver_tfs_failed", 1);
    return -1;
}

PSX_MOD_CONSTRUCTOR(content_maps_register) {
    psx_mod_register_function_filter_plugin("dw.content", GET_SCRIPT, map_get_script);
}
