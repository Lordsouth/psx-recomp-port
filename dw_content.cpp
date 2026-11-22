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
    {"model", "Task 8"}, {"texture", "Task 8"}, {"voice", "Task 8"}, {"evolution", "Task 6"},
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

/* Debug command `content`: report [from], keys [from], get <key>. Replies are cut to the harness's 1 KiB, so long
 * texts page by byte offset. */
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
        } else {
            out = "usage: report [from] | keys [from] | get <key>\n";
        }
        std::snprintf(reply, (size_t)cap, "%s", out.c_str());
        return 0;
    } catch (...) {
        std::snprintf(reply, (size_t)cap, "error\n");
        return 0;
    }
}
}  // namespace

PSX_MOD_CONSTRUCTOR(dw_content_register) {
    psx_mod_register_activation_plugin("dw.content", content_activate);
    psx_mod_register_function_entry_plugin("dw.content", HEAP_INIT, content_heap_entry);
    psx_mod_register_vblank_plugin("dw.content", content_vblank);
    psx_mod_register_savestate_plugin("dw.content", content_savestate);
    psx_mod_register_command("content", content_command);
}
