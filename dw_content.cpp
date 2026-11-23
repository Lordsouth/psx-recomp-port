/* dw.content -- the content system's always-on plugin (docs/INTERNALS.md 3.6, docs/CONTENT.md).
 *
 * dw.core's guarded patches point every reader of the species tables at one block of enhancement memory at
 * 0x9F000000 (tools/gen_content_core.py, content/dw_content_layout.inc). This plugin
 *   - at activation: allocates that block, reads the stock names from the disc, loads the packs folder into the
 *     immutable registry (content/content_registry.h) and computes the hash a savestate must match;
 *   - at initializeHeap's entry (or the first VBlank, for a session resumed from a savestate before it ran): fills
 *     the block's tables with the stock rows, then the Expanded Roster's rows when the roster is on
 *     (dw_roster_write_rows), then the packs' overrides, each merged row checked against the game's limits first;
 *   - after a savestate restore: checks that the block it brought back was filled with this session's packs.
 *
 * THE PLUGIN RULE. With Digimon World 1.5 in the plan (dw15_live, dw_dw15.c) it allocates nothing and does nothing.
 * On an executable that is not the stock one (CONTENT_STOCK_PROBE) it fills nothing and its hooks return at once.
 *
 * Stock rows come from guest RAM after the manifests' patches applied (that is what carries the roster's edits of
 * stock rows, its evolution wiring among them), 180 rows from each stock address: the bytes the stock game reads there
 * for any id, past a short table's end included. The four overlay tables come from their files on the disc, since
 * their overlays are not resident at the fill. Nothing here prints but the plan log lines, and no exception leaves a
 * callback. */
#include "content/content_registry.h"
#include "content/content_text.h"

#include "cpu_state.h"
#include "mod_plugins.h"
#include "psx_sha256.h"

#include "content/dw_content_layout.inc"
#include "dw_evolution.h"
extern "C" {
#include "dw_hook_count.h"
}

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <sstream>

extern "C" int dw15_live;                /* dw_dw15.c */
extern "C" int dw_roster_write_rows(void);  /* dw_roster.c: 1 when the roster's patches applied and its rows went in */

namespace {
namespace fs = std::filesystem;

constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t HEAP_INIT = 0x800EEBDCu;  /* initializeHeap: once, after the BSS clear, before any table reader */
constexpr uint32_t DD_ROW = CONTENT_STRIDE_DIGIMON_DATA;
constexpr uint32_t STOCK_RADIUS0 = CONTENT_SRC_DIGIMON_DATA + 24;  /* the old copy's DIGIMON_DATA[0].radius */

bool g_active;      /* the block is ours and the executable is not known to be another one */
bool g_filled;
uint16_t g_radius_seen;
ContentRegistry g_reg;
StockCatalog g_stock;
bool g_have_stock;
uint8_t g_hash[32];
std::mutex g_mu;    /* the debug command reads the texts below from the debug server's thread */
std::string g_text, g_fill_text;

void plan_log(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

std::string hex(const uint8_t* b, size_t n) {
    static const char d[] = "0123456789abcdef";
    std::string s;
    for (size_t i = 0; i < n; ++i) s += d[b[i] >> 4], s += d[b[i] & 15];
    return s;
}

/* identity = "contents" over the packs folder, the way the plan's fingerprint takes it (psxrecomp
 * mod_packages.cpp folder_content_sha256): sorted relative paths, each "<path>\0<size>\n<bytes>". It covers the asset
 * files the registry never parses, so a model changed on disk changes the hash. */
void folder_sha256(const std::string& dir, uint8_t out[32]) {
    psx_sha256_ctx c;
    psx_sha256_init(&c);
    std::error_code ec;
    const fs::path root = fs::u8path(dir);
    std::vector<std::pair<std::string, fs::path>> files;
    if (!dir.empty() && fs::is_directory(root, ec))
        for (fs::recursive_directory_iterator it(root, ec), end; !ec && it != end; it.increment(ec)) {
            if (!it->is_regular_file(ec)) continue;
            std::string rel;
            try {
                rel = it->path().lexically_relative(root).generic_u8string();
            } catch (...) {
                rel = "\\u?" + std::to_string(files.size());  /* a name with a lone surrogate: still hashed by bytes */
            }
            files.emplace_back(rel, it->path());
        }
    std::sort(files.begin(), files.end());
    std::vector<char> buf(1 << 16);
    for (const auto& [rel, path] : files) {
        const std::string head = rel + '\0' + std::to_string((uint64_t)fs::file_size(path, ec)) + '\n';
        psx_sha256_update(&c, (const uint8_t*)head.data(), head.size());
        std::ifstream in(path, std::ios::binary);
        while (in.read(buf.data(), (std::streamsize)buf.size()) || in.gcount() > 0)
            psx_sha256_update(&c, (const uint8_t*)buf.data(), (size_t)in.gcount());
    }
    psx_sha256_final(&c, out);
}

bool disc_sector(void*, uint32_t lba, char* out) { return psx_mod_read_disc_sectors(lba, 1, out) == 1; }

void copy_guest(uint32_t dst, uint32_t src, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(dst + i, psx_mod_read_byte(src + i));
}

/* n bytes of an overlay's table at vaddr, from the overlay's file (loaded at base, no header). */
bool copy_file(uint32_t dst, const char* path, uint32_t base, uint32_t vaddr, uint32_t n) {
    uint32_t size = 0;
    if (!psx_mod_read_disc_file(path, nullptr, 0, &size) || !size) return false;
    std::vector<uint8_t> buf(size);
    if (!psx_mod_read_disc_file(path, buf.data(), size, &size)) return false;
    for (uint32_t i = 0, at = vaddr - base; i < n && at + i < size; ++i) psx_mod_write_byte(dst + i, buf[at + i]);
    return true;
}

/* ---- overrides ------------------------------------------------------------------------------------------------
 * An override of stock content writes its fields into the stock row of the tables this task fills. Fields whose
 * tables a later task owns are listed as not applied yet, never taken silently. */
struct Num {
    const char* field;
    uint32_t off, stride, at, width;
    int bias;  /* the row is [id + bias]: ITEM_TAKE_DISTANCE is read at [type - 1] (partner.c:412) */
};
constexpr Num NUMS[] = {
    {"radius", CONTENT_OFF_DIGIMON_DATA, DD_ROW, 24, 2, 0},
    {"height", CONTENT_OFF_DIGIMON_DATA, DD_ROW, 26, 2, 0},
    {"drop_item", CONTENT_OFF_DIGIMON_DATA, DD_ROW, 33, 1, 0},
    {"drop_chance", CONTENT_OFF_DIGIMON_DATA, DD_ROW, 34, 1, 0},
    {"weight", CONTENT_OFF_RAISE, 28, 21, 1, 0},  /* RaiseData, include/dw/partner.h:6-22 */
    {"raise.energy_cap", CONTENT_OFF_RAISE, 28, 8, 1, 0},
    {"raise.energy_threshold", CONTENT_OFF_RAISE, 28, 9, 1, 0},
    {"raise.energy_usage", CONTENT_OFF_RAISE, 28, 10, 1, 0},
    {"raise.poop_timer", CONTENT_OFF_RAISE, 28, 12, 2, 0},
    {"raise.poop_size", CONTENT_OFF_RAISE, 28, 16, 1, 0},
    {"raise.favorite_food", CONTENT_OFF_RAISE, 28, 17, 1, 0},
    {"raise.sleep_cycle", CONTENT_OFF_RAISE, 28, 18, 1, 0},
    {"raise.favored_region", CONTENT_OFF_RAISE, 28, 19, 1, 0},
    {"raise.training_type", CONTENT_OFF_RAISE, 28, 20, 1, 0},
    {"raise.view_x", CONTENT_OFF_RAISE, 28, 22, 2, 0},
    {"raise.view_y", CONTENT_OFF_RAISE, 28, 24, 2, 0},
    {"raise.view_z", CONTENT_OFF_RAISE, 28, 26, 2, 0},
    {"raise.item_take_distance", CONTENT_OFF_ITEM_TAKE, 1, 0, 1, -1},
    {"gains.hp", CONTENT_OFF_EVO_GAINS, 14, 0, 2, 0},  /* EvoStatsGains, include/dw/evl.h:30-38 */
    {"gains.mp", CONTENT_OFF_EVO_GAINS, 14, 2, 2, 0},
    {"gains.off", CONTENT_OFF_EVO_GAINS, 14, 4, 2, 0},
    {"gains.def", CONTENT_OFF_EVO_GAINS, 14, 6, 2, 0},
    {"gains.speed", CONTENT_OFF_EVO_GAINS, 14, 8, 2, 0},
    {"gains.brains", CONTENT_OFF_EVO_GAINS, 14, 10, 2, 0},
    {"training_anims.offense", CONTENT_OFF_TRAIN_ANIM, 2, 0, 1, 0},
    {"training_anims.offense_hit_frame", CONTENT_OFF_TRAIN_ANIM, 2, 1, 1, 0},
    {"training_anims.mp", CONTENT_OFF_TRN2_ANIM, 2, 0, 1, 0},
    {"training_anims.mp_hit_frame", CONTENT_OFF_TRN2_ANIM, 2, 1, 1, 0},
};
/* The fields a later task writes: (prefix, owner). */
constexpr const char* LATER[][2] = {
    {"model", "Task 8"}, {"texture", "Task 8"}, {"voice", "Task 8"}, {"evolution", "a later task"},
    {"stats", "part 4"}, {"lifespan", "part 4"}, {"egg", "part 4"}, {"starter", "part 4"}, {"chart", "part 2"},
};
constexpr const char* LEVELS[] = {"fresh", "in_training", "rookie", "champion", "ultimate"};
constexpr const char* ATTRS[] = {"data", "vaccine", "virus"};
constexpr const char* SPECIALS[] = {"fire", "battle", "air", "earth", "ice", "mech", "filth"};

template <size_t N>
int index_of(const char* const (&names)[N], const std::string& s) {
    for (size_t i = 0; i < N; ++i)
        if (s == names[i]) return (int)i;
    return -1;
}

/* A move as written: a stock id, or a stock:move/<name> key (the loader checked the key exists). */
int move_id(const ContentValue& v) {
    if (v.is_integer()) return (int)v.as_integer();
    if (!v.is_string()) return -1;
    const std::string& k = v.as_string().str;
    const std::string pre = "stock:move/";
    if (k.compare(0, pre.size(), pre) != 0) return -1;
    const auto& m = g_stock.moves;
    const auto it = std::find(m.begin(), m.end(), k.substr(pre.size()));
    return it == m.end() ? -1 : (int)(it - m.begin());
}

struct Write {
    uint32_t addr;
    std::vector<uint8_t> bytes;
};

/* One stock Digimon's overrides as byte writes, or a refusal. The merged row is checked here: the loader checked
 * each field alone (docs/INTERNALS.md 3.6, Task 3). */
bool plan_entry(const ContentEntry& e, uint32_t id, std::vector<Write>* w, std::vector<std::string>* later,
                std::string* why) {
    const uint32_t row = A + CONTENT_OFF_DIGIMON_DATA + id * DD_ROW;
    const ContentValue* moves = nullptr;
    const ContentValue* finisher = nullptr;
    for (const auto& [field, ov] : e.overrides) {
        const ContentValue& v = ov.value;
        bool done = false;
        for (const Num& n : NUMS)
            if (field == n.field) {
                if ((int)id + n.bias < 0) return *why = field + ": no row for id " + std::to_string(id), false;
                const uint32_t at = A + n.off + (uint32_t)((int)id + n.bias) * n.stride + n.at;
                const int64_t x = v.as_integer();
                w->push_back({at, {(uint8_t)x}});
                if (n.width == 2) w->back().bytes.push_back((uint8_t)(x >> 8));
                done = true;
            }
        if (done) continue;
        if (field == "name") {
            uint8_t name[20] = {0};
            ContentError err;
            if (content_text_to_game(v.as_string().str.c_str(), name, sizeof name, &err) < 0)
                return *why = "name: " + err.message, false;
            w->push_back({row, std::vector<uint8_t>(name, name + 20)});
        } else if (field == "type") {
            w->push_back({row + 28, {(uint8_t)(index_of(ATTRS, v.as_string().str) + 1)}});
        } else if (field == "level") {
            w->push_back({row + 29, {(uint8_t)(index_of(LEVELS, v.as_string().str) + 1)}});
        } else if (field == "special") {
            std::vector<uint8_t> b(3, 0xFF);
            for (size_t i = 0; i < v.as_array().size() && i < 3; ++i)
                b[i] = (uint8_t)index_of(SPECIALS, v.as_array()[i].as_string().str);
            w->push_back({row + 30, b});
        } else if (field == "raise.hunger_hours") {
            std::vector<uint8_t> b(8, 0xFF);  /* -1 fills the unused ones (partner.h:7) */
            for (size_t i = 0; i < v.as_array().size() && i < 8; ++i) b[i] = (uint8_t)v.as_array()[i].as_integer();
            w->push_back({A + CONTENT_OFF_RAISE + id * 28, b});
        } else if (field == "moves") {
            moves = &v;
        } else if (field == "finisher") {
            finisher = &v;
        } else {
            const char* owner = "no table yet";
            for (const auto& l : LATER)
                if (field == l[0] || field.compare(0, std::strlen(l[0]) + 1, std::string(l[0]) + ".") == 0) owner = l[1];
            later->push_back(field + " (" + owner + ")");
        }
    }
    if (moves || finisher) {
        /* moves[16] (+35): tech ids with no holes, 0xFF empty; a finisher (0x3A-0x70) is always the last entry
         * (docs/GAME.md 6, DIGIMON_DATA). The merged list must fit the 16 bytes. */
        std::vector<int> list;
        int fin = -1;
        for (uint32_t i = 0; i < 16; ++i) {
            const uint8_t m = psx_mod_read_byte(row + 35 + i);
            if (m == 0xFF) break;
            list.push_back(m);
        }
        if (!list.empty() && list.back() >= 0x3A && list.back() <= 0x70) fin = list.back(), list.pop_back();
        if (moves) {
            list.clear();
            for (const auto& m : moves->as_array()) {
                const int id_ = move_id(m);
                if (id_ < 0) return *why = "moves: " + toml::format(m) + " is not a stock move", false;
                list.push_back(id_);
            }
        }
        if (finisher && (fin = move_id(*finisher)) < 0) return *why = "finisher: not a stock move", false;
        if (list.size() + (fin >= 0) > 16)
            return *why = std::to_string(list.size()) + " moves plus the finisher is more than the game's 16-entry "
                          "move list", false;
        std::vector<uint8_t> b(16, 0xFF);
        for (size_t i = 0; i < list.size(); ++i) b[i] = (uint8_t)list[i];
        if (fin >= 0) b[list.size()] = (uint8_t)fin;
        w->push_back({row + 35, b});
    }
    return true;
}

/* Every override of stock content, applied or refused whole; the lines go to the report. */
std::vector<std::string> apply_overrides() {
    std::vector<std::string> lines;
    for (const auto& [key, e] : g_reg.entries) {
        if (e.overrides.empty()) continue;
        std::string who;
        for (const auto& [f, ov] : e.overrides) who += (who.empty() ? "" : ", ") + f + " (" + ov.pack + ")";
        const std::string pre = "stock:digimon/";
        if (e.pack != "stock" || key.compare(0, pre.size(), pre) != 0) {
            lines.push_back("not applied: " + key + ": its rows come with slots (Task 7): " + who);
            continue;
        }
        const auto& d = g_stock.digimon;
        const auto it = std::find(d.begin(), d.end(), key.substr(pre.size()));
        if (!g_have_stock || it == d.end()) {
            lines.push_back("refused: " + key + ": no stock catalog from the disc to find its row: " + who);
            continue;
        }
        std::vector<Write> w;
        std::vector<std::string> later;
        std::string why;
        try {
            if (!plan_entry(e, (uint32_t)(it - d.begin()), &w, &later, &why)) {
                lines.push_back("refused: " + key + ": " + why + "; nothing of it applied: " + who);
                psx_mod_counter_add("content.override_refused", 1);
                continue;
            }
        } catch (const std::exception& ex) {
            lines.push_back("refused: " + key + ": " + ex.what() + ": " + who);
            continue;
        }
        for (const Write& x : w)
            for (size_t i = 0; i < x.bytes.size(); ++i) psx_mod_write_byte(x.addr + (uint32_t)i, x.bytes[i]);
        lines.push_back("applied: " + key + ": " + who);
        for (const std::string& l : later) lines.push_back("not applied yet: " + key + " " + l);
    }
    return lines;
}

/* ---- the fill ------------------------------------------------------------------------------------------------- */
/* The wide paths the native choosers read (Ruling B): row t holds the stock-format copy's row t-1 (int8 from[5],
 * to[6], rows 0-127 for types 1-128) with its non-negative ids in order and 0xFF after them; type 0 and types 129-254
 * have no path. Stock skips a -1 slot anywhere in a list, so dropping the holes keeps every answer. A negative id
 * other than -1 would index before the table in stock: no row the game reaches holds one, and none is carried. */
void fill_wide_paths() {
    const uint32_t wide = A + CONTENT_OFF_EVO_PATHS, sfmt = A + CONTENT_OFF_EVO_PATHS_STOCK;
    for (uint32_t t = 0; t < CONTENT_ROWS_EVO_PATHS; ++t) {
        uint8_t row[16];
        std::memset(row, 0xFF, sizeof row);
        if (t >= 1 && t <= CONTENT_ROWS_EVO_PATHS_STOCK) {
            const uint32_t src = sfmt + (t - 1) * CONTENT_STRIDE_EVO_PATHS_STOCK;
            for (uint32_t i = 0, n = 0; i < 5; ++i)
                if ((int8_t)psx_mod_read_byte(src + i) >= 0) row[n++] = psx_mod_read_byte(src + i);
            for (uint32_t i = 0, n = 8; i < 6; ++i)
                if ((int8_t)psx_mod_read_byte(src + 5 + i) >= 0) row[n++] = psx_mod_read_byte(src + 5 + i);
        }
        for (uint32_t i = 0; i < 16; ++i) psx_mod_write_byte(wide + t * CONTENT_STRIDE_EVO_PATHS + i, row[i]);
    }
}

void fill() {
    for (uint32_t o = 0; o < CONTENT_OFF_SLOT_BONES; o += 4) psx_mod_write_word(A + o, 0);
#define EXE_TABLE(T, rows) copy_guest(A + CONTENT_OFF_##T, CONTENT_SRC_##T, (rows) * CONTENT_STRIDE_##T)
    EXE_TABLE(EVO_REQ, CONTENT_N_STOCK);
    EXE_TABLE(RAISE, CONTENT_N_STOCK);
    EXE_TABLE(EVO_GAINS, CONTENT_N_STOCK);
    EXE_TABLE(ITEM_TAKE, CONTENT_N_STOCK);
    EXE_TABLE(EVOCHART, CONTENT_N_STOCK);
    EXE_TABLE(EVO_PATHS_STOCK, CONTENT_ROWS_EVO_PATHS_STOCK);
    EXE_TABLE(DIGIMON_DATA, CONTENT_N_STOCK);
    EXE_TABLE(SKELETONS, CONTENT_N_STOCK);
    EXE_TABLE(MMD_NAMES, CONTENT_N_STOCK);
    EXE_TABLE(ORIGINAL_TYPES, CONTENT_N_STOCK);
    EXE_TABLE(VBALL_SOUND, CONTENT_N_STOCK);
#undef EXE_TABLE
#define OVL_TABLE(T) \
    copy_file(A + CONTENT_OFF_##T, CONTENT_FILE_##T, CONTENT_FILE_BASE_##T, CONTENT_SRC_##T, \
              CONTENT_N_STOCK * CONTENT_STRIDE_##T)
    const bool ovl = OVL_TABLE(TRAIN_ANIM) && OVL_TABLE(TRN2_ANIM) && OVL_TABLE(STD_GLYPH) && OVL_TABLE(STD_ICONS);
#undef OVL_TABLE
    const int roster = dw_roster_write_rows();
    fill_wide_paths();
    const std::vector<std::string> lines = apply_overrides();
    for (uint32_t i = 0; i < 32; ++i) psx_mod_write_byte(A + CONTENT_OFF_REGISTRY_HASH + i, g_hash[i]);
    g_radius_seen = psx_mod_read_half(STOCK_RADIUS0);
    std::string t = std::string("filled: stock rows") + (roster ? ", the Expanded Roster's rows" : "") +
                    (ovl ? "" : "; an overlay table could not be read from the disc, its rows are zero") + "\n";
    for (const std::string& l : lines) t += l + "\n";
    plan_log(t.substr(0, t.size() - 1));
    std::lock_guard<std::mutex> lock(g_mu);
    g_fill_text = t;
}

void ensure_filled() {
    if (!g_active || g_filled) return;
    if (psx_mod_read_word(CONTENT_STOCK_PROBE) != CONTENT_STOCK_PROBE_WORD) {
        g_active = false;
        plan_log("not the stock executable (probe word changed): inert for this session");
        return;
    }
    g_filled = true;
    try {
        fill();
    } catch (...) {
        plan_log("the fill failed; the tables hold what was written so far");
    }
}

void content_activate() {
    std::lock_guard<std::mutex> lock(g_mu);
    g_active = g_filled = false;
    g_reg = {};
    g_text = g_fill_text = "";
    if (dw15_live) {
        g_text = "inert: Digimon World 1.5 is on\n";
        return;
    }
    const uint32_t block = psx_mod_alloc_guest_memory(CONTENT_ARENA_SIZE, 16);
    if (block != CONTENT_ARENA_BASE) {
        char b[160];
        std::snprintf(b, sizeof b, "the block came back at %08X, not %08X, where dw.core's patches point: disabled",
                      (unsigned)block, (unsigned)CONTENT_ARENA_BASE);
        g_text = std::string(b) + "\n";
        plan_log(b);
        return;
    }
    try {
        std::string err, source;
        g_have_stock = content_stock_from_iso(disc_sector, nullptr, &g_stock, &err) == 0;
        source = g_have_stock ? "stock keys from the disc (" + std::to_string(g_stock.digimon.size()) + " Digimon, " +
                                    std::to_string(g_stock.moves.size()) + " moves, " +
                                    std::to_string(g_stock.models.size()) + " models)"
                              : "stock keys unchecked: " + err;
        char path[1024] = {0};
        psx_mod_current_resource_path("packs", path, sizeof path);
        ContentReport rep;
        rep.stock_source = source;
        content_load(path, g_have_stock ? &g_stock : nullptr, &g_reg, &rep);
        uint8_t folder[32], cat[40];
        folder_sha256(path, folder);
        const uint64_t h = content_registry_hash(&g_reg);
        for (int i = 0; i < 8; ++i) cat[i] = (uint8_t)(h >> (8 * i));
        std::memcpy(cat + 8, folder, 32);
        psx_sha256_compute(cat, sizeof cat, g_hash);
        std::vector<char> text(16384);
        content_report_text(&rep, text.data(), text.size());
        char hb[24];
        std::snprintf(hb, sizeof hb, "%016llx", (unsigned long long)h);
        g_text = std::string("packs folder: ") + (path[0] ? path : "(none)") + "\n" + source + "\nregistry hash " + hb +
                 ", folder sha256 " + hex(folder, 32) + ", arena hash " + hex(g_hash, 8) + "\n" + text.data();
        g_active = true;
        plan_log(g_text.substr(0, g_text.size() && g_text.back() == '\n' ? g_text.size() - 1 : g_text.size()));
    } catch (const std::exception& ex) {
        g_text = std::string("the packs could not be loaded: ") + ex.what() + "\n";
        plan_log(g_text);
    }
}

void content_heap_entry(struct CPUState*, uint32_t) { ensure_filled(); }

void content_vblank() {
    if (!g_active) return;
    if (!g_filled) {
        if (psx_mod_game_started()) ensure_filled();
        return;
    }
    /* cheats.txt's "Shrink your own collision box" writes the old copy's DIGIMON_DATA[0].radius, which nothing reads
     * any more: carry a change of it into the live row. */
    const uint16_t r = psx_mod_read_half(STOCK_RADIUS0);
    if (r != g_radius_seen) {  /* a write since the last frame: the live row follows it, either way */
        psx_mod_write_half(A + CONTENT_OFF_DIGIMON_DATA + 24, r);
        g_radius_seen = r;
    }
}

/* A restored block brings its own rows and hash. The restore cannot be refused from here (the callback runs after it),
 * so a block from a different pack set, or one never filled, is refilled with this session's rows and reported:
 * the game never runs on the other set's rows. */
void content_savestate() {
    if (!g_active) return;
    if (psx_mod_read_word(CONTENT_STOCK_PROBE) != CONTENT_STOCK_PROBE_WORD) {
        g_active = false;
        return;
    }
    uint8_t h[32];
    for (uint32_t i = 0; i < 32; ++i) h[i] = psx_mod_read_byte(A + CONTENT_OFF_REGISTRY_HASH + i);
    g_filled = true;
    g_radius_seen = psx_mod_read_half(STOCK_RADIUS0);  /* the restored old copy's word is the baseline for the cheat */
    if (!std::memcmp(h, g_hash, 32)) return;
    psx_mod_counter_add("content.savestate_other_packs", 1);
    plan_log("this savestate was made with other content packs (hash " + hex(h, 8) + ", this session " +
             hex(g_hash, 8) + "): its species rows are replaced with this session's; content it names that these "
             "packs lack is not restored");
    try {
        fill();
    } catch (...) {
    }
}

/* ---- chooser_parity's harness (tools/verify_content.py) --------------------------------------------------------
 * `content evo +<hex>` appends partner states (the harness passes 1 KiB of arguments), `content evo run` hands them to
 * tickConditions' next entry (a hook with a CPU, on the emulation thread), which calls the chooser for each twice
 * through the guest's own dispatch, as tickConditions' jal does: first with the replacements switched off
 * (dw_evo_native_off: the stock body runs, over the arena's rows laid on the stock tables, lay_stock_rows), then on.
 * `content evo @<from>` pages the answers: "busy", or "done <n>"
 * and the answers from <from> on.
 *   A state, 38 B: u8 chooser (1 Fresh, 2 In-Training, 3 Rookie, 4 Champion; +0x80: the stock half reads the stock
 *   tables as they are, lay_stock_rows skipped), u8 species, i16 hp, mp, off, def, speed,
 *   brains (as stored), care mistakes, weight, discipline, happiness, battles, evoTimer, u32 learnedMoves[2], u32
 *   raised pattern (raised_bit).
 *   An answer, 13 B: u32 stock $v0, u32 native $v0, u8 flags (1 a replacement handled the native call, 2 one handled
 *   the stock call, 4 the stock call left evoTimer 0, 8 the native one did, 0x10 the stock half was not exact:
 *   lay_stock_rows), u32 guest cycles the stock call ran. */
constexpr uint32_t TICK_CONDITIONS = 0x800A8F38u;
constexpr uint32_t P_BASE = 0x801557E0u, P_MOVES = 0x80155800u, PARA = 0x80138460u, SCRIPT_STATE = 0x80134FB8u;
constexpr uint32_t V0_IN = 0x7FFF8123u;  /* Fresh's fall-through returns the caller's $v0, as an int16: 0x8123 */
constexpr size_t EVO_STATE = 38, EVO_ANSWER = 13;
std::mutex g_evo_mu;
std::vector<uint8_t> g_evo_queue;
std::string g_evo_answers;
bool g_evo_busy;

int raised_bit(uint32_t pattern, int32_t s) {
    if (pattern == 0 || pattern == 0xFFFFFFFFu) return (int)(pattern & 1u);
    return (int)((((uint32_t)(s + 1) * 2654435761u) ^ pattern) >> 16 & 1u);
}

void evo_apply(const uint8_t* s) {
    static const uint32_t at[12] = {P_BASE + 0x10, P_BASE + 0x12, P_BASE, P_BASE + 2, P_BASE + 4, P_BASE + 6,
                                    PARA + 0x52, PARA + 0x42, PARA + 0x28, PARA + 0x2A, PARA + 0x54, PARA + 0x56};
    for (int i = 0; i < 12; ++i) psx_mod_write_half(at[i], (uint16_t)(s[2 + 2 * i] | s[3 + 2 * i] << 8));
    for (int i = 0; i < 8; ++i) psx_mod_write_byte(P_MOVES + i, s[26 + i]);
}

/* The stock half's tables. The stock chooser bodies are unpatched (gen_content_core.py EXCLUDE), so they read the
 * stock addresses, which have no roster row; the build that shipped them read the arena. So for the call only, the
 * rows the call reads are copied from the arena over the stock addresses: the path row of `species` (stock format,
 * the arena's EVO_PATHS_STOCK copy) and the EVO_REQ row of each target in it. Data only, restored right after; nothing
 * else runs inside this synchronous batch. Rows past a stock table's end overwrite what follows it in the executable
 * (EVO_REQ row 96 and up reaches the stock path table): returns false when a target's EVO_REQ row overlaps the path
 * row, and the stock half of that state is not exact. Ids above 127 have no stock-format row. */
struct Laid {
    int n = 0;
    struct { uint32_t at, len; uint8_t keep[28]; } r[7];
};

void lay(Laid* l, uint32_t dst, uint32_t src, uint32_t len) {
    auto& e = l->r[l->n++];
    e.at = dst, e.len = len;
    for (uint32_t i = 0; i < len; ++i) e.keep[i] = psx_mod_read_byte(dst + i);
    copy_guest(dst, src, len);
}

bool lay_stock_rows(uint32_t species, int which, Laid* l) {
    if (which < 2 || which > 4 || species < 1 || species > CONTENT_ROWS_EVO_PATHS_STOCK) return true;
    const uint32_t row = (species - 1) * CONTENT_STRIDE_EVO_PATHS_STOCK;
    const uint32_t path = CONTENT_SRC_EVO_PATHS_STOCK + row, path_src = A + CONTENT_OFF_EVO_PATHS_STOCK + row;
    bool exact = true;
    for (uint32_t i = 0; i < 6; ++i) {
        const int8_t t = (int8_t)psx_mod_read_byte(path_src + 5 + i);
        if (t < 0) continue;
        const uint32_t req = CONTENT_SRC_EVO_REQ + (uint32_t)t * CONTENT_STRIDE_EVO_REQ;
        if (req < path + CONTENT_STRIDE_EVO_PATHS_STOCK && path < req + CONTENT_STRIDE_EVO_REQ) exact = false;
        lay(l, req, A + CONTENT_OFF_EVO_REQ + (uint32_t)t * CONTENT_STRIDE_EVO_REQ, CONTENT_STRIDE_EVO_REQ);
    }
    lay(l, path, path_src, CONTENT_STRIDE_EVO_PATHS_STOCK);
    return exact;
}

void unlay_stock_rows(Laid* l) {
    for (int k = l->n - 1; k >= 0; --k)
        for (uint32_t i = 0; i < l->r[k].len; ++i) psx_mod_write_byte(l->r[k].at + i, l->r[k].keep[i]);
    l->n = 0;
}

void evo_tick(struct CPUState* cpu, uint32_t) {
    if (!g_active || !g_filled) return;
    DW_HOOK_COUNT("content.hook.tickConditions");  /* which backend runs tickConditions (verify_content.py) */
    std::vector<uint8_t> q;
    {
        std::lock_guard<std::mutex> lock(g_evo_mu);
        if (!g_evo_busy) return;
        q = g_evo_queue;
    }
    static const uint32_t fn[5] = {0, DW_FN_FRESH, DW_FN_IN_TRAINING, DW_FN_ROOKIE, DW_FN_CHAMPION};
    const uint32_t trig = psx_mod_read_word(SCRIPT_STATE) + 0xF5u;  /* dw_roster_flags.c: triggers[100] */
    uint8_t keep_base[0x14], keep_para[0x30], keep_moves[8], keep_trig[100];
    for (uint32_t i = 0; i < 0x14; ++i) keep_base[i] = psx_mod_read_byte(P_BASE + i);
    for (uint32_t i = 0; i < 0x30; ++i) keep_para[i] = psx_mod_read_byte(PARA + 0x28 + i);
    for (uint32_t i = 0; i < 8; ++i) keep_moves[i] = psx_mod_read_byte(P_MOVES + i);
    for (uint32_t i = 0; i < 100; ++i) keep_trig[i] = psx_mod_read_byte(trig + i);
    const uint32_t v0_was = cpu->gpr[2];
    std::string out;
    for (size_t at = 0; at + EVO_STATE <= q.size(); at += EVO_STATE) {
        const uint8_t* s = &q[at];
        const uint32_t pattern = s[34] | s[35] << 8 | s[36] << 16 | (uint32_t)s[37] << 24;
        for (int32_t sp = -1; sp < (int32_t)CONTENT_N_ROWS; ++sp) dw_species_set_raised((uint32_t)sp, raised_bit(pattern, sp));
        uint32_t r[2] = {0, 0}, cycles = 0;
        uint8_t flags = 0;
        const int which = s[0] & 0x7F;
        for (int half = 0; half < 2; ++half) {
            evo_apply(s);
            dw_evo_native_off = half == 0;
            Laid laid;
            if (half == 0 && !(s[0] & 0x80) && !lay_stock_rows(s[1], which, &laid)) flags |= 0x10;
            const unsigned long n0 = dw_evo_native_calls;
            cpu->gpr[2] = V0_IN;
            uint64_t c = 0;
            int charged = 0;
            r[half] = which >= 1 && which <= 4
                ? psx_mod_call_guest_uncharged_counted(cpu, fn[which], cpu->gpr[31], s[1], 0, 0, 0, 0, &charged, &c) : 0;
            if (half == 0) unlay_stock_rows(&laid);
            if (dw_evo_native_calls - n0 == 1) flags |= half ? 1 : 2;
            if (psx_mod_read_half(PARA + 0x56) == 0) flags |= half ? 8 : 4;
            if (!half) cycles = (uint32_t)c;
        }
        dw_evo_native_off = 0;
        uint8_t a[EVO_ANSWER];
        for (int i = 0; i < 4; ++i) a[i] = (uint8_t)(r[0] >> 8 * i), a[4 + i] = (uint8_t)(r[1] >> 8 * i),
                                    a[9 + i] = (uint8_t)(cycles >> 8 * i);
        a[8] = flags;
        out += hex(a, EVO_ANSWER);
    }
    for (uint32_t i = 0; i < 0x14; ++i) psx_mod_write_byte(P_BASE + i, keep_base[i]);
    for (uint32_t i = 0; i < 0x30; ++i) psx_mod_write_byte(PARA + 0x28 + i, keep_para[i]);
    for (uint32_t i = 0; i < 8; ++i) psx_mod_write_byte(P_MOVES + i, keep_moves[i]);
    for (uint32_t i = 0; i < 100; ++i) psx_mod_write_byte(trig + i, keep_trig[i]);
    cpu->gpr[2] = v0_was;
    std::lock_guard<std::mutex> lock(g_evo_mu);
    g_evo_answers = out;
    g_evo_queue.clear();
    g_evo_busy = false;
}

std::string evo_command(const std::string& arg) {
    std::lock_guard<std::mutex> lock(g_evo_mu);
    if (g_evo_busy) return "busy\n";
    if (arg == "run") {
        g_evo_answers.clear();
        g_evo_busy = true;
        return "running " + std::to_string(g_evo_queue.size() / EVO_STATE) + "\n";
    }
    if (!arg.empty() && arg[0] == '+') {
        if ((arg.size() - 1) % (2 * EVO_STATE)) return "error: a state is 38 bytes\n";
        for (size_t i = 1; i < arg.size(); i += 2) g_evo_queue.push_back((uint8_t)std::stoul(arg.substr(i, 2), nullptr, 16));
        return "queued " + std::to_string(g_evo_queue.size() / EVO_STATE) + "\n";
    }
    const size_t n = g_evo_answers.size() / (2 * EVO_ANSWER), per = 900 / (2 * EVO_ANSWER);
    const size_t from = arg.size() > 1 && arg[0] == '@' ? std::stoul(arg.substr(1)) : 0;
    return "done " + std::to_string(n) + " " +
           (from < n ? g_evo_answers.substr(from * 2 * EVO_ANSWER, per * 2 * EVO_ANSWER) : std::string()) + "\n";
}

/* Debug command `content`: report [from], keys [from], get <key>, evo [+<states>|run|@<from>]. Replies are cut to the
 * harness's 1 KiB, so long texts page by byte offset. */
int content_command(const char* args, char* reply, int cap) {
    try {
        std::lock_guard<std::mutex> lock(g_mu);
        std::istringstream in(args ? args : "");
        std::string verb, arg;
        in >> verb >> arg;
        std::string out;
        const auto page = [&](const std::string& s) {
            const size_t from = arg.empty() ? 0 : std::stoul(arg);
            return from < s.size() ? s.substr(from) : std::string();
        };
        if (verb.empty() || verb == "report") {
            out = page(g_text + g_fill_text);
        } else if (verb == "keys") {
            uint64_t h = 0xcbf29ce484222325ull;  /* FNV-1a 64 over "key\n" in order */
            std::string all;
            for (const std::string& k : g_stock.keys) all += k + "\n";
            for (unsigned char c : all) h = (h ^ c) * 0x100000001b3ull;
            char b[96];
            std::snprintf(b, sizeof b, "%zu keys fnv %016llx\n", g_stock.keys.size(), (unsigned long long)h);
            out = arg.empty() ? b : page(all);
        } else if (verb == "get" && !arg.empty()) {
            const ContentEntry* e = content_find(&g_reg, arg.c_str());
            const auto& d = g_stock.digimon;
            const std::string pre = "stock:digimon/";
            const auto it = arg.compare(0, pre.size(), pre) ? d.end() : std::find(d.begin(), d.end(), arg.substr(pre.size()));
            if (it != d.end()) out += arg + " = id " + std::to_string(it - d.begin()) + "\n";
            if (e) {
                out += "pack " + e->pack + (e->folder.empty() ? "" : ", folder " + e->folder) + "\n";
                if (!e->data.as_table().empty()) out += toml::format(e->data);
                for (const auto& [f, ov] : e->overrides) out += "override " + f + " = " + toml::format(ov.value) + " (" + ov.pack + ")\n";
            }
            if (out.empty()) out = g_stock.keys.count(arg) ? arg + " is stock content\n" : "unknown key " + arg + "\n";
        } else if (verb == "evo") {
            out = evo_command(arg);
        } else {
            out = "usage: report [from] | keys [from] | get <key> | evo [+<states> | run | @<from>]\n";
        }
        std::snprintf(reply, (size_t)cap, "%s", out.c_str());
        return 0;
    } catch (...) {
        std::snprintf(reply, (size_t)cap, "error\n");
        return 0;
    }
}
}  // namespace

int dw_content_ready(void) { return g_active && g_filled; }

PSX_MOD_CONSTRUCTOR(dw_content_register) {
    psx_mod_register_activation_plugin("dw.content", content_activate);
    psx_mod_register_function_entry_plugin("dw.content", HEAP_INIT, content_heap_entry);
    psx_mod_register_function_entry_plugin("dw.content", TICK_CONDITIONS, evo_tick);
    psx_mod_register_vblank_plugin("dw.content", content_vblank);
    psx_mod_register_savestate_plugin("dw.content", content_savestate);
    psx_mod_register_command("content", content_command);
}
