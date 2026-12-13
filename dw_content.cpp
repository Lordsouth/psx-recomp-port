/* dw.content -- the content system's always-on plugin (docs/INTERNALS.md 3.6, docs/CONTENT.md).
 *
 * dw.core's guarded patches point every reader of the species tables at one block of enhancement memory at
 * 0x9F000000 (tools/gen_content_core.py, content/dw_content_layout.inc). This plugin
 *   - at activation: allocates that block, reads the stock names from the disc, loads the packs folder into the
 *     immutable registry (content/content_registry.h) and computes the hash a savestate must match;
 *   - at initializeHeap's entry (or the first VBlank, for a session resumed from a savestate before it ran): fills
 *     the block's tables with the stock rows, then the Expanded Roster's rows when the roster is on
 *     (dw_roster_write_rows), then the packs' overrides, each merged row checked against the game's limits first;
 *   - after a savestate restore: checks that the block it brought back was filled with this session's packs;
 *   - rotating slots (content/content_slots.h): binds a pack Digimon to a free byte value when the game needs it (the
 *     chooser's win, the debug command), writing its rows; at every map load recounts the references and frees the
 *     values nothing names; and gives the native choosers their registry evolution candidates (Ruling M');
 *   - a bound value's model, texture and display rows (content/content_assets.h), its files served when the game
 *     reads them;
 *   - saves (content/content_saves.h): stand-ins on the card, the content record beside it, the missing-pack refusal,
 *     and the pack variables.
 *
 * THE PLUGIN RULE. On an executable that is not the stock one (CONTENT_STOCK_PROBE) it fills nothing and its hooks
 * return at once.
 *
 * Stock rows come from guest RAM after the manifests' patches applied (that is what carries the roster's edits of
 * stock rows, its evolution wiring among them), 180 rows from each stock address: the bytes the stock game reads there
 * for any id, past a short table's end included. The four overlay tables come from their files on the disc, since
 * their overlays are not resident at the fill. Nothing here prints but the plan log lines, and no exception leaves a
 * callback. */
#include "content/content_assets.h"
#include "content/content_chart.h"
#include "content/content_finisher.h"
#include "content/content_move_lend.h"
#include "content/content_flags.h"
#include "content/content_icons.h"
#include "content/content_items.h"
#include "content/content_maps.h"
#include "content/content_registry.h"
#include "content/content_saves.h"
#include "content/content_services.h"
#include "content/content_slots.h"
#include "content/content_starter.h"
#include "content/content_egg.h"
#include "content/content_text.h"
#include "content/dw15_saves.h"

#include "cpu_state.h"
#include "host_osd.h"
#include "memcard.h"
#include "mod_plugins.h"
#include "mod_runtime.h"
#include "psx_sha256.h"

#include "content/dw_content_layout.inc"
#include "dw_evolution.h"
#include "dw_moves.h"
extern "C" {
#include "dw_hook_count.h"
}

#include <algorithm>
#include <atomic>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <sstream>
#include <stdexcept>

extern "C" int dw_roster_write_rows(void);  /* dw_roster.c: 1 when the roster's patches applied and its rows went in */
extern "C" int dw_roster_active(void);      /* dw_roster.c: the roster's patches applied, so its save hooks run */
std::string dw_chart_command(const std::string& verb, std::istringstream& in);  /* dw_chart.cpp: `content chart` */
std::string dw_moves_command(const std::string& verb);  /* dw_moves.cpp: `content moves` */
void dw_moves_tick(struct CPUState* cpu);               /* dw_moves.cpp: its oracle, at tickConditions' entry */
bool dw_content_has_disc_art(int species);  /* below: the chart's disc art predicate (content_chart.h ChartInputs) */

int dw_content_bind_key(const std::string& key, std::string* why);  /* defined below, outside the namespace */
void dw_house_map_loaded();                                         /* dw_house.cpp: Biyomon's record */

namespace {
namespace fs = std::filesystem;

constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t HEAP_INIT = 0x800EEBDCu;  /* initializeHeap: once, after the BSS clear, before any table reader */
constexpr uint32_t DD_ROW = CONTENT_STRIDE_DIGIMON_DATA;
constexpr uint32_t STOCK_RADIUS0 = CONTENT_SRC_DIGIMON_DATA + 24;  /* the old copy's DIGIMON_DATA[0].radius */

bool g_active;      /* the block is ours and the executable is not known to be another one */
bool g_filled;
bool g_wait_heap;   /* a restored state from before the executable loaded: fill at initializeHeap, not a VBlank */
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

/* The 1.5 save conversion (content/dw15_saves.h): run once an activation, at the first VBlank the cards have files;
 * its report is read by `content save converted` on the debug server's thread. */
std::atomic<bool> g_saves_converted;
std::mutex g_convert_mu;
std::string g_convert_text;

std::mutex g_bind_mu;  /* a bind runs on the emulation thread; the report is read on the debug server's */
std::string g_bind_text;

/* The player's disc art as chart icons (content_disc_art), built at its first use this activation by a chart draw, on
 * the emulation thread, which then reads the map unlocked; the mutex covers content_activate's reset. */
std::mutex g_art_mu;
bool g_art_built;
std::map<int, std::vector<uint8_t>> g_art;
std::string g_packs_dir;  /* this activation's packs folder ("" none), fixed until the next */
std::string g_guide_key;  /* the first Digimon by key with guide = true (dw_house.cpp), found at activation */

/* A bind's warning: the plan log and the mod report (`content report`, after the activation's and the fill's text). */
void bind_warning(const std::string& s) {
    plan_log(s);
    std::lock_guard<std::mutex> lock(g_bind_mu);
    g_bind_text += s + "\n";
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
            std::error_code entry_ec;
            const bool is_dir = it->is_directory(entry_ec);
            if (is_dir) {
                fs::directory_iterator probe(it->path(), entry_ec);
                if (!entry_ec) continue;
                it.disable_recursion_pending();
            } else if (!it->is_regular_file(ec)) {
                continue;
            }
            std::string rel;
            try {
                rel = it->path().lexically_relative(root).generic_u8string();
            } catch (...) {
                rel = "\\u?" + std::to_string(files.size());  /* a name with a lone surrogate: still hashed by bytes */
            }
            /* An unlistable folder or unopenable file: "<path>\0unreadable\n", as the framework hashes it. */
            const bool readable = !is_dir && std::ifstream(it->path(), std::ios::binary).is_open();
            files.emplace_back(rel, readable ? it->path() : fs::path());
        }
    std::sort(files.begin(), files.end());
    std::vector<char> buf(1 << 16);
    for (const auto& [rel, path] : files) {
        /* A file that cannot be opened or read in full now is the same entry: what was hashed of it is taken back. */
        const psx_sha256_ctx before = c;
        bool readable = !path.empty();
        if (readable) {
            std::ifstream in(path, std::ios::binary);
            std::error_code size_ec;
            const uint64_t size = fs::file_size(path, size_ec);
            readable = in && !size_ec;
            uint64_t left = size;
            if (readable) {
                const std::string head = rel + '\0' + std::to_string(size) + '\n';
                psx_sha256_update(&c, (const uint8_t*)head.data(), head.size());
                while (left && in.read(buf.data(), (std::streamsize)std::min<uint64_t>(left, buf.size()))) {
                    psx_sha256_update(&c, (const uint8_t*)buf.data(), (size_t)in.gcount());
                    left -= (uint64_t)in.gcount();
                }
            }
            readable = readable && !left;
        }
        if (!readable) {
            c = before;
            const std::string head = rel + '\0' + "unreadable\n";
            psx_sha256_update(&c, (const uint8_t*)head.data(), head.size());
        }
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
    {"drop_chance", CONTENT_OFF_DIGIMON_DATA, DD_ROW, 34, 1, 0},
    {"weight", CONTENT_OFF_RAISE, 28, 21, 1, 0},  /* RaiseData, include/dw/partner.h:6-22 */
    {"raise.energy_cap", CONTENT_OFF_RAISE, 28, 8, 1, 0},
    {"raise.energy_threshold", CONTENT_OFF_RAISE, 28, 9, 1, 0},
    {"raise.energy_usage", CONTENT_OFF_RAISE, 28, 10, 1, 0},
    {"raise.poop_timer", CONTENT_OFF_RAISE, 28, 12, 2, 0},
    {"raise.poop_size", CONTENT_OFF_RAISE, 28, 16, 1, 0},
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
/* The fields a later task writes: (prefix, owner). Evolution fields are never here: plan_entry's callers apply them
 * (the requirements into EVO_REQ, from and into as the chooser's registry edges). */
constexpr const char* LATER[][2] = {
    {"model", "a stock Digimon keeps its own"}, {"texture", "a stock Digimon keeps its own"},
    {"voice", "a stock Digimon keeps its own"}, {"skeleton", "a stock Digimon keeps its own"},
    {"effect_type", "a stock Digimon keeps its own"},
    {"stats", "part 4"}, {"lifespan", "part 4"}, {"egg", "part 4"}, {"starter", "part 4"},
};
/* An entry's fields by dotted name, overrides winning (content_registry.h: the one lookup content_assets uses too). */
using Fields = ContentFields;
Fields fields_of(const ContentEntry& e) { return content_fields(e); }
const ContentValue* field(const Fields& f, const char* name) { return content_field(f, name); }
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

/* An item as written: a stock id, a stock:item/<name> key as its id, a pack item key -2 (plan_entry binds it), else
 * -1. The loader checked the key exists. */
int item_id(const ContentValue& v) {
    if (v.is_integer()) return (int)v.as_integer();
    if (!v.is_string()) return -1;
    const std::string& k = v.as_string().str;
    const std::string pre = "stock:item/";
    if (k.compare(0, pre.size(), pre) != 0) return k.compare(0, 6, "stock:") == 0 ? -1 : -2;
    const auto& m = g_stock.items;
    const auto it = std::find(m.begin(), m.end(), k.substr(pre.size()));
    return it == m.end() ? -1 : (int)(it - m.begin());
}

struct Write {
    uint32_t addr;
    std::vector<uint8_t> bytes;
};

/* Fields of one Digimon as byte writes into the rows of `id`, or a refusal: a stock Digimon's overrides, or a slot's
 * whole entry. The merged row is checked here: the loader checked each field alone (docs/INTERNALS.md 3.6, Task 3).
 * Evolution fields are skipped (the callers apply them), and so are chart fields (the chart layout reads them,
 * content_chart.h). move_slots: the moves its model has animations for (content_lender_move_slots, -1 unknown); moves
 * past them are dropped (the finisher kept last) and named in *dropped. A pack item drop_item is bound here; one that
 * cannot be is written 0xFF with an ERROR naming `who` (the Digimon's key) and the item, and the rest still applies. */
bool plan_entry(const Fields& fields, uint32_t id, const std::string& who, std::vector<Write>* w,
                std::vector<std::string>* later, std::string* why, int move_slots = -1, std::string* dropped = nullptr) {
    const uint32_t row = A + CONTENT_OFF_DIGIMON_DATA + id * DD_ROW;
    const ContentValue* moves = nullptr;
    const ContentValue* finisher = nullptr;
    for (const auto& [field, vp] : fields) {
        const ContentValue& v = *vp;
        if (field.compare(0, 10, "evolution.") == 0 || field.compare(0, 6, "chart.") == 0) continue;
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
        if (field == "drop_item" || field == "raise.favorite_food") {
            int item = item_id(v);
            if (item == -1) return *why = field + ": " + toml::format(v) + " is not an item", false;
            if (item == -2 && field == "drop_item") {
                /* Bound now: the row pins the slot (content_items.cpp's scan), a stock row for the session, a pack
                 * Digimon's while its own slot is bound. The battle path re-reads this byte (recon 4.1). */
                std::string bwhy;
                if ((item = content_items_bind(v.as_string().str, &bwhy)) < 0) {
                    if (bwhy.compare(0, 7, "ERROR: ") == 0) bwhy.erase(0, 7);
                    slot_log_once("ERROR: " + who + ": drop_item " + v.as_string().str +
                                  " not bound, it drops nothing: " + bwhy);
                }
            } else if (item == -2) {  /* its x1.4/+2 bonus is stock handleFood's, which a pack food never runs */
                later->push_back(field + " (a pack item cannot be a favourite food)");
            }
            const uint32_t at = field == "drop_item" ? row + 33 : A + CONTENT_OFF_RAISE + id * 28 + 17;
            w->push_back({at, {(uint8_t)(item < 0 ? 0xFF : item)}});
            continue;
        }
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
                /* a pack move (the loader checked the key): its slot holds 0xFF at rest, a fight lends it a number
                 * (content_moves.h); the slot still counts against the model's animations */
                const bool pack_move = m.is_string() && m.as_string().str.compare(0, 6, "stock:") != 0;
                const int id_ = pack_move ? 0xFF : move_id(m);
                if (id_ < 0) return *why = "moves: " + toml::format(m) + " is not a stock move", false;
                list.push_back(id_);
            }
        }
        if (finisher && (fin = move_id(*finisher)) < 0) return *why = "finisher: not a stock move", false;
        if (list.size() + (fin >= 0) > 16)
            return *why = std::to_string(list.size()) + " moves plus the finisher is more than the game's 16-entry "
                          "move list", false;
        /* An equipped move n plays the model's animation 0x2E + n (GAME.md 11.2): past the model's table it would
         * read the first animation's bytes as an offset. Those moves are dropped, not the whole entry. */
        if (move_slots >= 0 && list.size() + (fin >= 0) > (size_t)move_slots) {
            const size_t keep = (size_t)std::max(0, move_slots - (fin >= 0));
            std::string names;
            for (size_t i = keep; i < list.size(); ++i) names += (names.empty() ? "" : ", ") + std::to_string(list[i]);
            if (dropped)
                *dropped = "moves: its model has animations for " + std::to_string(move_slots) + " moves; dropped " +
                           names + (fin >= 0 && move_slots == 0 ? " and the finisher" : "");
            list.resize(keep);
            if (move_slots == 0) fin = -1;
        }
        std::vector<uint8_t> b(16, 0xFF);
        for (size_t i = 0; i < list.size(); ++i) b[i] = (uint8_t)list[i];
        if (fin >= 0) b[list.size()] = (uint8_t)fin;
        w->push_back({row + 35, b});
    }
    return true;
}

/* A [finisher] table among f stands as its stand_in id in the move list outside fights (content_finisher.h): f's
 * "finisher" then points at *hold, that id. all: the Digimon's fields the table is resolved with (effect_type's
 * default), key: its entry's (a stock Digimon's own finisher is the default). False with *why when it cannot be
 * resolved. */
bool finisher_at_rest(Fields& f, const Fields& all, ContentValue* hold, std::string* why, const std::string& key = "") {
    const ContentValue* v = field(f, "finisher");
    if (!v || !v->is_table()) return true;
    ContentFinisher cf;
    std::string at, w;
    if (content_finisher_resolve(all, g_stock, &cf, &at, &w, key) != 1 || cf.stand_in < 0)
        return *why = "finisher: " + (w.empty() ? std::string("its stand_in is unknown (no stock catalog from the disc)")
                                                : at + ": " + w), false;
    *hold = ContentValue(static_cast<std::int64_t>(cf.stand_in));
    f["finisher"] = hold;
    return true;
}

void apply(const std::vector<Write>& w) {
    for (const Write& x : w)
        for (size_t i = 0; i < x.bytes.size(); ++i) psx_mod_write_byte(x.addr + (uint32_t)i, x.bytes[i]);
}

/* ---- slots and the registry's evolution edges (docs/INTERNALS.md 3.6, "Rotating slots") ------------------------- */
std::vector<const ContentEntry*> g_entries;               /* pack Digimon in key order: entry_index i is [i - 1] */
std::map<std::string, std::vector<std::string>> g_edges;  /* the chooser's registry candidates by source key */
SlotTable g_slots;                                        /* the Digimon slot table (content_slots.h) */
bool g_slots_ready;    /* build_slots made g_slots this activation: its fill and scan are set, its entries live */
const std::string STOCK_DIGIMON = "stock:digimon/";

uint32_t entry_index_of(const std::string& key) {
    const auto it = std::lower_bound(g_entries.begin(), g_entries.end(), key,
                                     [](const ContentEntry* e, const std::string& k) { return e->key < k; });
    return it != g_entries.end() && (*it)->key == key ? (uint32_t)(it - g_entries.begin()) + 1 : 0;
}

int stock_id(const std::string& key) {
    if (key.compare(0, STOCK_DIGIMON.size(), STOCK_DIGIMON)) return -1;
    const auto& d = g_stock.digimon;
    const auto it = std::find(d.begin(), d.end(), key.substr(STOCK_DIGIMON.size()));
    return it == d.end() ? -1 : (int)(it - d.begin());
}

/* A Digimon key's byte value now: its stock id, its bound slot, or -1. */
int key_id(const std::string& key) {
    const int s = stock_id(key);
    return s >= 0 ? s : slot_of(g_slots, entry_index_of(key));
}

/* The key the game's species `v` has now ("" for none). */
std::string key_of(int32_t v) {
    if (v >= 0 && v < (int32_t)CONTENT_N_STOCK) return (size_t)v < g_stock.digimon.size() ? STOCK_DIGIMON + g_stock.digimon[v] : "";
    const ContentEntry* e = v > 0 ? slot_entry(g_slots, (uint32_t)v) : nullptr;
    return e ? e->key : "";
}

/* EVO_REQ (28 B, include/dw/evl.h:45-61): int16 digimon, hp, mp, offense, defense, speed, brain, care, weight,
 * discipline, happiness, battles, techs; u8 flags (0x10: care is a maximum, 0x01: battles is a maximum); u8 0. Only
 * the fields set change the row. HP and MP are stored /10, except for a Rookie target, whose six stats are flags
 * (GAME.md 8.9). One encoder for a slot's row and for the chooser's registry candidates. */
void encode_req(const Fields& f, int level, uint8_t row[28]) {
    static const char* const names[13] = {"previous_form", "hp", "mp", "off", "def", "speed", "brains",
                                          "care_mistakes", "weight", "discipline", "happiness", "battles", "techs"};
    const std::string pre = "evolution.requirements.";
    for (int i = 0; i < 13; ++i) {
        const ContentValue* v = field(f, (pre + names[i]).c_str());
        if (!v) continue;
        int x = i == 0 ? key_id(v->as_string().str) : (int)v->as_integer();
        if ((i == 1 || i == 2) && level != 3) x /= 10;
        row[2 * i] = (uint8_t)x, row[2 * i + 1] = (uint8_t)(x >> 8);
    }
    if (const ContentValue* v = field(f, (pre + "care_mistakes_is_max").c_str()))
        row[26] = (uint8_t)(v->as_boolean() ? row[26] | 0x10 : row[26] & ~0x10);
    if (const ContentValue* v = field(f, (pre + "battles_is_max").c_str()))
        row[26] = (uint8_t)(v->as_boolean() ? row[26] | 0x01 : row[26] & ~0x01);
}

int level_of(const Fields& f) {
    const ContentValue* v = field(f, "level");
    return v ? index_of(LEVELS, v->as_string().str) + 1 : 0;
}

/* The game's name bytes as the chooser model shows them (dw_evolution.c read_name): a pair byte is '?'. */
void display_name(const Fields& f, char out[21]) {
    uint8_t b[20] = {0};
    ContentError err;
    const ContentValue* v = field(f, "name");
    if (v) content_text_to_game(v->as_string().str.c_str(), b, sizeof b, &err);
    for (int i = 0; i < 20; ++i) out[i] = b[i] >= 0x20 && b[i] < 0x7F ? (char)b[i] : b[i] ? '?' : 0;
    out[20] = 0;
}

void fill_bytes(uint32_t at, uint8_t b, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(at + i, b);
}

/* SlotTable::fill for Digimon: every row of value v from entry e. The rows are cleared first, so nothing of an
 * earlier binding stays. Written: DIGIMON_DATA (name, bone count, radius, height, type, level, special, drop, moves
 * and finisher), the model, texture, voice, skeleton and effect type rows and the display rows (content_assets_fill),
 * RAISE and weight, EVO_REQ, EVO_GAINS (target v), the wide path row (its stock from and into; its other targets are
 * registry edges), ITEM_TAKE_DISTANCE at [v - 1] and the two training animation rows. */
bool fill_slot(uint32_t v, const ContentEntry& e, std::string* why) {
    try {
        const Fields all = fields_of(e);
        const uint32_t dd = A + CONTENT_OFF_DIGIMON_DATA + v * DD_ROW;
        fill_bytes(dd, 0, DD_ROW);
        fill_bytes(dd + 30, 0xFF, 3);   /* special[3] */
        fill_bytes(dd + 35, 0xFF, 16);  /* moves[16] */
        fill_bytes(A + CONTENT_OFF_RAISE + v * 28, 0, 28);
        fill_bytes(A + CONTENT_OFF_RAISE + v * 28, 0xFF, 8);  /* hungerTimes: -1 fills the unused ones */
        fill_bytes(A + CONTENT_OFF_EVO_GAINS + v * 14, 0, 14);
        psx_mod_write_half(A + CONTENT_OFF_EVO_GAINS + v * 14 + 12, (uint16_t)v);  /* targetDigimon */
        psx_mod_write_byte(A + CONTENT_OFF_ITEM_TAKE + v - 1, 10);                 /* CONTENT.md: omitted 10 */
        fill_bytes(A + CONTENT_OFF_TRAIN_ANIM + v * 2, 0, 2);
        fill_bytes(A + CONTENT_OFF_TRN2_ANIM + v * 2, 0, 2);

        Fields rest = all;
        std::vector<std::string> later;
        if (!content_assets_fill(v, field(all, "model"), field(all, "texture"), field(all, "voice"),
                                 field(all, "skeleton"), field(all, "effect_type"), why, &later))
            return false;
        for (const char* f : {"model", "texture", "voice", "skeleton", "effect_type"}) rest.erase(f);
        std::vector<Write> w;
        std::string dropped;
        ContentValue stand_in;
        if (!finisher_at_rest(rest, all, &stand_in, why)) return false;
        const int slots = all.count("moves") || all.count("finisher")
                              ? content_lender_move_slots(-1, &e, field(all, "model")) : -1;
        if (!plan_entry(rest, v, e.key, &w, &later, why, slots, &dropped)) return false;
        apply(w);
        if (slots < 0 && (all.count("moves") || all.count("finisher"))) {  /* moves stay as listed */
            psx_mod_counter_add("content.moves_unknown", 1);
            bind_warning("WARNING: " + e.key + ": moves: the move count of its model cannot be read; no moves are "
                         "dropped");
        }
        if (!dropped.empty()) {
            psx_mod_counter_add("content.moves_dropped", 1);
            bind_warning("WARNING: " + e.key + ": " + dropped);
        }

        uint8_t req[28];
        std::memset(req, 0xFF, 26);
        req[26] = req[27] = 0;
        encode_req(all, level_of(all), req);
        for (uint32_t i = 0; i < 28; ++i) psx_mod_write_byte(A + CONTENT_OFF_EVO_REQ + v * 28 + i, req[i]);

        uint8_t path[16];
        std::memset(path, 0xFF, sizeof path);
        for (int half = 0; half < 2; ++half) {
            const ContentValue* list = field(all, half ? "evolution.into" : "evolution.from");
            int n = 0;
            if (list)
                for (const auto& k : list->as_array()) {
                    const int id = stock_id(k.as_string().str);
                    if (id >= 0 && n < 8) path[half * 8 + n++] = (uint8_t)id;
                }
        }
        for (uint32_t i = 0; i < 16; ++i) psx_mod_write_byte(A + CONTENT_OFF_EVO_PATHS + v * 16 + i, path[i]);

        std::string t = "bound " + e.key + " to " + std::to_string(v), seen;
        for (std::string l : later) {  /* "stats.hp (part 4)" -> "stats (part 4)", each once */
            const size_t dot = l.find('.'), sp = l.find(' ');
            if (dot < sp) l.erase(dot, sp - dot);
            if (seen.find("|" + l + "|") != std::string::npos) continue;
            seen += "|" + l + "|";
            t += (seen.size() == l.size() + 2 ? "; not applied yet: " : ", ") + l;
        }
        plan_log(t);
        return true;
    } catch (const std::exception& ex) {
        return *why = ex.what(), false;
    }
}

/* SlotTable::scan for Digimon: the places that name a species (the reference rule, content_slots.h). */
constexpr uint32_t PARTNER_TYPE = 0x801557A8u;       /* PARTNER_ENTITY.type, int32 */
constexpr uint32_t EVOLUTION_TARGET = 0x80134E50u;   /* int16, -1 none */
constexpr uint32_t MAP_DIGIMON_TABLE = 0x8013CB50u;  /* MapDigimonEntity[8], 0xC4 B, int16 typeId at +0 (-1 none) */
constexpr uint32_t ENTITY_TABLE = 0x8012F344u;       /* Entity*[10]: [0] partner, [1] Tamer, [2..9] map NPCs */
constexpr uint32_t LOADED_MODELS = 0x801BE7ECu;      /* LOADED_DIGIMON_MODELS int32[8] (script LOAD_DIGIMON), -1 */

void scan_refs(void (*add)(uint32_t, const char*, bool)) {
    add(psx_mod_read_word(PARTNER_TYPE), "the partner", true);
    add((uint32_t)(int32_t)(int16_t)psx_mod_read_half(EVOLUTION_TARGET), "the pending evolution target", true);
    for (uint32_t i = 0; i < 8; ++i)
        add((uint32_t)(int32_t)(int16_t)psx_mod_read_half(MAP_DIGIMON_TABLE + i * 0xC4), "a map record", true);
    for (uint32_t i = 2; i < 10; ++i) {
        const uint32_t p = psx_mod_read_word(ENTITY_TABLE + i * 4);
        if (p >= 0x80000000u && p < 0x80200000u) add(psx_mod_read_word(p), "an entity on the map or in battle", true);
    }
    for (uint32_t i = 0; i < 8; ++i) add(psx_mod_read_word(LOADED_MODELS + i * 4), "a script-loaded model", true);
    content_maps_species(add);  /* the cast of every bound pack screen, on screen or not */
    if (psx_mod_read_byte(A + CONTENT_OFF_EGG_STATE + 2) == 1)  /* a picked pack egg, until it hatches (content_egg) */
        add(psx_mod_read_byte(A + CONTENT_OFF_EGG_STATE + 3), "a picked egg", true);
    /* The pstats that keep a species byte: 4 the tournament entry (script_interp.c:1811), 5 Sukamon's backup, which
     * the cure evolves back into (partner_impl.c:2130, partner.c:1153), and 103 and 200, which the stock scripts'
     * STORE_DIGIMON_TYPE writes (every DG and MAPHEAD section decoded: 103 x45, 200 x3, 5 x1) for 07-text names. */
    const uint32_t st = psx_mod_read_word(SCRIPT_STATE_PTR);
    if (st >= 0x80000000u && st < 0x80200000u)
        for (uint32_t p : {4u, 5u, 103u, 200u})  /* 103 and 200 are script scratch too: they hold, never assert */
            add(psx_mod_read_byte(st + PSTATS + p), p < 100 ? "a pstat holding a species" : "a script pstat", p < 100);
}

/* At activation: the pack Digimon (entry indices) and the chooser's registry edges. A source's candidates are the
 * entries whose evolution.from names it and its own evolution.into, in key order, each once. */
void build_slots(std::string* text) {
    g_entries.clear();
    g_edges.clear();
    for (const auto& [key, e] : g_reg.entries) {
        if (std::strcmp(e.type->type, "digimon")) continue;
        if (e.pack != "stock") g_entries.push_back(&e);
        const Fields f = fields_of(e);
        if (const ContentValue* from = field(f, "evolution.from"))
            for (const auto& s : from->as_array()) g_edges[s.as_string().str].push_back(key);
        if (const ContentValue* into = field(f, "evolution.into"))
            for (const auto& t : into->as_array()) g_edges[key].push_back(t.as_string().str);
    }
    for (auto& [src, c] : g_edges) {
        std::sort(c.begin(), c.end());
        c.erase(std::unique(c.begin(), c.end()), c.end());
        if (c.size() > DW_EVO_EDGES)
            *text += src + " has " + std::to_string(c.size()) + " registry evolution candidates; the first " +
                     std::to_string(DW_EVO_EDGES) + " by key are considered\n";
    }
    g_slots = {"Digimon", A + CONTENT_OFF_SLOT_TABLE, CONTENT_N_STOCK, CONTENT_N_SLOTS, g_entries, fill_slot, scan_refs};
    g_slots_ready = true;
    content_slots_set_digimon(&g_slots);
}

/* A pack Digimon key bound to a slot (content_saves at a load): its value, or -1 with *why. */
int bind_key(const std::string& key, std::string* why) {
    const uint32_t e = entry_index_of(key);
    if (!e) return *why = "not a pack Digimon in this session", -1;
    return slot_bind(g_slots, e, why);
}

/* ---- the per-save raised set (spec 3; dw_evolution.h dw_key_raised) ---------------------------------------------
 * One bit a key in the arena (gen_content_core.py RAISED_SET), so savestates and rewind carry it: bit i is the pack
 * Digimon of slot entry index i (key order, fixed for the session), then stock 63-65, which the roster off keeps here,
 * never in their trigger band (it aliases Jijimon's announcements). Cleared at the fill and at every load or new game;
 * a save's record entry lists the keys (content_saves.cpp). */
constexpr uint32_t RAISED = A + CONTENT_OFF_RAISED_SET;
constexpr uint32_t RAISED_STOCK = 1 + CONTENT_LAUNCH_MAX_PACKS * CONTENT_PACK_MAX_FOLDERS;  /* stock 63's bit */
constexpr uint32_t RAISED_BITS = CONTENT_ROWS_RAISED_SET * 8;
static_assert(RAISED_STOCK + 3 <= RAISED_BITS, "the set holds every entry a launch can load, then stock 63-65");

/* keep_stock: stock 63-65's bits stay (a refill for another pack set: they name no entry). */
void raised_clear(bool keep_stock) {
    const uint8_t last = psx_mod_read_byte(RAISED + RAISED_STOCK / 8);
    const uint8_t stock = (uint8_t)(7u << (RAISED_STOCK & 7));
    static_assert((RAISED_STOCK & 7) + 3 <= 8, "stock 63-65's bits share one byte");
    for (uint32_t i = 0; i < CONTENT_ROWS_RAISED_SET; ++i) psx_mod_write_byte(RAISED + i, 0);
    if (keep_stock) psx_mod_write_byte(RAISED + RAISED_STOCK / 8, (uint8_t)(last & stock));
}

/* A Digimon key's bit: stock 63-65 or a pack Digimon; 0 for any other key. */
uint32_t raised_index(const std::string& key) {
    const int s = stock_id(key);
    if (s >= 63 && s <= 65) return RAISED_STOCK + (uint32_t)(s - 63);
    return s < 0 ? entry_index_of(key) : 0;
}

/* Every override of stock content, applied or refused whole; the lines go to the report. A pack Digimon's overrides
 * apply when its slot is bound; a stock item's are written by content_items_fill (its icon and effect never). */
std::vector<std::string> apply_overrides() {
    std::vector<std::string> lines;
    for (const auto& [key, e] : g_reg.entries) {
        if (e.overrides.empty()) continue;
        std::string who;
        for (const auto& [f, ov] : e.overrides) who += (who.empty() ? "" : ", ") + f + " (" + ov.pack + ")";
        if (e.pack == "stock" && key.compare(0, 11, "stock:item/") == 0) {  /* content_items_fill writes them */
            const auto& names = g_stock.items;
            if (!g_have_stock || std::find(names.begin(), names.end(), key.substr(11)) == names.end()) {
                lines.push_back("refused: " + key + ": no stock catalog from the disc to find its row: " + who);
                continue;
            }
            std::string applied;
            std::vector<std::string> kept;
            for (const auto& [f, ov] : e.overrides)
                if (f == "icon" || f == "effect")
                    kept.push_back("not applied: " + key + " " + f + " (a stock item keeps its own " +
                                   (f == "icon" ? "icon" : "handler") + ")");
                else
                    applied += (applied.empty() ? "" : ", ") + f + " (" + ov.pack + ")";
            if (!applied.empty()) lines.push_back("applied: " + key + ": " + applied);
            lines.insert(lines.end(), kept.begin(), kept.end());
            continue;
        }
        if (e.pack != "stock" || key.compare(0, STOCK_DIGIMON.size(), STOCK_DIGIMON) != 0) {
            lines.push_back("pack content: " + key + ": applied when its slot is bound: " + who);
            continue;
        }
        const int id = stock_id(key);
        if (!g_have_stock || id < 0) {
            lines.push_back("refused: " + key + ": no stock catalog from the disc to find its row: " + who);
            continue;
        }
        std::vector<Write> w;
        std::vector<std::string> later;
        std::string why, dropped;
        Fields f;
        for (const auto& [name, ov] : e.overrides) f[name] = &ov.value;
        int slots = -1;
        ContentValue stand_in;
        try {
            slots = f.count("moves") || f.count("finisher")
                        ? content_lender_move_slots(id, &e, nullptr) : -1;  /* it keeps its own model */
            const Fields all = f;
            if (!finisher_at_rest(f, all, &stand_in, &why, key) ||
                !plan_entry(f, (uint32_t)id, key, &w, &later, &why, slots, &dropped)) {
                lines.push_back("refused: " + key + ": " + why + "; nothing of it applied: " + who);
                psx_mod_counter_add("content.override_refused", 1);
                continue;
            }
            apply(w);
            /* Its requirements as a target, over the stock row (level after the overrides). */
            uint8_t req[28];
            const uint32_t at = A + CONTENT_OFF_EVO_REQ + (uint32_t)id * 28;
            for (uint32_t i = 0; i < 28; ++i) req[i] = psx_mod_read_byte(at + i);
            encode_req(f, psx_mod_read_byte(A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)id * DD_ROW + 29), req);
            for (uint32_t i = 0; i < 28; ++i) psx_mod_write_byte(at + i, req[i]);
        } catch (const std::exception& ex) {
            lines.push_back("refused: " + key + ": " + ex.what() + ": " + who);
            continue;
        }
        lines.push_back("applied: " + key + ": " + who);
        if (!dropped.empty()) lines.push_back("warning: " + key + ": " + dropped);
        if (slots < 0 && (f.count("moves") || f.count("finisher"))) {
            psx_mod_counter_add("content.moves_unknown", 1);
            lines.push_back("warning: " + key + ": moves: the move count of its model cannot be read; no moves "
                            "are dropped");
        }
        for (const std::string& l : later) lines.push_back("not applied yet: " + key + " " + l);
        if (f.count("evolution.from") || f.count("evolution.into"))
            lines.push_back("note: " + key + " evolution.from and evolution.into add registry candidates; its stock "
                            "paths stay");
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
    /* The tables and the slots: a fill (boot, or a block from another pack set) starts with nothing bound. */
    for (uint32_t o = 0; o < CONTENT_OFF_REGISTRY_HASH; o += 4) psx_mod_write_word(A + o, 0);
    raised_clear(true);  /* the pack bits name this pack set's entries; stock 63-65 stay the save's */
    dw_content_learned_clear();  /* its bits name this pack set's moves */
#define EXE_TABLE(T, rows) copy_guest(A + CONTENT_OFF_##T, CONTENT_SRC_##T, (rows) * CONTENT_STRIDE_##T)
    EXE_TABLE(EVO_REQ, CONTENT_N_STOCK);
    EXE_TABLE(RAISE, CONTENT_N_STOCK);
    EXE_TABLE(EVO_GAINS, CONTENT_N_STOCK);
    EXE_TABLE(ITEM_TAKE, CONTENT_N_STOCK);
    EXE_TABLE(EVO_PATHS_STOCK, CONTENT_ROWS_EVO_PATHS_STOCK);
    EXE_TABLE(DIGIMON_DATA, CONTENT_N_STOCK);
    EXE_TABLE(SKELETONS, CONTENT_N_STOCK);
    EXE_TABLE(MMD_NAMES, CONTENT_N_STOCK);
    EXE_TABLE(ORIGINAL_TYPES, CONTENT_N_STOCK);
    EXE_TABLE(VBALL_SOUND, CONTENT_N_STOCK);
#undef EXE_TABLE
    content_items_fill();  /* the item tables: their blocks lie past REGISTRY_HASH, so the zero loop above leaves them */
#define OVL_TABLE(T) \
    copy_file(A + CONTENT_OFF_##T, CONTENT_FILE_##T, CONTENT_FILE_BASE_##T, CONTENT_SRC_##T, \
              CONTENT_N_STOCK * CONTENT_STRIDE_##T)
    const bool ovl = OVL_TABLE(TRAIN_ANIM) && OVL_TABLE(TRN2_ANIM) && OVL_TABLE(STD_GLYPH) && OVL_TABLE(STD_ICONS);
#undef OVL_TABLE
    /* VS_REMAP: the core's Versus portrait words read the type through it (gen_content_core.py, Ruling V). Its stock
     * rows give every stock type its own cell (115 as 66, the same quad); the roster writes its own rows over them. */
    for (uint32_t t = 0; t < CONTENT_N_STOCK; ++t)
        psx_mod_write_byte(A + CONTENT_OFF_VS_REMAP + t, (uint8_t)(t == CONTENT_VS_SPECIAL ? CONTENT_VS_SPECIAL_CELL : t));
    const int roster = dw_roster_write_rows();
    fill_wide_paths();
    std::vector<std::string> lines = apply_overrides();
    /* The slots: the values stock and the active roster leave unused (spec 2). Today that is 180-254, the slot table's
     * 75 rows; a value with a row written past the stock count is reserved, never bound. */
    std::vector<bool> used(CONTENT_N_ROWS, false);
    std::string reserved;
    for (uint32_t v = CONTENT_N_STOCK; v < CONTENT_N_ROWS; ++v)
        for (uint32_t i = 0; i < DD_ROW && !used[v]; ++i)
            if (psx_mod_read_byte(A + CONTENT_OFF_DIGIMON_DATA + v * DD_ROW + i)) {
                used[v] = true;
                reserved += " " + std::to_string(v);
            }
    const uint32_t n_free = g_slots_ready ? slot_reset(g_slots, used) : 0;  /* none when dw.content is inert */
    lines.push_back("slots: " + std::to_string(n_free) + " free Digimon values (" + std::to_string(CONTENT_N_STOCK) + "-" +
                    std::to_string(CONTENT_N_STOCK + CONTENT_N_SLOTS - 1) + ")" +
                    (g_slots_ready ? "" : ", dw.content is inert") +
                    (reserved.empty() ? "" : "; ERROR: rows past the stock count are written, reserved:" + reserved));
    if (!reserved.empty()) psx_mod_counter_add("content.slot.reserved", 1);
    if (g_slots_ready) lines.push_back(content_maps_fill());  /* the pack screens' rows (content_maps.h) */
    for (uint32_t i = 0; i < 32; ++i) psx_mod_write_byte(A + CONTENT_OFF_REGISTRY_HASH + i, g_hash[i]);
    g_radius_seen = psx_mod_read_half(STOCK_RADIUS0);
    /* The chart placement content_check prints, for this roster state (nothing is raised before a save loads). After
     * every guest write: report text never costs the tables. */
    try {
        const std::vector<std::string> chart = content_chart_lines(g_reg, {roster != 0, nullptr, dw_content_has_disc_art});
        if (!chart.empty())
            lines.push_back(std::string("chart, with the Expanded Roster ") + (roster ? "on" : "off") +
                            " (page 1 is the stock chart):");
        lines.insert(lines.end(), chart.begin(), chart.end());
    } catch (const std::exception& ex) {
        lines.push_back(std::string("chart: the placement lines failed: ") + ex.what());
    } catch (...) {
        lines.push_back("chart: the placement lines failed");
    }
    std::string t = std::string("filled: stock rows") + (roster ? ", the Expanded Roster's rows" : "") +
                    (ovl ? "" : "; an overlay table could not be read from the disc, its rows are zero") + "\n";
    for (const std::string& l : lines) t += l + "\n";
    plan_log(t.substr(0, t.size() - 1));
    std::lock_guard<std::mutex> lock(g_mu);
    g_fill_text = t;
}

/* at_heap: initializeHeap's entry, where the executable is loaded, so a changed probe word means another executable
 * and the plugin is inert for the session. At a VBlank a changed word only means it is not loaded yet (a boot, or a
 * savestate or rewind from before it loaded): a later call decides. */
void ensure_filled(bool at_heap) {
    if (!g_active || g_filled) return;
    if (psx_mod_read_word(CONTENT_STOCK_PROBE) != CONTENT_STOCK_PROBE_WORD) {
        if (!at_heap) return;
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

/* Digimon World 1.5 retired (Part 6 Phase B). A state.toml that still enables its feature dw.1_5/dw15 (the runtime
 * keeps that selection dormant and writes it back whenever it saves) turns the 1.5 Digimon toggle on once, for the next start,
 * whose pack build converts the player's 1.5 saves. The marker mods/dw15-retired.txt makes it once: a player who
 * unticks the toggle afterwards keeps it off. The mods root is the mod runtime's own (mod_runtime_root: its
 * manager's, set at mod_runtime_initialize before any activation); activation runs on the main thread
 * (start_mod_session), where the in-game menu edits the selection too (psx_mod_feature_enable, psx_mod_save_selection: main thread). Any failure is logged and changes
 * nothing. */
constexpr const char* DW15_RETIRED =
    "Digimon World 1.5 has retired; its Digimon are now the 1.5 Digimon toggle, turned on for your next start, which "
    "converts your 1.5 saves";
bool g_retired_osd;  /* shown at the next VBlank: the on-screen message's time starts when it is pushed */

/* state.toml's [[feature]] package/feature is enabled (absent: no). Throws when the file cannot be read. */
bool state_enables(const fs::path& state, const std::string& package, const std::string& feature) {
    std::ifstream in(state, std::ios::binary);
    if (!in) throw std::runtime_error("cannot open it");
    std::istringstream is(std::string((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>()));
    const ContentValue st = toml::parse<toml::discard_comments, std::map, std::vector>(is, "state.toml");
    if (!st.contains("feature")) return false;
    for (const ContentValue& f : toml::find(st, "feature").as_array())
        if (toml::find_or<std::string>(f, "package_id", "") == package && toml::find_or<std::string>(f, "id", "") == feature)
            return toml::find_or<bool>(f, "enabled", false);
    return false;
}

void retire_dw15() {
    const fs::path root = PSXRecompV4::mod_runtime_root();
    const fs::path state = root / "state.toml", marker = root / "dw15-retired.txt";
    std::error_code ec;
    if (root.empty() || fs::exists(marker, ec) || !fs::exists(state, ec)) return;
    bool already;  /* the player ticked the toggle already: only the marker, so a later untick sticks */
    try {
        if (!state_enables(state, "dw.1_5", "dw15")) return;
        already = state_enables(state, "dw.dw15digimon", "dw15-digimon");
    } catch (const std::exception& e) {
        plan_log(std::string("1.5 retired: state.toml not read, nothing changed: ") + e.what());
        return;
    }
    if (!already) {
        const bool on = psx_mod_feature_enable("dw.dw15digimon", "dw15-digimon", 1);
        bool saved = on && psx_mod_save_selection();
        try {  /* saved, and the file says so (a netplay match's selection is never written) */
            saved = saved && state_enables(state, "dw.dw15digimon", "dw15-digimon");
        } catch (const std::exception&) {
            saved = false;
        }
        if (!saved) {
            if (on) psx_mod_feature_enable("dw.dw15digimon", "dw15-digimon", 0);
            plan_log("1.5 retired: the 1.5 Digimon toggle could not be turned on and saved, nothing changed");
            return;
        }
    }
    std::ofstream out(marker, std::ios::binary);
    out << DW15_RETIRED << '\n';
    out.close();
    if (!out) plan_log("1.5 retired: mods/dw15-retired.txt could not be written");
    if (already) return;
    plan_log(DW15_RETIRED);
    g_retired_osd = true;
}

void content_activate() {
    {
        std::lock_guard<std::mutex> art_lock(g_art_mu);
        g_art_built = false;
        g_art.clear();
    }
    std::lock_guard<std::mutex> lock(g_mu);
    g_active = g_filled = g_wait_heap = g_have_stock = g_slots_ready = g_saves_converted = false;
    {
        std::lock_guard<std::mutex> convert_lock(g_convert_mu);
        g_convert_text.clear();
    }
    g_stock = {};
    g_packs_dir.clear();
    std::memset(g_hash, 0, sizeof g_hash);
    content_slots_set_digimon(nullptr);
    content_saves_activate(nullptr, nullptr, nullptr);
    content_flags_activate(nullptr);
    content_finisher_activate(nullptr, nullptr);
    content_starter_activate(nullptr, nullptr);
    content_egg_activate(nullptr, nullptr);
    content_items_activate(nullptr, nullptr);
    content_maps_activate(nullptr, nullptr, nullptr);
    content_assets_house_place(-1, -1);
    g_guide_key.clear();
    g_entries.clear();
    g_edges.clear();
    g_reg = {};
    g_text = g_fill_text = "";
    {
        std::lock_guard<std::mutex> bind_lock(g_bind_mu);
        g_bind_text.clear();
    }
    retire_dw15();
    const uint32_t block = psx_mod_alloc_guest_memory(CONTENT_ARENA_SIZE, 16);
    if (block != CONTENT_ARENA_BASE) {
        char b[160];
        std::snprintf(b, sizeof b, "the block came back at %08X, not %08X, where dw.core's patches point: disabled",
                      (unsigned)block, (unsigned)CONTENT_ARENA_BASE);
        g_text = std::string(b) + "\n";
        plan_log(b);
        return;
    }
    content_items_icons_activate();
    /* A test seam (verify_content.py activation_fail): nothing a player can put in the packs folder throws here. */
    const char* fault = std::getenv("DW_CONTENT_FAULT");  /* "activate": the load throws; "fallback": its fallback too */
    try {
        if (fault) throw std::runtime_error(std::string("DW_CONTENT_FAULT=") + fault);
        std::string err, source;
        g_have_stock = content_stock_from_iso(disc_sector, nullptr, &g_stock, &err) == 0;
        g_stock.model_bytes = [](int i, std::vector<uint8_t>* b) {  /* a stock model's bytes, for sleep_anim */
            if (i < 0 || (size_t)i >= g_stock.model_extents.size()) return false;
            const auto [lba, size] = g_stock.model_extents[i];
            if (size > CONTENT_MODEL_MAX) return false;
            b->assign(((size_t)size + 2047) / 2048 * 2048, 0);
            for (uint32_t k = 0; k * 2048 < size; ++k)
                if (!disc_sector(nullptr, lba + k, reinterpret_cast<char*>(b->data()) + k * 2048)) return false;
            b->resize(size);
            return true;
        };
        source = g_have_stock ? "stock keys from the disc (" + std::to_string(g_stock.digimon.size()) + " Digimon, " +
                                    std::to_string(g_stock.moves.size()) + " moves, " +
                                    std::to_string(g_stock.models.size()) + " models)"
                              : "stock keys unchecked: " + err;
        char path[1024] = {0};
        psx_mod_current_resource_path("packs", path, sizeof path);
        ContentReport rep;
        /* The pack folders launcher toggles carry, each hashed after the packs, when their feature is in the committed
         * plan: the 1.5 Digimon toggle's (content/dw15_prepare.cpp fills it at Play), the Hidden Glade's, the map
         * folder dw.glade inside the dw.newmaps package (tools/gen_newmap.py), the Abandoned Factory's, the map
         * folder dw.factory inside the dw.newmaps.factory package (tools/gen_factory.py), the Black Market's, the
         * map folder dw.market inside the dw.newmaps.market package (tools/gen_market.py), and the port's own moves, the
         * pack dw.moves inside the dw.moves package (tools/gen_moves.py), whose hidden feature each map's
         * [[requirement]] turns on while that map is on. */
        std::vector<std::string> extras;
        char generated[1024] = {0};
        if (psx_mod_resource_path("dw.dw15digimon", "dw15-digimon", "generated", generated, sizeof generated))
            extras.push_back(generated);
        char glade[1024] = {0};
        if (psx_mod_resource_path("dw.newmaps", "glade", "pack", glade, sizeof glade)) extras.push_back(glade);
        char factory[1024] = {0};
        if (psx_mod_resource_path("dw.newmaps.factory", "factory", "pack", factory, sizeof factory))
            extras.push_back(factory);
        char market[1024] = {0};
        if (psx_mod_resource_path("dw.newmaps.market", "market", "pack", market, sizeof market)) extras.push_back(market);
        char moves[1024] = {0};
        if (psx_mod_resource_path("dw.moves", "moves", "pack", moves, sizeof moves)) extras.push_back(moves);
        content_load(path, g_have_stock ? &g_stock : nullptr, &g_reg, &rep, extras);
        rep.stock_source = source;  /* after the load, which starts the report afresh */
        std::string edges;
        build_slots(&edges);
        content_assets_activate(&g_stock, &g_reg);
        content_finisher_activate(&g_stock, &g_reg);
        content_starter_activate(&g_stock, &g_reg);
        content_egg_activate(&g_stock, &g_reg);
        content_items_activate(&g_stock, &g_reg);
        std::vector<std::string> map_lines;
        content_maps_activate(&g_stock, &g_reg, &map_lines);
        g_guide_key.clear();
        for (const auto& [key, e] : g_reg.entries) {  /* the first guide by key (dw_house.cpp) */
            if (e.pack == "stock" || !e.type || std::strcmp(e.type->type, "digimon")) continue;
            const ContentValue* gv = content_field(content_fields(e), "guide");
            if (gv && gv->is_boolean() && gv->as_boolean()) {
                g_guide_key = key;
                break;
            }
        }
        g_packs_dir = path;
        content_saves_activate(&g_reg, bind_key, plan_log);
        content_flags_activate(&g_reg);
        uint8_t folder[32];
        folder_sha256(path, folder);
        const uint64_t h = content_registry_hash(&g_reg);
        /* registry hash || folder_sha256(packs) || folder_sha256(each extra, in order): with no extras, the bytes the
         * hash has always covered, so a save state keeps its namespace. */
        std::vector<uint8_t> cat(40 + 32 * extras.size());
        for (int i = 0; i < 8; ++i) cat[i] = (uint8_t)(h >> (8 * i));
        std::memcpy(cat.data() + 8, folder, 32);
        std::string extra_lines;
        for (size_t i = 0; i < extras.size(); ++i) {
            folder_sha256(extras[i], cat.data() + 40 + 32 * i);
            extra_lines += "generated pack folder: " + extras[i] + ", folder sha256 " + hex(cat.data() + 40 + 32 * i, 32) +
                           "\n";
        }
        psx_sha256_compute(cat.data(), cat.size(), g_hash);
        std::vector<char> text(16384);
        content_report_text(&rep, text.data(), text.size());
        std::string report = text.data();
        if (!report.empty() && report.back() != '\n') report += '\n';
        char hb[24];
        std::snprintf(hb, sizeof hb, "%016llx", (unsigned long long)h);
        g_text = std::string("packs folder: ") + (path[0] ? path : "(none)") + "\n" + extra_lines + source +
                 "\nregistry hash " + hb + ", folder sha256 " + hex(folder, 32) + ", arena hash " + hex(g_hash, 8) +
                 "\n" + report + edges +
                 std::to_string(g_entries.size()) + " pack Digimon for the slots\n";
        for (const std::string& l : map_lines) g_text += l + "\n";
        g_active = true;
        plan_log(g_text.substr(0, g_text.size() && g_text.back() == '\n' ? g_text.size() - 1 : g_text.size()));
    } catch (...) {
        const char* what = "an unknown error";
        try {
            throw;
        } catch (const std::exception& ex) {
            what = ex.what();
        } catch (...) {
        }
        /* The block is allocated and dw.core's patches read it from the first table read on, so the stock fill must
         * still run at initializeHeap (g_active on, whatever follows). First what cannot throw: no slots, no saves,
         * no asset files, the no-packs hash. Then the no-packs registry and slots, and a save naming a pack Digimon is
         * refused as from a missing pack. If that fails too, nothing escapes: dw.content stays inert (no packs, slots
         * or saves) with an ERROR, and only the stock fill runs. */
        g_entries.clear();
        g_edges.clear();
        g_slots.entries.clear();
        g_slots_ready = false;
        content_slots_set_digimon(nullptr);
        content_items_activate(nullptr, nullptr);  /* its entries point into g_reg, reset below */
        content_maps_activate(nullptr, nullptr, nullptr);
        content_saves_activate(nullptr, nullptr, nullptr);
        content_assets_activate(&g_stock, &g_reg);
        static const char marker[] = "dw.content: no packs, activation failed";
        psx_sha256_compute((const uint8_t*)marker, sizeof marker - 1, g_hash);
        g_active = true;
        try {
            g_text = std::string("the packs could not be loaded: ") + what + "; playing with no packs\n";
            g_reg = {};
            std::string none;
            if (fault && !std::strcmp(fault, "fallback")) throw std::runtime_error("DW_CONTENT_FAULT=fallback");
            build_slots(&none);
            content_items_activate(&g_stock, &g_reg);
            content_saves_activate(&g_reg, bind_key, plan_log);
        } catch (...) {
            g_slots_ready = false;
            content_slots_set_digimon(nullptr);
            content_items_activate(nullptr, nullptr);
            content_saves_activate(nullptr, nullptr, nullptr);
            try {
                g_text = std::string("ERROR: the packs could not be loaded (") + what + ") and the no-packs fallback "
                         "failed too: dw.content is inert (no packs, slots or saves); the arena still gets the stock "
                         "rows\n";
            } catch (...) {
            }
        }
        try {
            plan_log(g_text.substr(0, g_text.size() && g_text.back() == '\n' ? g_text.size() - 1 : g_text.size()));
        } catch (...) {
        }
    }
}

void content_heap_entry(struct CPUState*, uint32_t) {
    psx_mod_counter_add("content.hook.heap", 1);  /* verify_content.py boot_state: the re-boot reached it */
    g_wait_heap = false;
    ensure_filled(true);
}

/* ---- the slot sweep and the `content slot` debug command ---------------------------------------------------------
 * The sweep runs at every map load, after the new map's records are placed (loadMap calls loadMapCollisionData right
 * after loadMapEntities, src/main/map.c:4072-4081): a function override that always declines, so the stock body runs.
 * An override is consulted by the dispatcher before every backend, and by the interpreter's jal resolution
 * (func_override.h); loadMap reaches it by jal. So the old map's records are no longer counted and the new map's are. */
#define LOAD_MAP_COLLISION 0x800C0A90u  /* loadMapCollisionData (a #define: gen_content_core.py check_hooked reads it) */

/* Jijimon's house (dw_house.cpp): in the small house (row 218) and the back room (206), with dw.house's served script
 * bound (237, 239), the guide is the first Digimon by key with `guide = true`, bound now (slots rotate) and placed over
 * Botamon (type 1): his record, the row's LOAD_DIGIMON / SET_DIGIMON 1 and the Airdramon scene's UNLOAD_DIGIMON 1.
 * Anywhere else, or with no guide or no free slot (logged), Botamon stays. */
void house_guide_place() {
    const uint16_t row = psx_mod_read_half(0x80134FFEu), sid = psx_mod_read_half(0x80134FC0u);  /* CURRENT_SCREEN_ID, CURRENT_SCRIPT_ID */
    int32_t v = -1;
    if (!g_guide_key.empty() && ((row == 218 && sid == 237) || (row == 206 && sid == 239))) {
        std::string why;
        v = dw_content_bind_key(g_guide_key, &why);
        if (v < 0) plan_log("the guide " + g_guide_key + " cannot stand in Jijimon's house: " + why + "; Botamon stays");
    }
    content_assets_house_place(v >= 0 ? 1 : -1, v);
}

int ov_map_loaded(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.mapload");  /* which backend made the call (verify_content.py slots_free) */
    dw_house_map_loaded();  /* Biyomon's record (dw_house.cpp), whatever the content system's state */
    if (!g_active || !g_filled) return 0;
    house_guide_place();
    content_assets_map_loaded();
    for (const std::string& l : content_maps_map_loaded()) plan_log(l);  /* first: a freed row's cast is let go below */
    if (g_slots_ready)
        for (const std::string& l : slot_sweep(g_slots)) plan_log(l);
    content_items_map_loaded();
    content_shops_restore(true);  /* after the sweep: every item priced as its own (content_items.h) */
    return 0;
}

/* `content slot bind <key>...` runs on the debug server's thread: the binds are queued and made at the next VBlank, on
 * the emulation thread, and their results logged for `content slot log`; a pack item key binds in the item table
 * (content_items.h), any other as a Digimon. `content slot place <stock type> <key>` (the debug map record,
 * content_assets_place; the key must be bound by then), `content slot place off` and, in test builds, `content item
 * give <key> <count>` are queued the same way. */
std::mutex g_slot_mu;
std::vector<std::string> g_slot_queue;
std::string g_slot_log;

#ifdef DW_TEST_HOOKS
/* `content map entrance <host row> <slot> <row,col;row,col...> <target row> <target exit> [<back x> <back z>
 * <facing>] [hash=<hex>]` (test builds): one more entrance (content_maps.h) with stock rows on both sides, guarded by
 * the host file's stock hash read from the disc now, or by the hash given. Emulation thread (the disc read). */
std::string map_entrance_test(const std::string& args) try {
    std::istringstream in(args);
    MapEntrance e{};
    std::string cells, tok;
    int bx = 0, bz = 0, facing = 0;
    if (!(in >> e.host_row >> e.slot >> cells >> e.target_row >> e.target_exit)) return " refused: usage";
    bool hashed = false;
    std::vector<std::string> rest;
    while (in >> tok) rest.push_back(tok);
    if (!rest.empty() && !rest.back().compare(0, 5, "hash=")) {
        e.host_hash = (uint32_t)std::stoul(rest.back().substr(5), nullptr, 16);
        hashed = true;
        rest.pop_back();
    }
    if (rest.size() == 3) bx = std::stoi(rest[0]), bz = std::stoi(rest[1]), facing = std::stoi(rest[2]);
    else if (!rest.empty()) return " refused: usage";
    for (size_t at = 0; at < cells.size();) {
        const size_t semi = std::min(cells.find(';', at), cells.size()), comma = cells.find(',', at);
        if (comma == std::string::npos || comma > semi) return " refused: cells are row,col;row,col...";
        e.cells.emplace_back(std::stoi(cells.substr(at, comma - at)),
                             std::stoi(cells.substr(comma + 1, semi - comma - 1)));
        at = semi + 1;
    }
    e.back_x = (int16_t)bx, e.back_y = 0, e.back_z = (int16_t)bz, e.back_facing = (int16_t)facing;
    e.key = "test:entrance/" + std::to_string(e.host_row) + "." + std::to_string(e.slot);
    if (!hashed && !content_maps_stock_hash(e.host_row, &e.host_hash)) return " refused: the host's MAP cannot be read";
    content_maps_add_entrance(e);  /* beside the folders' entrances */
    char b[32];
    std::snprintf(b, sizeof b, " ok hash %08x", e.host_hash);
    return b;
} catch (...) {
    return " refused: usage";
}
#endif

void slot_queue_run() {
    std::vector<std::string> q;
    {
        std::lock_guard<std::mutex> lock(g_slot_mu);
        q.swap(g_slot_queue);
    }
    std::string out;
    for (const std::string& key : q) {
        std::string why;
        if (key == "saveflags") {  /* `content save flags set` */
            out += "save flags " + content_save_flags(true);
            continue;
        }
        if (!key.compare(0, 4, "var ")) {  /* "var <pack> <name> <value>" */
            std::istringstream in(key.substr(4));
            std::string pack, name;
            long long value = 0;
            in >> pack >> name >> value;
            out += "var " + pack + " " + name + " = " + std::to_string(value) +
                   (content_var_set(pack, name, (int32_t)value, &why) ? " ok" : " refused: " + why) + "\n";
            continue;
        }
        if (!key.compare(0, 8, "starter ")) {  /* "starter <key>" binds and chooses it; "starter off" clears */
            const std::string k = key.substr(8);
            const uint32_t e = k == "off" ? 0 : entry_index_of(k);
            const int v = e ? slot_bind(g_slots, e, &why) : 0;
            const bool ok = (k == "off" || v > 0) && content_starter_choose(v > 0 ? (uint32_t)v : 0, &why);
            out += key + (ok ? " -> " + std::to_string(v) : " refused: " + (e ? why : std::string("not a pack Digimon")))
                   + "\n";
            continue;
        }
        if (!key.compare(0, 4, "egg ")) {  /* "egg <key>" forces the next rebirth's egg; "egg off" clears */
            const bool ok = content_egg_force(key.substr(4), &why);
            out += key + (ok ? std::string(" ok") : " refused: " + why) + "\n";
            continue;
        }
        if (!key.compare(0, 6, "place ")) {
            std::istringstream in(key.substr(6));
            std::string from, k;
            in >> from >> k;
            const int v = from == "off" ? -1 : slot_of(g_slots, entry_index_of(k));
            if (from == "off") content_assets_place(-1, -1);
            else if (v >= 0) content_assets_place(std::stoi(from), v);
            out += key + (from == "off" ? "" : v >= 0 ? " -> " + std::to_string(v) : " refused: not bound") + "\n";
            continue;
        }
#ifdef DW_TEST_HOOKS
        if (!key.compare(0, 14, "move test add ")) {  /* "move test add <key> <name>": a fake technique (test builds) */
            std::istringstream in(key.substr(14));
            std::string k, name;
            in >> k;
            std::getline(in >> std::ws, name);
            const uint32_t i = dw_move_add_test(k.c_str(), name.c_str());
            out += key + (i ? " -> " + std::to_string(i) : std::string(" refused")) + "\n";
            continue;
        }
        if (!key.compare(0, 11, "move teach ")) {  /* "move teach <key>": a pack move learned (test builds) */
            const std::string k = key.substr(11);
            uint32_t i = 0;
            if (dw_content_learn_key(k))
                for (i = DW_MOVE_FIRST_EXTRA; i < dw_move_count() && k != dw_move_get(i)->key; ++i) {}
            out += key + (i ? " -> " + std::to_string(i) : std::string(" refused")) + "\n";
            continue;
        }
        if (!key.compare(0, 10, "item give ")) {  /* "item give <key> <count>" (test builds) */
            std::istringstream in(key.substr(10));
            std::string k;
            int n = 0;
            in >> k >> n;
            out += key + content_items_give(k, n) + "\n";
            continue;
        }
        if (!key.compare(0, 10, "item icon ")) {  /* "item icon <key|stock>" (test builds) */
            out += key + content_items_icon_test(key.substr(10)) + "\n";
            continue;
        }
        if (!key.compare(0, 13, "map entrance ")) {  /* the `content map entrance` verb (test builds) */
            out += key + map_entrance_test(key.substr(13)) + "\n";
            continue;
        }
        if (!key.compare(0, 21, "map unbind-character ")) {  /* "map unbind-character <key> <name>" (test builds) */
            std::istringstream in(key.substr(21));
            std::string k, name;
            in >> k >> name;
            out += key + content_map_unbind_character_test(k, name) + "\n";
            continue;
        }
        if (!key.compare(0, 16, "map test-script ")) {  /* "map test-script <key> [<token>...]" (test builds) */
            std::istringstream in(key.substr(16));
            std::string k, tokens;
            in >> k;
            std::getline(in >> std::ws, tokens);
            out += "map test-script " + k + content_map_test_script(k, tokens) + "\n";
            continue;
        }
        if (!key.compare(0, 9, "map bind ")) {  /* the `content map bind` verb (test builds) */
            const int v = content_map_bind(key.substr(9), &why);
            out += key + (v >= 0 ? " -> " + std::to_string(v) : " refused: " + why) + "\n";
            continue;
        }
#endif
        if (content_items_known(key)) {
            const int v = content_items_bind(key, &why);
            out += "bind " + key + (v >= 0 ? " -> " + std::to_string(v) : " refused: " + why) + "\n";
            continue;
        }
        const uint32_t e = entry_index_of(key);
        const int v = e ? slot_bind(g_slots, e, &why) : -1;
        out += "bind " + key + (v >= 0 ? " -> " + std::to_string(v) : " refused: " + (e ? why : "not a pack Digimon")) +
               "\n";
    }
    std::lock_guard<std::mutex> lock(g_slot_mu);
    g_slot_log += out;
}

std::string slot_command(std::istringstream& in) {
    std::string verb, arg;
    in >> verb;
    if (verb == "bind") {
        std::lock_guard<std::mutex> lock(g_slot_mu);
        while (in >> arg) g_slot_queue.push_back(arg);
        return "queued " + std::to_string(g_slot_queue.size()) + "\n";
    }
    if (verb == "place") {
        std::string from, key;
        in >> from >> key;
        const bool number = !from.empty() && from.size() <= 3 && from.find_first_not_of("0123456789") == std::string::npos;
        if (from != "off" && (key.empty() || !number))
            return "usage: slot place <stock type> <key> | place off\n";
        std::lock_guard<std::mutex> lock(g_slot_mu);
        g_slot_queue.push_back("place " + from + (key.empty() ? "" : " " + key));
        return "queued " + std::to_string(g_slot_queue.size()) + "\n";
    }
    if (verb == "egg") {
        in >> arg;
        if (arg.empty()) return "usage: slot egg <key> | egg off\n";
        std::lock_guard<std::mutex> lock(g_slot_mu);
        g_slot_queue.push_back("egg " + arg);
        return "queued " + std::to_string(g_slot_queue.size()) + "\n";
    }
    if (verb == "starter") {
        in >> arg;
        if (arg.empty()) return "usage: slot starter <key> | starter off\n";
        std::lock_guard<std::mutex> lock(g_slot_mu);
        g_slot_queue.push_back("starter " + arg);
        return "queued " + std::to_string(g_slot_queue.size()) + "\n";
    }
    if (verb == "log") {
        in >> arg;
        std::lock_guard<std::mutex> lock(g_slot_mu);
        const size_t from = arg.empty() ? 0 : std::stoul(arg);
        return from < g_slot_log.size() ? g_slot_log.substr(from) : std::string();
    }
    if (!verb.empty())
        return "usage: slot [bind <Digimon or item key>... | place <stock type> <key> | place off | starter <key> | "
               "starter off | egg <key> | log [from]]\n";
    uint32_t bound = 0, reserved = 0;
    for (uint32_t i = 0; i < CONTENT_N_SLOTS; ++i) {
        const uint32_t row = A + CONTENT_OFF_SLOT_TABLE + i * CONTENT_SLOT_ROW;
        bound += psx_mod_read_word(row) != 0;
        reserved += (psx_mod_read_byte(row + 6) & CONTENT_SLOT_RESERVED) != 0;
    }
    std::lock_guard<std::mutex> lock(g_slot_mu);
    return "slots " + std::to_string(CONTENT_N_SLOTS) + " bound " + std::to_string(bound) + " reserved " +
           std::to_string(reserved) + " entries " + std::to_string(g_entries.size()) + " queued " +
           std::to_string(g_slot_queue.size()) + "\n";
}

/* Each save on a 1.5 card not yet converted becomes a save of the 1.5 Digimon pack on the stock card of the same
 * number, when that pack is loaded (the 1.5 Digimon toggle: its generated folder holds ids.toml). A slot's 1.5 card is
 * where 1.5 kept it: memcard_path_in_subdir(the slot's card, "dw15"), saves/dw15/card<n>.mcd by default, or beside a
 * card file the player chose. On the emulation thread, at the first VBlank a card has a file: before the game reads
 * a card. The live card is read and written whole (memcard_export_raw, memcard_import_raw, which flushes it to its
 * file). The marker and the report go beside the first enabled slot's 1.5 card, whether or not it exists. */
void convert_dw15_saves() {
    std::string card[2];
    uint8_t magic[2];
    int present = 0, dirty = 0;
    for (int n = 0; n < 2; ++n) {
        const char* path = nullptr;
        if (memcard_debug_info(n, &path, magic, &present, &dirty) == 0 && path) card[n] = path;
    }
    if (card[0].empty() && card[1].empty()) return;  /* not yet */
    g_saves_converted = true;
    const auto pk = std::find_if(g_reg.packs.begin(), g_reg.packs.end(), [](const ContentPack& p) {
        std::error_code ec;
        return p.id == "dw15" && std::filesystem::exists(std::filesystem::u8path(p.root + "/" + p.folder + "/ids.toml"), ec);
    });
    if (pk == g_reg.packs.end()) return;  /* the 1.5 Digimon toggle is off: nothing to convert into */
    Dw15Target t[2];
    std::filesystem::path dw15_dir;
    std::error_code ec;
    bool any = false;
    for (int n = 0; n < 2; ++n) {
        if (card[n].empty()) continue;
        char sub[1024];
        memcard_path_in_subdir(sub, sizeof sub, card[n].c_str(), "dw15");
        t[n].card_path = card[n];
        t[n].dw15_path = sub;
        if (dw15_dir.empty()) dw15_dir = std::filesystem::u8path(sub).parent_path();  /* the first slot's, always */
        any |= std::filesystem::exists(std::filesystem::u8path(sub), ec);
    }
    if (!any) return;  /* no 1.5 card */
    std::vector<std::string> lines;
    std::ifstream in(std::filesystem::u8path(pk->root + "/" + pk->folder + "/ids.toml"), std::ios::binary);
    const std::string ids_text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    Dw15Ids ids;
    std::string err;
    if (!g_have_stock) {
        lines.push_back("not converted: the disc's Digimon could not be read");
    } else if (!dw15_ids_parse(ids_text, &ids, &err)) {
        lines.push_back("not converted: the 1.5 pack's ids.toml cannot be read (" + err + ")");
    } else {
        for (int n = 0; n < 2; ++n) {
            t[n].record_path = content_saves_record_path(n);
            t[n].read = [n](std::vector<uint8_t>* out, std::string* why) {
                out->assign(DW15_CARD_BYTES, 0);
                return memcard_export_raw(n, out->data()) == 0 || (*why = "the card is not inserted", false);
            };
            t[n].write = [n](const std::vector<uint8_t>& b, std::string* why) {
                if (b.size() != DW15_CARD_BYTES || memcard_import_raw(n, b.data()) != 0)
                    return *why = "the card refused it", false;
                memcard_flush(n);
                return true;
            };
        }
        lines = dw15_saves_run(dw15_dir.u8string(), t, ids, g_stock.digimon_moves, pk->id + " " + pk->version,
                               content_items_known(pk->id + ":item/glimpup_gem"));
    }
    std::string text;
    for (const std::string& l : lines) {
        plan_log("1.5 saves: " + l);
        text += l + "\n";
    }
    /* One toast at a time (host_osd_push replaces the last): the conversion and the Gems' hand-back share it, 63
     * characters at most. A save left behind (no free slot, say) is said at every start until it converts. */
    if (const char* toast = dw15_start_toast(lines)) host_osd_push(toast, 10000);
    std::lock_guard<std::mutex> lock(g_convert_mu);
    g_convert_text = text;
}

void content_vblank() {
    if (g_retired_osd) {  /* the whole text is in the log and mods/dw15-retired.txt: the screen holds 63 characters */
        g_retired_osd = false;
        host_osd_push("1.5 retired: toggle on next start, see mods/dw15-retired.txt", 10000);
    }
    if (!g_active) return;
    if (!g_saves_converted) convert_dw15_saves();
    if (!g_filled) {
        if (psx_mod_game_started() && !g_wait_heap) ensure_filled(false);
        return;
    }
    slot_queue_run();
    /* A flee from a pack screen's `fight` leaves pstat 0xFA set (its section never reaches the clear at its end,
     * docs/CONTENT.md "Characters and fights"): on the field with no script running it is stale wherever the flee
     * landed, stock screen or pack, so the next fight is not made predefined. Every predefined fight sets it inside a
     * running script and is in battle before the script ends. */
    constexpr uint32_t PSTAT_PREDEFINED = 0x801BE031u + 0xFA, IS_SCRIPT_PAUSED = 0x80134FF4u, GAME_STATE = 0x80134F0Au;
    if (psx_mod_read_byte(PSTAT_PREDEFINED) == 1 && psx_mod_read_word(IS_SCRIPT_PAUSED) == 1 &&
        !psx_mod_read_byte(GAME_STATE)) {  /* on the field: never while a battle loads or runs */
        psx_mod_write_byte(PSTAT_PREDEFINED, 0);
        psx_mod_counter_add("content.map.stale_fa_cleared", 1);
    }
    content_service_vblank();  /* the market's evolution service: requests 1, 2 and 4 (content_services.h) */
    content_shops_restore();   /* no pack shop's Buy pane up: its goods' prices their own again (content_items.h) */
    content_starter_vblank();
    content_egg_vblank();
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
 * the game never runs on the other set's rows. A state from before the executable loaded (rewind keeps boot-time
 * states) brings the unfilled block: it is filled again when the game reaches initializeHeap. */
void content_savestate() {
    content_saves_savestate();  /* a refusal or a save in progress belongs to the session before the load */
    if (!g_active) return;
    if (psx_mod_read_word(CONTENT_STOCK_PROBE) != CONTENT_STOCK_PROBE_WORD) {
        g_filled = false;
        g_wait_heap = true;
        return;
    }
    uint8_t h[32];
    for (uint32_t i = 0; i < 32; ++i) h[i] = psx_mod_read_byte(A + CONTENT_OFF_REGISTRY_HASH + i);
    g_filled = true;
    g_wait_heap = false;
    g_radius_seen = psx_mod_read_half(STOCK_RADIUS0);  /* the restored old copy's word is the baseline for the cheat */
    if (!std::memcmp(h, g_hash, 32)) {
        content_saves_flag_rows();  /* a Phase B state's flag rows to their bits: this pack set's only */
        content_shops_restore();    /* unless the state has a pack shop's Buy pane up (it keeps the shop's prices) */
        house_guide_place();  /* the restored room's guide (the mapping is host state) */
        return;
    }
    psx_mod_counter_add("content.savestate_other_packs", 1);
    plan_log("this savestate was made with other content packs (hash " + hex(h, 8) + ", this session " +
             hex(g_hash, 8) + "): its species rows are replaced with this session's; content it names that these "
             "packs lack is not restored");
    /* a mid-fight lend plays on with the state's records, names and alias tables; its exit restores them */
    content_move_across_fill([] {
        try {
            fill();
        } catch (...) {
        }
    });
    /* the other set's egg pick, box and starter choice name its list: dropped, the baby table back to stock */
    content_egg_reset();
    for (uint32_t i = 0; i < CONTENT_STRIDE_STARTER_STATE; ++i) psx_mod_write_byte(A + CONTENT_OFF_STARTER_STATE + i, 0);
    house_guide_place();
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
constexpr uint32_t DW_HAS_DIGIMON_RAISED = 0x800FF824u;  /* hasDigimonRaised (dw_roster_flags.c hooks both) */
constexpr uint32_t DW_SET_DIGIMON_RAISED = 0x800FF7F8u;  /* setDigimonRaised */
constexpr uint32_t GUEST_SET = 0x100u;                   /* a queued species with this added: the set call */
std::vector<uint32_t> g_guest_raised;  /* species queued for a guest call at tickConditions' next entry */
std::string g_guest_raised_log;        /* "<species> <answer>" lines; "set <species>" for a set call */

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
    content_service_tick(cpu);  /* the market's evolution service: request 3, behind tickConditions' guards */
    dw_moves_tick(cpu);  /* `content moves oracle`, when queued */
    std::vector<uint8_t> q;
    {
        std::lock_guard<std::mutex> lock(g_evo_mu);
        /* `content raised guest <species>`: hasDigimonRaised called through the guest's own dispatch (its hook) */
        for (const uint32_t s : g_guest_raised) {
            const bool set = s & GUEST_SET;
            const uint32_t v = psx_mod_call_guest_uncharged(cpu, set ? DW_SET_DIGIMON_RAISED : DW_HAS_DIGIMON_RAISED,
                                                            cpu->gpr[31], s & 0xFFu, 0, 0, 0, 0, nullptr);
            g_guest_raised_log += set ? "set " + std::to_string(s & 0xFFu) + "\n"
                                      : std::to_string(s) + " " + std::to_string(v) + "\n";
        }
        g_guest_raised.clear();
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
    std::vector<uint8_t> keep_raised(CONTENT_ROWS_RAISED_SET);  /* dw_species_set_raised writes 63-65 there */
    for (uint32_t i = 0; i < CONTENT_ROWS_RAISED_SET; ++i) keep_raised[i] = psx_mod_read_byte(RAISED + i);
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
    for (uint32_t i = 0; i < CONTENT_ROWS_RAISED_SET; ++i) psx_mod_write_byte(RAISED + i, keep_raised[i]);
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

/* `content var get <pack> <name>` reads the variable (guest memory, from the debug thread, as the slot status does);
 * `content var set <pack> <name> <value>` is queued like a bind and its result logged for `content slot log`;
 * `content var list` lists them. Part 1's only users of pack variables are this command and the tests. */
std::string var_command(std::istringstream& in) {
    std::string verb, pack, name, value;
    in >> verb >> pack >> name >> value;
    if (verb == "list") return content_var_list();
    if (verb == "get" && !name.empty()) {
        int32_t v = 0;
        return content_var_get(pack, name, &v) ? std::to_string(v) + "\n" : "unset\n";
    }
    if (verb == "set" && !value.empty() && value.size() <= 11 &&
        value.find_first_not_of("-0123456789") == std::string::npos && pack.size() <= CONTENT_KEY_MAX &&
        name.size() <= CONTENT_KEY_MAX) {
        const long long v = std::stoll(value);
        if (v < INT32_MIN || v > INT32_MAX) return "a value is a 32-bit whole number\n";
        std::lock_guard<std::mutex> lock(g_slot_mu);
        g_slot_queue.push_back("var " + pack + " " + name + " " + std::to_string(v));
        return "queued " + std::to_string(g_slot_queue.size()) + "\n";
    }
    return "usage: var [get <pack> <name> | set <pack> <name> <value> | list]\n";
}

/* Debug command `content`: report [from], keys [from], get <key>, evo [+<states>|run|@<from>], slot ..., var ...,
 * save log [from], save flags [set]; in test builds also move test add, move teach, select test, item give, item
 * icon, map entrance and shop key. Replies are cut to the harness's 1 KiB, so long texts page by byte offset. */
int content_command(const char* args, char* reply, int cap) {
    try {
        std::lock_guard<std::mutex> lock(g_mu);
        std::istringstream in(args ? args : "");
        std::string verb, arg;
        in >> verb;
        if (verb == "slot") {
            std::snprintf(reply, (size_t)cap, "%s", slot_command(in).c_str());
            return 0;
        }
        if (verb == "var") {
            std::snprintf(reply, (size_t)cap, "%s", var_command(in).c_str());
            return 0;
        }
        if (verb == "flag") {  /* `flag <pack> <name>`: the pack flag's bit, 1 or 0 (0 for a name no script flags) */
            std::string pack, name;
            in >> pack >> name;
            int p = 0;
            for (size_t i = 0; i < g_reg.packs.size(); ++i)
                if (g_reg.packs[i].id == pack) p = (int)i + 1;
            const bool v = content_flag_get(content_flag_bit(p, name));
            std::snprintf(reply, (size_t)cap, "%s", name.empty() ? "usage: flag <pack> <name>\n" : v ? "1\n" : "0\n");
            return 0;
        }
#ifdef DW_TEST_HOOKS
        if (verb == "move") {  /* `move test add <key> <name>`, `move teach <key>` (test builds only): queued like a
                                * bind, logged likewise */
            std::string test, add, key, name;
            in >> test >> add >> key;
            std::getline(in >> std::ws, name);
            const bool teach = test == "teach" && !add.empty() && key.empty();
            if (!teach && (test != "test" || add != "add" || key.empty() || name.empty())) {
                std::snprintf(reply, (size_t)cap, "usage: move test add <key> <name> | move teach <key>\n");
                return 0;
            }
            std::lock_guard<std::mutex> slot_lock(g_slot_mu);
            g_slot_queue.push_back(teach ? "move teach " + add : "move test add " + key + " " + name);
            std::snprintf(reply, (size_t)cap, "queued %zu\n", g_slot_queue.size());
            return 0;
        }
        /* `select test <package> <feature> <0|1>` (test builds only): the launcher's tick, saved to state.toml
         * (tools/dw15_verify_toggle.py). Debug commands run at the emulation thread's poll, the main thread the
         * in-game menu applies its ticks on too. */
        if (verb == "select") {
            std::string test, package, feature;
            int on = -1;
            in >> test >> package >> feature >> on;
            if (test != "test" || package.empty() || feature.empty() || (on != 0 && on != 1)) {
                std::snprintf(reply, (size_t)cap, "usage: select test <package> <feature> <0|1>\n");
                return 0;
            }
            const bool ok = psx_mod_feature_enable(package.c_str(), feature.c_str(), on) && psx_mod_save_selection();
            std::snprintf(reply, (size_t)cap, "%s\n", ok ? "saved" : "refused");
            return 0;
        }
        if (verb == "item") {  /* `item give <key> <count>`, `item icon <key|stock>` (test builds only): queued like a
                                  bind, logged likewise */
            std::string give, key, n;
            in >> give >> key >> n;
            const bool icon = give == "icon" && !key.empty() && n.empty();
            if (!icon && (give != "give" || key.empty() || n.empty() || n.size() > 2 ||
                          n.find_first_not_of("0123456789") != std::string::npos)) {
                std::snprintf(reply, (size_t)cap, "usage: item give <key> <count 1-99> | item icon <key|stock>\n");
                return 0;
            }
            std::lock_guard<std::mutex> slot_lock(g_slot_mu);
            g_slot_queue.push_back(icon ? "item icon " + key : "item give " + key + " " + n);
            std::snprintf(reply, (size_t)cap, "queued %zu\n", g_slot_queue.size());
            return 0;
        }
        if (verb == "map") {  /* `map entrance ...`, `map bind <key>` (test builds only): queued like a bind, logged
                                 likewise; `map rows`: the pool now (content_maps.h) */
            std::string what, rest;
            in >> what;
            std::getline(in >> std::ws, rest);
            if (what == "rows" && rest.empty()) {
                std::snprintf(reply, (size_t)cap, "%s", content_map_rows_text().c_str());
                return 0;
            }
            if (what == "test-script" && !rest.empty()) {  /* `map test-script <key> [<token>...]` */
                std::lock_guard<std::mutex> slot_lock(g_slot_mu);
                g_slot_queue.push_back("map test-script " + rest);
                std::snprintf(reply, (size_t)cap, "queued %zu\n", g_slot_queue.size());
                return 0;
            }
            if ((what != "entrance" && what != "bind" && what != "unbind-character") || rest.empty()) {
                std::snprintf(reply, (size_t)cap, "usage: map rows | map bind <key> | map unbind-character <key> <name> | "
                              "map entrance <host row> <slot> "
                              "<row,col;...> <target row> <target exit> [<back x> <back z> <facing>] [hash=<hex>]\n");
                return 0;
            }
            std::lock_guard<std::mutex> slot_lock(g_slot_mu);
            g_slot_queue.push_back("map " + what + " " + rest);
            std::snprintf(reply, (size_t)cap, "queued %zu\n", g_slot_queue.size());
            return 0;
        }
#endif
        in >> arg;
        std::string out;
        const auto page = [&](const std::string& s) {
            const size_t from = arg.empty() ? 0 : std::stoul(arg);
            return from < s.size() ? s.substr(from) : std::string();
        };
        if (verb.empty() || verb == "report") {
            std::lock_guard<std::mutex> bind_lock(g_bind_mu);
            out = page(g_text + g_fill_text + g_bind_text);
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
        } else if (verb == "raised" && arg == "guest") {  /* guest [set] <species>: queued; guest alone: the log */
            std::string s;
            in >> s;
            const bool set = s == "set";
            if (set) in >> s;
            std::lock_guard<std::mutex> evo_lock(g_evo_mu);
            if (s.empty() || s.size() > 3 || s.find_first_not_of("0123456789") != std::string::npos ||
                std::stoul(s) > 0xFF) {
                out = g_guest_raised_log;
            } else {
                g_guest_raised.push_back((uint32_t)std::stoul(s) | (set ? GUEST_SET : 0u));
                out = "queued\n";
            }
        } else if (verb == "raised" && !arg.empty()) {  /* hasDigimonRaised for a species, or for a Digimon key */
            const bool number = arg.size() <= 3 && arg.find_first_not_of("0123456789") == std::string::npos;
            out = std::to_string(number ? dw_species_raised((uint32_t)std::stoul(arg)) : dw_content_key_raised(arg));
            out += "\n";
        } else if (verb == "evo") {
            out = evo_command(arg);
        } else if (verb == "chart") {  /* the native chart's layout and state (dw_chart.cpp) */
            out = dw_chart_command(arg, in);
        } else if (verb == "moves") {  /* the Tech screen's list and state, the oracle (dw_moves.cpp) */
            out = dw_moves_command(arg);
        } else if (verb == "save" && arg == "log") {
            std::string from;
            in >> from;
            out = content_save_log(from.empty() ? 0 : std::stoul(from));
        } else if (verb == "save" && arg == "converted") {  /* the 1.5 save conversion's report this activation */
            std::lock_guard<std::mutex> convert_lock(g_convert_mu);
            out = (g_saves_converted ? "ran\n" : "pending\n") + g_convert_text;
        } else if (verb == "save" && arg == "flags") {
            std::string set;
            in >> set;
            if (set == "set") {  /* made at the next VBlank, on the emulation thread; its line goes to `slot log` */
                std::lock_guard<std::mutex> slot_lock(g_slot_mu);
                g_slot_queue.push_back("saveflags");
                out = "queued " + std::to_string(g_slot_queue.size()) + "\n";
            } else {
                out = content_save_flags(false);
            }
#ifdef DW_TEST_HOOKS
        } else if (verb == "shop" && arg == "key") {  /* the open shop's key now (content_shop_key), or none */
            const std::string k = content_shop_key_now();
            out = (k.empty() ? "none" : k) + "\n";
        } else if (verb == "shop" && arg == "open") {  /* pstat 46 and an open pack shop's price words (content_items.h) */
            out = content_shop_open_text();
#endif
        } else {
            out = "usage: report [from] | keys [from] | get <key> | raised <species | key | guest [species]> | "
                  "evo [+<states> | run | @<from>] | chart [detail <key>] | moves [oracle | result] | "
                  "slot [bind <Digimon or item key>... | place <stock type> <key> | place off | log [from]] | "
                  "var [get <pack> <name> | set <pack> <name> <value> | list] | save log [from] | save flags [set] | "
                  "save converted"
#ifdef DW_TEST_HOOKS
                  " | item give <key> <count 1-99> | item icon <key|stock> | shop key | shop open | map rows | map bind <key> | map unbind-character <key> <name> | map test-script <key> [<token>...] | map entrance ... (test builds)"
#endif
                  "\n";
        }
        std::snprintf(reply, (size_t)cap, "%s", out.c_str());
        return 0;
    } catch (...) {
        std::snprintf(reply, (size_t)cap, "error\n");
        return 0;
    }
}
}  // namespace

/* ---- saves (content/content_saves.h) ----------------------------------------------------------------------------
 * The save: createSavegameChecksum's entry (the two save calls) writes the stand-ins; a declining override on
 * MemCardSync (the sync after each save's MemCardWriteFile) writes the record. With the roster on, its own hooks at
 * the checksum and loadSavegame call the content system's (dw_roster_saves.c), so the roster hashes the payload after
 * the stand-ins went in and judges it before the keys come back; these hooks then stand aside (Versus mode's too). The load: an
 * override on createSavegameChecksum refuses at Continue's compare, one on setMemoryCardReadError returns that error
 * box to the card choice, and loadSavegame's entry binds the keys. Overrides are consulted before every backend and by
 * the interpreter's jal resolution (func_override.h); entry hooks fire in compiled and interpreted bodies alike.
 *
 * THE HOOK ORDER at createSavegameChecksum's save calls (pinned here; docs/GAME.md 9.3-9.5). Entry hooks are built
 * from the plan's plugins only, in plan order (mod_runtime.cpp build_function_entry_hooks), so a feature that is off
 * has no hook there. content_save_remap does both of the content system's rewrites, the pack-screen remap first (the
 * map fields: +04..+1C, worldPoop, +49A..+49D, +4DA..+4E0), then the stand-ins:
 *   - roster on: dw_roster_saves.c's hook calls content_save_remap, then hashes the payload; save_entry stands aside.
 *     The map fields are outside the roster's covered() ranges, so its hash holds whatever touches them after it;
 *   - roster off: save_entry runs content_save_remap.
 * The glade, the factory and the market are map folders (Part 8), their saves this remap's; no package remaps a save
 * of its own any more (dw_newmaps.c is gone).
 * The record (content_save_record, at the MemCardSync after the write) hashes the payload after all of them. */
namespace {
#define CONTENT_SAVE_CHECKSUM 0x80112D34u   /* createSavegameChecksum */
#define CONTENT_LOAD_SAVEGAME 0x80112D84u   /* loadSavegame */
#define CONTENT_MEMCARD_SYNC 0x800EB980u    /* MemCardSync */
#define CONTENT_CARD_ERROR 0x80112594u      /* setMemoryCardReadError */
#define CONTENT_COUNT_REGS 0x8011341Cu      /* countRegisteredDigimon: Versus mode's copied registrations */

void save_entry(struct CPUState* cpu, uint32_t) {
    if (g_active && g_filled && !dw_roster_active()) content_save_remap(cpu->gpr[31]);
}

void load_entry(struct CPUState* cpu, uint32_t) {
    if (g_active && g_filled && !dw_roster_active()) content_load_restore(cpu->gpr[4]);
}

void versus_entry(struct CPUState* cpu, uint32_t) {
    DW_HOOK_COUNT("content.hook.versus");
    if (g_active && g_filled && !dw_roster_active()) content_versus(cpu->gpr[4]);
}

int ov_save_sync(struct CPUState* cpu) {
    const uint32_t ra = cpu->gpr[31];
    if (ra != 0x80111528u && ra != 0x801120E4u) return 0;  /* every other MemCardSync, the menu's polls among them */
    DW_HOOK_COUNT("content.hook.memcardsync");
    if (g_active && g_filled) content_save_record(ra);
    return 0;
}

int ov_load_check(struct CPUState* cpu) {
    const uint32_t ra = cpu->gpr[31];
    if (ra != 0x80110D98u && ra != 0x80110DC8u) return 0;  /* Continue's two compares only */
    DW_HOOK_COUNT("content.hook.loadcheck");
    return g_active && g_filled ? content_load_check(cpu) : 0;
}

int ov_load_error(struct CPUState* cpu) { return g_active && g_filled ? content_load_error(cpu) : 0; }
}  // namespace

/* dw_roster_saves.c's hooks call these with the roster on. */
extern "C" void dw_content_save_remap(uint32_t ra) {
    if (g_active && g_filled) content_save_remap(ra);
}

extern "C" void dw_content_load_restore(uint32_t payload) {
    if (g_active && g_filled) content_load_restore(payload);
}

extern "C" void dw_content_versus(uint32_t buffer) {
    if (g_active && g_filled) content_versus(buffer);
}

int dw_content_ready(void) { return g_active && g_filled; }

/* The chooser's registry candidates for species `current` (Ruling M'): the entries whose evolution.from names it and
 * its own evolution.into, in key order; with `own_first`, its own evolution.into first, in list order and marked own,
 * then the rest in key order. A stock target carries its id (its rows are the arena's); a pack target its entry index,
 * its bound value or -1, and its level, name and requirements from the registry. None without packs. */
int dw_content_evo_edges(int32_t current, DwEvoEdge* out, int cap, int own_first) {
    if (!g_active || !g_filled || g_edges.empty()) return 0;
    try {
        const std::string src = key_of(current);
        const auto it = g_edges.find(src);
        if (it == g_edges.end()) return 0;
        int n = 0;
        std::vector<std::string> own;
        const auto emit = [&](const std::string& key, bool mine) {
            if (n >= cap || std::find(own.begin(), own.end(), key) != own.end()) return;
            if (mine) own.push_back(key);
            DwEvoEdge& e = out[n];
            std::memset(&e, 0, sizeof e);
            e.own = mine;
            const int s = stock_id(key);
            if (s >= 0) {
                e.id = s, e.stock = 1;
                ++n;
                return;
            }
            e.entry = entry_index_of(key);
            if (!e.entry) return;
            const Fields f = fields_of(*g_entries[e.entry - 1]);
            e.id = slot_of(g_slots, e.entry);
            e.level = (uint8_t)level_of(f);
            display_name(f, e.name);
            uint8_t req[28];
            std::memset(req, 0xFF, 26);
            req[26] = req[27] = 0;
            encode_req(f, e.level, req);
            for (int i = 0; i < DW_REQ_COUNT; ++i) e.req[i] = (int16_t)(req[2 * i] | req[2 * i + 1] << 8);
            e.flags = req[26];
            ++n;
        };
        const auto self = g_reg.entries.find(src);
        if (own_first && self != g_reg.entries.end()) {
            const Fields f = fields_of(self->second);
            if (const ContentValue* into = field(f, "evolution.into"))
                for (const auto& t : into->as_array()) emit(t.as_string().str, true);
        }
        for (const std::string& key : it->second) emit(key, false);
        return n;
    } catch (...) {
        return 0;
    }
}

int dw_content_slot_bind_entry(uint32_t entry) { return g_active && g_filled ? content_slot_bind(entry) : -1; }

void dw_content_slot_ref(int32_t value, int delta) {
    if (g_active && g_filled && value >= 0 && value < (int32_t)CONTENT_N_ROWS) content_slot_ref((uint8_t)value, delta);
}

/* The raised set (above): guest memory only, so the hooks' path holds no string, allocation or exception. */
int dw_key_raised(uint32_t i) {
    if (!g_active || !g_filled || !i || i >= RAISED_BITS) return 0;
    return psx_mod_read_byte(RAISED + i / 8) >> (i & 7) & 1;
}

void dw_key_set_raised(uint32_t i, int on) {
    if (!g_active || !g_filled || !i || i >= RAISED_BITS) return;
    const uint8_t b = psx_mod_read_byte(RAISED + i / 8), m = (uint8_t)(1u << (i & 7));
    psx_mod_write_byte(RAISED + i / 8, (uint8_t)(on ? b | m : b & ~m));
}

int dw_content_raised_index(uint32_t s) {
    if (!g_active || !g_filled) return -1;
    if (s >= 63 && s <= 65 && !dw_roster_active()) return (int)(RAISED_STOCK + s - 63);
    if (s < CONTENT_N_STOCK || s >= CONTENT_N_ROWS) return -1;
    /* the slot row's entry index; 0: unbound */
    return (int)psx_mod_read_word(A + CONTENT_OFF_SLOT_TABLE + (s - CONTENT_N_STOCK) * CONTENT_SLOT_ROW);
}

int dw_content_key_raised(const std::string& key) {
    const int s = stock_id(key);
    return s >= 0 ? dw_species_raised((uint32_t)s) : dw_key_raised(entry_index_of(key));
}

/* The disc art by chart species, cached in the folder of memory card 1, beside its content record (content_saves.cpp's
 * record_path): the player's own data folder, so nothing derived from the disc ships or lands in the repo. Built the
 * first time a chart draw needs a disc-art image (dw_chart.cpp), once an activation (the disc does not change under
 * it); the map is fixed from then on. */
const std::map<int, std::vector<uint8_t>>& dw_content_disc_art() {
    std::lock_guard<std::mutex> lock(g_art_mu);
    if (!g_art_built && g_have_stock) {
        g_art_built = true;
        const char* card = nullptr;
        uint8_t magic[2];
        int present = 0, dirty = 0;
        std::string dir, note;
        if (memcard_debug_info(0, &card, magic, &present, &dirty) == 0 && card && *card) {
            const auto u8 = fs::u8path(card).parent_path().u8string();
            dir.assign(u8.begin(), u8.end());
        }
        try {  /* a size from the disc's directory is allocated: no exception leaves a callback */
            g_art = content_disc_art(disc_sector, nullptr, g_stock, dir, &note);
        } catch (const std::exception& ex) {
            g_art.clear();
            note = std::string("none: ") + ex.what();
        } catch (...) {
            g_art.clear();
            note = "none: the art could not be built";
        }
        psx_mod_counter_add(note == "cached" ? "content.chart.disc_art_cached" : "content.chart.disc_art_built", 1);
        plan_log("chart icons from the disc: " + note + " (" + std::to_string(g_art.size()) + " species" +
                 (dir.empty() ? ", no cache folder" : ", cache in " + dir) + ")");
    }
    return g_art;
}
/* The layout's and the mod report's predicate: expected from the disc's files, never built here (Ruling R17), so a
 * session that draws no disc art writes no cache. */
bool dw_content_has_disc_art(int species) { return g_have_stock && content_disc_art_expected(g_stock, species); }
const std::string& dw_content_packs_dir() { return g_packs_dir; }

/* The native chart's side (dw_chart.cpp). The registry is fixed for the session once the arena is filled. */
const ContentRegistry* dw_content_registry() { return g_active && g_filled ? &g_reg : nullptr; }

/* The Evolution Guide's side (dw_evoguide.c): is the Digimon a pack hides from lists (content_chart_hidden) the game's
 * species `species` now? A pack Digimon with no slot yet is DW_EVO_UNBOUND(entry) = -1 - entry as an int32 (the model's
 * target), so any value below -1 names its registry entry. 0 without packs or an arena, and for a species with no key.
 * No exception leaves. */
int dw_content_hidden_species(uint32_t species) {
    if (!g_active || !g_filled) return 0;
    try {
        const int32_t v = (int32_t)species;
        std::string key;
        if (v < -1) {
            const uint32_t entry = (uint32_t)(-1 - v);
            if (entry <= g_entries.size()) key = g_entries[entry - 1]->key;
        } else {
            key = key_of(v);
        }
        return !key.empty() && content_chart_hidden(g_reg, key);
    } catch (...) {
        return 0;
    }
}

int dw_content_key_value(const std::string& key) { return g_active && g_filled ? key_id(key) : -1; }

int dw_content_bind_key(const std::string& key, std::string* why) {
    if (!g_active || !g_filled) return *why = "the content system is not filled", -1;
    return bind_key(key, why);
}

/* The key the game's species v has now ("" for none, or with no filled arena): content_items.cpp's evolve `from`. */
std::string dw_content_key_of(int32_t v) { return g_active && g_filled ? key_of(v) : ""; }

bool dw_content_pack_info(const std::string& key, uint8_t name[21], int* level) {
    const uint32_t e = entry_index_of(key);
    if (!e) return false;
    const Fields f = fields_of(*g_entries[e - 1]);
    std::memset(name, 0, 21);
    ContentError err;
    if (const ContentValue* v = field(f, "name")) content_text_to_game(v->as_string().str.c_str(), name, 20, &err);
    *level = level_of(f);
    return true;
}

/* content_saves.cpp's side: the keys set, a key set by name (false: no such Digimon this session), the clear. */
std::vector<std::string> dw_content_raised_keys() {
    std::vector<std::string> out;
    if (!g_active || !g_filled) return out;
    for (uint32_t i = 1; i < RAISED_BITS; ++i) {
        if (!(i & 7) && !psx_mod_read_byte(RAISED + i / 8)) {
            i += 7;
            continue;
        }
        if (!dw_key_raised(i)) continue;
        if (i >= RAISED_STOCK) {
            const size_t s = 63 + (i - RAISED_STOCK);
            if (s < g_stock.digimon.size()) out.push_back(STOCK_DIGIMON + g_stock.digimon[s]);
            else plan_log("WARNING: stock species " + std::to_string(s) + " is raised, but with no stock catalog from "
                          "the disc it has no name, so this save's record cannot list it");
        } else if (i <= g_entries.size()) {
            out.push_back(g_entries[i - 1]->key);
        }
    }
    return out;
}

bool dw_content_raise_key(const std::string& key) {
    const uint32_t i = raised_index(key);
    if (!i || !g_active || !g_filled) return false;
    dw_key_set_raised(i, 1);
    return true;
}

void dw_content_raised_clear() {
    if (g_active && g_filled) raised_clear(false);
}

PSX_MOD_CONSTRUCTOR(dw_content_register) {
    /* loadMapCollisionData's first four words on the stock disc. */
    static const uint32_t g_map_loaded[] = {0x10000009u, 0x00002821u, 0x80830000u, 0x24820001u};
    psx_mod_register_function_override("dw.content:map_loaded", LOAD_MAP_COLLISION, ov_map_loaded, g_map_loaded, 4, 0);
    /* The first words of createSavegameChecksum, MemCardSync and setMemoryCardReadError on the stock disc. */
    static const uint32_t g_checksum[] = {0x00041100u, 0x00441022u, 0x00021A00u, 0x3C028013u};
    static const uint32_t g_sync[] = {0x3C038015u, 0x24635498u, 0x8C620000u, 0x00000000u};
    static const uint32_t g_card_error[] = {0x24020003u, 0xAF82953Cu, 0xAF849514u};
    psx_mod_register_function_override("dw.content:load_check", CONTENT_SAVE_CHECKSUM, ov_load_check, g_checksum, 4, 0);
    psx_mod_register_function_override("dw.content:save_sync", CONTENT_MEMCARD_SYNC, ov_save_sync, g_sync, 4, 0);
    psx_mod_register_function_override("dw.content:load_error", CONTENT_CARD_ERROR, ov_load_error, g_card_error, 3, 0);
    content_flags_install();  /* getTriggerOffset: pack flags and the scripts' call ids */
    psx_mod_register_function_entry_plugin("dw.content", CONTENT_SAVE_CHECKSUM, save_entry);
    psx_mod_register_function_entry_plugin("dw.content", CONTENT_LOAD_SAVEGAME, load_entry);
    psx_mod_register_function_entry_plugin("dw.content", CONTENT_COUNT_REGS, versus_entry);
    psx_mod_register_activation_plugin("dw.content", content_activate);
    psx_mod_register_function_entry_plugin("dw.content", HEAP_INIT, content_heap_entry);
    psx_mod_register_function_entry_plugin("dw.content", TICK_CONDITIONS, evo_tick);
    psx_mod_register_vblank_plugin("dw.content", content_vblank);
    psx_mod_register_savestate_plugin("dw.content", content_savestate);
    psx_mod_register_command("content", content_command);
}
