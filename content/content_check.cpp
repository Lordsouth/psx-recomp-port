/* content_check: the modders' pack validator (docs/CONTENT.md).
 *   content_check check <packs-dir>      loads the packs as the game does: one line per problem, then one per
 *                                        override conflict; the mod report on stderr. Exit 0 with no problems, else 1
 *                                        --pack <folder> (repeatable): one more pack, a folder beside <packs-dir>
 *   content_check schema <type>          JSON Schema for a content type
 *   content_check new <dir> <pack-id>    a template pack with one complete Digimon and one item
 *   content_check script <folder> [--packs <packs-dir>]
 *                                        <folder>/script.txt compiled as a map script (content_mapscript.h): the
 *                                        bytes as hex, or the error and exit 1. Its flag and variable ids come from
 *                                        the packs' call table (its own pack's, when <folder> is a map folder there),
 *                                        its other uses after them as one more pack's
 *   content_check service-script <owner>  the script dw.content serves for a `service market_evolution` in talk
 *                                        section <owner> (content_services.h), as hex
 *   content_check stock-keys            every stock key: docs/CONTENT.md's appendix
 *   content_check efe-lists             "<move> <types>" per stock move 0x00-0x39 (StockCatalog::efe_types), or "unknown"
 *   content_check convert-dw15 <out-dir> --disc <stock.bin> --dw15 <1.5.bin>
 *                                        the Digimon World 1.5 Digimon as pack dw15 in <out-dir> (dw15_convert.h):
 *                                        "fresh" or "built <n> Digimon", else the error and exit 1
 *   content_check convert-saves <dw15-dir> <cards-dir> --pack <dw15 pack folder> [--disc <bin>]
 *                                        the 1.5 saves in <dw15-dir>/card1.mcd, card2.mcd into <cards-dir>/card1.mcd,
 *                                        card2.mcd and their content records, as the game does at start-up
 *                                        (dw15_saves.h): the report's lines, exit 0 (1 for bad arguments or pack)
 * check and stock-keys take --disc <bin>; default ../disc/ from this executable's folder, else the committed names
 * content_check_test also has: text      stdin UTF-8 to the game's bytes, as hex (content_text.h)
 *                               record <in> <out>  a content record read (content_record.h), then written to <out>
 *                               record-load <path>  the game's read of a record file, its .bak included
 *                               record-save <in> <path>  a record text read, then saved as the game saves it
 *                               record-side <in> <path>  the same, written as the side file beside an unreadable record
 *                               record-add <path> <slot> <checksum> <payload hex>  a save's entry recorded as the game
 *                                 records it (content_record_add, then content_record_save)
 *                               record-find <path> <slot> <checksum> <payload hex>  the game's lookup of a save's
 *                                 entry (content_record_lookup): "record", "backup" or "missing"
 *                               script-unbound <folder> <key>...  `script` with each named key answering
 *                                 MAP_KEY_UNBOUND (its arrival -1), then a "skip <why>" line per statement skipped
 *                               flag-bits <packs-dir>  each pack flag's FLAG_BITS bit: "<pack> <name> <bit>"
 *                               record-flags <packs-dir> <record>  each entry's flags as a load takes them: "slot <n>",
 *                                 then "set <bit>", "dropped <pack> <name>", "unloaded <string>", "kept <pack> <name>",
 *                                 "var <line>"
 *                               chart-layout <packs-dir> [--roster] [--raised <key>,...] [--disc-art <id>,...]
 *                                 [--disc <bin>]  content_chart_layout: "page column row key icon" per box, then
 *                                 the load's and the chart's warnings (--disc-art: the species the disc art
 *                                 predicate answers; without it, a given --disc: content_disc_art_expected)
 *                               tim4 <file>  content_tim4's reading of a TIM: its fields, or "refused"
 *                               icon-file <file>  "head <bytes read>" (content_icon_file_head), then "tim <hex>": the
 *                                 icon content_icon_build makes of it as a File box (the placeholder if refused)
 *                               icon-placeholder <name>  the placeholder chart icon of a name, as TIM hex
 *                               dw15-state <dir>  dw15_pack_state: "fresh", "missing" or "stale: <why>"
 *                               convert-dw15 ... --fail-at-lba <n>  the 1.5 image's sector n reads as failed
 *                               disc-art <cache-dir> [--disc <bin>]  content_disc_art: "built" or "cached" (or
 *                                 why there is none), then "species TIM-hex" per icon; an empty dir: no cache
 * check with a disc also warns of a move list longer than its model has animations for (check_move_slots), and puts
 * each Digimon's chart placement with the mod report (content_chart_lines). check, disc or not, puts each pack item's
 * effects there too, as the game reads them ("effects: <key>: ...", content_item_effects). */
#include "content_chart.h"
#include "content_effects.h"
#include "content_icons.h"
#include "content_mapscript.h"
#include "content_move_lend.h"
#include "content_moves.h"
#include "content_services.h"
#include "content_record.h"
#include "content_registry.h"
#include "content_text.h"
#include "dw15_convert.h"
#include "dw15_saves.h"
#include "psx_sha256_file.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <iostream>
#include <iterator>
#include <set>
#include <vector>
#include <filesystem>
#include <fstream>
#include <string>

#ifdef _WIN32
#include <windows.h>
#endif

namespace fs = std::filesystem;

#define DEFAULT_DISC "disc/Digimon World (USA).bin"

/* docs/CONTENT.md shows these three files exactly as written here for pack id "example"
 * (tools/test_content_check.py checks it). @ID@ is the pack id. */
static const char PACK_TOML[] = R"(# A pack. Put this folder in <game folder>/mods/packs/.
# docs/CONTENT.md explains every field.
format = 1
id = "@ID@"
name = "Example pack"
version = "1.0.0"
author = "Your name"
content_system = "1.0"
load_after = []

# A pack this one needs, with the versions it works with:
# [[depends]]
# id = "other.pack"
# version = ">=1.0.0, <2.0.0"
# optional = false
)";

static const char DIGIMON_TOML[] = R"(# One Digimon. The folder name is its key: @ID@:digimon/example
# docs/CONTENT.md explains every field.
format = 1

name = "Examplemon"
level = "rookie"              # fresh, in_training, rookie, champion, ultimate
type = "vaccine"              # data, vaccine, virus
special = ["fire", "battle"]  # 1 to 3 of: fire, battle, air, earth, ice, mech, filth
radius = 80
height = 250
weight = 20
lifespan = 360                # hours
drop_item = 0                 # a stock item id or an item key
drop_chance = 50              # percent

# Stock move ids or move keys. With the finisher, 16 at most. A move plays the model's animation for its
# slot here, so with a stock model keep that Digimon's order: these are Agumon's.
moves = [2, 0, 4, 5, 3, 43, 41]
finisher = 59

# Each is a file in this folder or a stock asset key.
model = "stock:model/agum"
texture = "stock:texture/agumon"
voice = "stock:voice/agumon"

egg = false
starter = false

[stats]
hp = 800
mp = 600
off = 80
def = 60
speed = 70
brains = 70

[raise]
hunger_hours = [7, 12, 18]
energy_cap = 30
energy_threshold = 15
energy_usage = 5
poop_timer = 24
poop_size = 6
favorite_food = 0             # a stock item id (a pack item cannot be a favourite food)
sleep_cycle = 2               # 0 to 7
favored_region = 1
training_type = 0             # 0 to 4
view_x = 0                    # where the model stands on the status screen
view_y = 100
view_z = -400
item_take_distance = 10

[training_anims]
offense = 46
offense_hit_frame = 10
mp = 46
mp_hit_frame = 10

[evolution]
from = ["stock:digimon/koromon"]
into = ["stock:digimon/greymon"]

[evolution.requirements]      # leave a field out and it is not checked
previous_form = "stock:digimon/koromon"
care_mistakes = 3
care_mistakes_is_max = true
weight = 20
discipline = 50
battles = 0
techs = 10

[gains]
hp = 1000
mp = 1000
off = 100
def = 100
speed = 100
brains = 100

[chart]
icon = "stock:texture/agumon" # a .tim file in this folder, or a stock Digimon's chart icon (stock 1-61)
hidden = false                # true: left off the evolution chart
)";

static const char ITEM_TOML[] = R"(# One item. The folder name is its key: @ID@:item/example
# docs/CONTENT.md explains every field.
format = 1

name = "Example Gem"                          # at most 19 bytes and 96 px in the game's font
description = "An item of the example pack."  # at most 47 bytes and 244 px
price = 100                                   # at a shop; 0 to 999999
merit_price = 0                               # in merit points; 0 to 65535
use = "both"                                  # where it is used: field, battle, both or none
droppable = true                              # false: it cannot be thrown away
sort = "heal"                                 # heal, cure, food, disk, evolution or misc
icon = "icon.tim"                             # a 16 x 16 4-bit TIM with one 16-colour CLUT row

# What using it does, in order: at most 16 effects (docs/CONTENT.md lists every type and field).
[[effect]]
type = "heal"
hp = 500                                      # 0 to 9999
)";

static const char MOVE_TOML[] = R"(# One move. The folder name is its key: @ID@:move/example
# docs/CONTENT.md explains every field.
format = 1

name = "Frost Spit"                   # at most 16 bytes in the game's font
element = "ice"                       # fire, battle, air, earth, ice, mech, filth
animation = "stock:move/spit_fire"    # the stock move whose animation a stock-model Digimon plays for it
effect = "stock:move/winter_blast"    # the effect it plays: any stock move's, or a .efe file here; omitted: the animation's
learn = [0, 0, 0]                     # battle learning chances, 0 to 100 each; 0: not learnable in battle
# learners = ["stock:digimon/agumon"] # narrows who can learn it; omitted: everyone the rule allows

[numbers]
distance = 360000                     # the squared reach
power = 140                           # 0 to 9999
mp = 20                               # the MP cost / 3
iframes = 1
range = 3                             # 1 to 3
status = 3
accuracy = 90
status_chance = 20
flags = 2
)";

static bool write_template(const fs::path& path, const char* text, const std::string& id) {
    std::string s = text;
    for (size_t at; (at = s.find("@ID@")) != std::string::npos;) s.replace(at, 4, id);
    std::ofstream out(path, std::ios::binary);
    out << s;
    return (bool)out;
}

static int usage() {
    std::fprintf(stderr,
                 "usage: content_check check <packs-dir> [--pack <pack-folder>]... [--disc <image.bin>]\n"
                 "       content_check schema <type>\n"
                 "       content_check new <dir> <pack-id>\n"
                 "       content_check stock-keys [--disc <image.bin>]\n"
                 "       content_check convert-dw15 <out-dir> --disc <stock.bin> --dw15 <1.5.bin>\n"
                 "       content_check convert-saves <dw15-dir> <cards-dir> --pack <dw15 pack> [--disc <image.bin>]\n"
                 "--disc: your Digimon World (USA) disc image. Default: " DEFAULT_DISC " beside the folder holding\n"
                 "content_check, when it exists; else the committed USA name list.\n");
    return 2;
}

/* <the folder holding this executable>/../disc/Digimon World (USA).bin: build-debug/ in the repo. */
static fs::path default_disc(const char* argv0) {
    std::error_code ec;
#ifdef _WIN32
    wchar_t self[32768];
    const DWORD n = GetModuleFileNameW(nullptr, self, 32768);
    const fs::path exe = n && n < 32768 ? fs::path(std::wstring(self, n)) : fs::path(argv0);
#else
    fs::path exe = fs::read_symlink("/proc/self/exe", ec);
    if (ec) exe = argv0;
#endif
    return fs::absolute(exe, ec).parent_path().parent_path() / fs::u8path(DEFAULT_DISC);
}

/* The stock catalog: from --disc, else the default disc when it exists, else the committed name list (*source says
 * which). False only for a disc that cannot be read (message printed). */
static bool stock_catalog(const char* disc, const char* argv0, StockCatalog* out, std::string* source,
                          std::string* bin = nullptr) {
    std::error_code ec;
    const fs::path path = disc ? fs::u8path(disc) : default_disc(argv0);
    if (!disc && !fs::exists(path, ec)) {
        content_stock_committed(out);
        *source = "the committed USA name list (no disc)";
        return true;
    }
    const auto u8 = path.u8string();
    std::string error;
    if (bin) *bin = std::string(u8.begin(), u8.end());
    if (content_stock_from_disc(std::string(u8.begin(), u8.end()).c_str(), out, &error) == 0) return true;
    std::fprintf(stderr, "content_check: %s\n", error.c_str());
    return false;
}

/* With a disc: each Digimon whose merged move list (moves, then the finisher) is longer than its model has animations
 * for (content_mmd_move_slots), as the game drops those moves when it writes the row (docs/CONTENT.md, "Moves and a
 * borrowed model"; dw_content.cpp plan_entry), and each pack move among them, which then has no slot of its own.
 * Returns the entries of its `moves` each such Digimon keeps, for the learner rule's first clause. */
static std::map<std::string, int> check_move_slots(const std::string& bin, const StockCatalog& st,
                                                   const ContentRegistry& reg) {
    std::map<std::string, int> keep;
    if (bin.empty() || st.model_extents.size() != st.models.size()) return keep;
    for (const auto& [key, e] : reg.entries) {
        if (std::string(e.type->type) != "digimon") continue;
        const ContentFields f = content_fields(e);
        const ContentValue* moves = content_field(f, "moves");
        const ContentValue* finisher = content_field(f, "finisher");
        const ContentValue* model = content_field(f, "model");
        int id = -1;
        if (e.pack == "stock") {
            const std::string name = key.substr(key.find('/') + 1);
            for (size_t i = 0; i < st.digimon.size(); ++i)
                if (st.digimon[i] == name) id = (int)i;
            if (id < 0 || (size_t)id >= st.digimon_moves.size() || (!moves && !finisher)) continue;
        }
        size_t n = moves ? moves->as_array().size() : 0;
        bool fin = finisher != nullptr;
        if (id >= 0) {  /* a stock Digimon: its own list with the overridden parts replaced */
            const auto& b = st.digimon_moves[id];
            size_t own = 0;
            while (own < 16 && b[own] != 0xFF) ++own;
            const bool own_fin = own && b[own - 1] >= 0x3A && b[own - 1] <= 0x70;
            if (!moves) n = own - own_fin;
            fin = fin || own_fin;
        }
        std::vector<uint8_t> bytes;
        const std::string sm = "stock:model/";
        /* A stock Digimon keeps its own model, whatever an override names. */
        const std::string m = id < 0 && model && model->is_string() ? model->as_string().str : "";
        int mi = -1;
        if (!m.compare(0, sm.size(), sm)) {
            for (size_t i = 0; i < st.models.size(); ++i)
                if (st.models[i] == m.substr(sm.size())) mi = (int)i;
        } else if (!m.empty()) {
            std::ifstream in(fs::u8path(content_asset_folder(reg, e, "model")) / fs::u8path(m), std::ios::binary);
            bytes.assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
        } else if (id >= 0 && (size_t)id < st.digimon_model.size()) {
            mi = st.digimon_model[id];
        }
        if (mi >= 0) content_disc_read(bin.c_str(), st.model_extents[mi].first, st.model_extents[mi].second, &bytes);
        const int slots = content_mmd_move_slots(bytes.data(), bytes.size());
        if (slots < 0 && n + fin)  /* the game writes the moves as listed, and says so (dw_content.cpp fill_slot) */
            std::printf("warning: %s: moves: the move count of its model cannot be read; no moves are dropped\n",
                        key.c_str());
        if (slots < 0 || n + fin <= (size_t)slots) continue;
        const int kept = std::max(0, slots - (int)fin);
        keep[key] = kept;
        std::string pack_moves;  /* the pack moves past the kept slots, by key */
        for (size_t i = kept; moves && i < moves->as_array().size(); ++i) {
            const ContentValue& m = moves->as_array()[i];
            if (m.is_string() && m.as_string().str.compare(0, 6, "stock:"))
                pack_moves += (pack_moves.empty() ? "" : ", ") + m.as_string().str;
        }
        std::printf("warning: %s: moves: its model has animations for %d moves, but it lists %zu%s; the game drops the "
                    "moves past %d%s%s\n", key.c_str(), slots, n, fin ? " and the finisher" : "", kept,
                    fin && slots ? " and keeps the finisher last" : "",
                    pack_moves.empty() ? "" : ("; dropped pack moves (no slot of their own): " +
                                               pack_moves).c_str());
    }
    return keep;
}

static void key_table(const char* type, const std::vector<std::string>& names) {
    std::printf("| Id | Key |\n|---|---|\n");
    for (size_t i = 0; i < names.size(); ++i) std::printf("| %d | `stock:%s/%s` |\n", (int)i, type, names[i].c_str());
}

/* docs/CONTENT.md's appendix, word for word (tools/test_content_check.py checks it). */
static int stock_keys(const char* disc, const char* argv0) {
    StockCatalog st;
    std::string source;
    if (!stock_catalog(disc, argv0, &st, &source)) return 2;
    if (!source.empty()) std::fprintf(stderr, "content_check: using %s\n", source.c_str());
    std::printf("Generated by `content_check stock-keys` from the USA disc's names (`tools/gen_stock_keys.py` keeps a\n"
                "copy in `content/content_stock_names.inc`). Every Digimon key name also names its texture and voice:\n"
                "`stock:texture/<name>` is its row of ALLTIM, as `loadDigimonTexture` reads it, and `stock:voice/<name>`\n"
                "the voice the game gives it.\n"
                "\n### Digimon\n\n");
    key_table("digimon", st.digimon);
    std::printf("\n### Moves\n\n");
    key_table("move", st.moves);
    std::printf("\n### Items\n\n");
    key_table("item", st.items);
    std::printf("\n### Shops\n\n| Key |\n|---|\n");
    for (const std::string& n : st.shops) std::printf("| `stock:shop/%s` |\n", n.c_str());
    std::printf("\n### Models\n\n");
    for (size_t i = 0; i < st.models.size(); ++i)
        std::printf("`stock:model/%s`%s", st.models[i].c_str(),
                    i + 1 == st.models.size() ? "\n" : i % 6 == 5 ? ",\n" : ", ");
    std::printf("\n### Maps\n\n"
                "A screen is a row of the game's map table; its key is the file's name as on the disc. A file several rows\n"
                "use is keyed once per row (`<FILE>.<row>`) and its bare name is no key.\n\n"
                "| Row | Key |\n|---|---|\n");
    for (const std::string& n : st.maps) std::printf("| %d | `stock:map/%s` |\n", st.map_rows.at(n), n.c_str());
    return 0;
}

/* The disc art of a .bin image (content_disc_art, cache_dir "" for none). */
static std::map<int, std::vector<uint8_t>> disc_art_of(const std::string& bin, const StockCatalog& st,
                                                       const std::string& cache_dir, std::string* note) {
    std::ifstream f(fs::u8path(bin), std::ios::binary);
    const auto sector = [](void* ctx, uint32_t lba, char* buf) {
        auto& in = *static_cast<std::ifstream*>(ctx);
        in.seekg((std::streamoff)lba * 2352 + 24);
        return (bool)in.read(buf, 2048);
    };
    return content_disc_art(sector, &f, st, cache_dir, note);
}

static std::string hex_of(const std::vector<uint8_t>& b) {
    std::string out;
    char h[3];
    for (uint8_t c : b) std::snprintf(h, sizeof h, "%02x", c), out += h;
    return out;
}

/* "a,b,c" split at commas. */
static std::vector<std::string> list_arg(const std::string& s) {
    std::vector<std::string> out;
    for (size_t at = 0; at <= s.size();) {
        const size_t comma = std::min(s.find(',', at), s.size());
        if (comma > at) out.push_back(s.substr(at, comma - at));
        at = comma + 1;
    }
    return out;
}

/* content_check convert-dw15 <out-dir> --disc <stock.bin> --dw15 <1.5.bin> [--fail-at-lba <n>, test build only]:
 * both images hashed and converted; dw15_convert refuses an image whose hash is not the one it reads, and the
 * message is prefixed with that image's path. */
static int convert_dw15(int argc, char** argv) {
    const char* paths[2] = {nullptr, nullptr};  /* stock, 1.5 */
    long long fail_at = -1;
    if (argc % 2 == 0) return usage();
    for (int i = 3; i + 1 < argc; i += 2) {
        const std::string a = argv[i];
        if (a == "--disc") paths[0] = argv[i + 1];
        else if (a == "--dw15") paths[1] = argv[i + 1];
#ifdef CONTENT_TEST_TYPES
        else if (a == "--fail-at-lba") fail_at = std::atoll(argv[i + 1]);
#endif
        else return usage();
    }
    if (!paths[0] || !paths[1]) return usage();
    static const char* const WANT[2] = {DW15_SOURCE_SHA256, DW15_TARGET_SHA256};
    std::string have[2];
    for (int k = 0; k < 2; ++k) {
        uint8_t h[32];
        if (psx_sha256_file(fs::u8path(paths[k]), h) != PsxFileHashResult::Ok)
            return std::fprintf(stderr, "content_check: cannot read %s\n", paths[k]), 1;
        have[k] = hex_of(std::vector<uint8_t>(h, h + 32));
    }
    std::ifstream files[2] = {std::ifstream(fs::u8path(paths[0]), std::ios::binary),
                              std::ifstream(fs::u8path(paths[1]), std::ios::binary)};
    const auto reader = [&files](int k, long long fail) {
        return [&files, k, fail](uint32_t lba, uint8_t* raw) {
            if ((long long)lba == fail) return false;
            files[k].clear();
            files[k].seekg((std::streamoff)lba * 2352);
            return files[k].read((char*)raw, 2352).gcount() == 2352;
        };
    };
    const fs::path out = fs::u8path(argv[2]);
    const bool fresh = dw15_pack_state(out) == "fresh";
    std::string error;
    if (!dw15_convert({reader(0, -1), reader(1, fail_at), have[0], have[1]}, out, &error)) {
        std::string where;
        for (int k = 0; k < 2; ++k)
            if (have[k] != WANT[k]) where += std::string(paths[k]) + ": ";
        return std::fprintf(stderr, "content_check: %s%s\n", where.c_str(), error.c_str()), 1;
    }
    if (fresh) return std::printf("fresh\n"), 0;
    std::error_code ec;
    int n = 0;
    for (auto it = fs::directory_iterator(out / "digimon", ec); !ec && it != fs::directory_iterator(); it.increment(ec))
        n += it->is_directory(ec);
    return std::printf("built %d Digimon\n", n), 0;
}

/* content_check convert-saves <dw15-dir> <cards-dir> --pack <dw15 pack folder> [--disc <bin>]: dw15_saves_run over
 * files, a missing stock card starting blank; the Gems handed back when the pack folder holds items/glimpup_gem. */
static int convert_saves(int argc, char** argv) {
    const char *pack = nullptr, *disc = nullptr;
    for (int i = 4; i + 1 < argc; i += 2) {
        const std::string a = argv[i];
        if (a == "--pack") pack = argv[i + 1];
        else if (a == "--disc") disc = argv[i + 1];
        else return usage();
    }
    if (argc < 6 || argc % 2 || !pack) return usage();
    const auto read = [](const fs::path& p, std::string* out) {
        std::ifstream in(p, std::ios::binary);
        out->assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
        return in.good() || in.eof();
    };
    std::string ids_text, pack_text, err;
    Dw15Ids ids;
    ContentValue root;
    if (!read(fs::u8path(pack) / "ids.toml", &ids_text) || !dw15_ids_parse(ids_text, &ids, &err) ||
        !read(fs::u8path(pack) / "pack.toml", &pack_text) ||
        !content_parse_toml(pack_text, &root, &err, CONTENT_TOML_MAX_BYTES, CONTENT_TOML_FILE_ITEMS))
        return std::fprintf(stderr, "content_check: the pack %s: %s\n", pack, err.empty() ? "no ids.toml" : err.c_str()), 1;
    std::string version, source;
    try {
        version = toml::find<std::string>(root, "id") + " " + toml::find<std::string>(root, "version");
    } catch (const std::exception& ex) {
        return std::fprintf(stderr, "content_check: the pack %s: %s\n", pack, ex.what()), 1;
    }
    StockCatalog st;
    if (!stock_catalog(disc, argv[0], &st, &source)) return 2;
    Dw15Target t[2];
    for (int n = 0; n < 2; ++n) {
        const fs::path card = fs::u8path(argv[3]) / ("card" + std::to_string(n + 1) + ".mcd");
        t[n].card_path = card.u8string();
        t[n].dw15_path = (fs::u8path(argv[2]) / ("card" + std::to_string(n + 1) + ".mcd")).u8string();
        t[n].record_path = (fs::u8path(argv[3]) / ("card" + std::to_string(n + 1) + ".content.toml")).u8string();
        t[n].read = [card, read](std::vector<uint8_t>* out, std::string* why) {
            std::error_code ec;
            if (!fs::exists(card, ec)) return *out = dw15_blank_card(), true;
            std::string b;
            if (!read(card, &b)) return *why = "unreadable", false;
            return out->assign(b.begin(), b.end()), true;
        };
        t[n].write = [card](const std::vector<uint8_t>& b, std::string* why) {
            return content_file_replace(card.u8string(), std::string(b.begin(), b.end()), why);
        };
    }
    std::error_code ec;
    const bool gem = fs::exists(fs::u8path(pack) / "items" / "glimpup_gem" / "item.toml", ec);  /* the session's Gem */
    const std::vector<std::string> lines = dw15_saves_run(argv[2], t, ids, st.digimon_moves, version, gem);
    for (const std::string& l : lines) std::printf("%s\n", l.c_str());
    const char* toast = dw15_start_toast(lines);
    std::printf("toast: %s\n", toast ? toast : "none");
    return 0;
}

int main(int argc, char** argv) {
    if (argc >= 3 && std::string(argv[1]) == "convert-dw15") return convert_dw15(argc, argv);
    if (argc >= 3 && std::string(argv[1]) == "convert-saves") return convert_saves(argc, argv);
#ifdef CONTENT_TEST_TYPES
    /* efe-types <file>: content_efe_types of the file's bytes, space-separated. efe-bounds: content_stock_effect_lists
     * over a catalog {move 0: 3 5, move 1: 7} and an empty one, as 0/1 (stock.h's bounds). */
    if (argc == 3 && std::string(argv[1]) == "efe-types") {
        std::ifstream in(fs::u8path(argv[2]), std::ios::binary);
        const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        std::string line;
        for (int16_t t : content_efe_types(b.data(), b.size())) line += (line.empty() ? "" : " ") + std::to_string(t);
        return std::printf("%s\n", line.c_str()), 0;
    }
    if (argc == 2 && std::string(argv[1]) == "efe-bounds") {
        StockCatalog st, none;
        st.efe_types = {{3, 5}, {7}};
        const std::pair<int, int16_t> q[] = {{0, 3}, {0, 4}, {1, 7}, {-1, 3}, {2, 7}, {0x3A, 3}, {1000, 3}};
        std::string line;
        for (const auto& [m, t] : q) line += std::string(line.empty() ? "" : " ") + (content_stock_effect_lists(st, m, t) ? "1" : "0");
        return std::printf("%s %d\n", line.c_str(), content_stock_effect_lists(none, 0, 3) ? 1 : 0), 0;
    }
    if (argc == 4 && std::string(argv[1]) == "move-pick") {  /* <hex ids,... or -> <n>: the count, then the ids */
        bool eq[0x3A] = {};
        for (const char* p = argv[2]; *p && *p != '-';) {
            char* end;
            const long m = std::strtol(p, &end, 16);
            if (end == p) break;
            if (m >= 0 && m < 0x3A) eq[m] = true;
            p = *end == ',' ? end + 1 : end;
        }
        uint8_t out[16];
        const int got = content_move_pick(eq, std::atoi(argv[3]), out);
        std::string line = std::to_string(got);
        char h[8];
        for (int i = 0; i < got; ++i) std::snprintf(h, sizeof h, " %x", out[i]), line += h;
        return std::printf("%s\n", line.c_str()), 0;
    }
    if (argc >= 3 && std::string(argv[1]) == "chart-layout") {
        ChartInputs in{false, nullptr, nullptr};
        std::set<std::string> raised;
        std::set<int> art;
        bool art_given = false;
        const char* disc = nullptr;
        for (int i = 3; i < argc; ++i) {
            const std::string a = argv[i];
            if (a == "--roster") in.roster_on = true;
            else if (a == "--raised" && i + 1 < argc)
                for (const std::string& k : list_arg(argv[++i])) raised.insert(k);
            else if (a == "--disc-art" && i + 1 < argc) {
                art_given = true;
                for (const std::string& n : list_arg(argv[++i])) art.insert(std::atoi(n.c_str()));
            }
            else if (a == "--disc" && i + 1 < argc) disc = argv[++i];
            else return usage();
        }
        in.raised = [&](const std::string& k) { return raised.count(k) > 0; };
        StockCatalog stock;
        std::string source;
        if (!stock_catalog(disc, argv[0], &stock, &source)) return 2;
        in.disc_art = [&](int species) {
            return art_given ? art.count(species) > 0 : disc && content_disc_art_expected(stock, species);
        };
        ContentRegistry reg;
        ContentReport report;
        content_load(argv[2], &stock, &reg, &report);
        for (const ContentProblem& p : report.problems) std::fprintf(stderr, "%s\n", content_problem_text(p).c_str());
        const std::vector<ChartBox> boxes = content_chart_layout(reg, in);
        if (boxes.empty()) return std::fprintf(stderr, "the chart is placed only with a disc\n"), 1;
        static const char* const ICON[] = {"stock", "file", "disc_art", "placeholder"};
        for (const ChartBox& b : boxes)
            std::printf("%d %d %d %s %s\n", b.page, b.column, b.row, b.key.c_str(), ICON[(int)b.icon]);
        for (const ContentProblem& p : report.warnings) std::printf("warning: %s\n", content_problem_text(p).c_str());
        for (const std::string& l : content_chart_lines(reg, in))
            if (!l.compare(0, 9, "warning: ")) std::printf("%s\n", l.c_str());
        return report.problems.empty() ? 0 : 1;
    }
    if (argc == 3 && std::string(argv[1]) == "tim4") {  /* content_tim4 over a file: its fields, or "refused" */
        std::ifstream in(fs::u8path(argv[2]), std::ios::binary);
        const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        ContentTim t;
        if (!content_tim4(b, &t)) return std::printf("refused\n"), 1;
        return std::printf("clut %u %u %u image %u width %u height %u\n", t.clut_x, t.clut_y, t.clut_rows, t.image,
                           t.width, t.height), 0;
    }
    if (argc == 3 && std::string(argv[1]) == "icon-file") {  /* a File box's icon: the head read, then the TIM built */
        const fs::path file = fs::u8path(argv[2]);
        const auto dir = file.parent_path().u8string(), name = file.filename().u8string();
        ContentRegistry reg;
        std::vector<uint8_t> tim;
        content_icon_build({"p:digimon/x", 0, 0, 0, 1, ChartIcon::File, std::string(name.begin(), name.end())},
                           {&reg, std::string(dir.begin(), dir.end()), nullptr}, &tim);
        return std::printf("head %zu\ntim %s\n", content_icon_file_head(file).size(), hex_of(tim).c_str()), 0;
    }
    if (argc == 3 && std::string(argv[1]) == "icon-placeholder")
        return std::printf("%s\n", hex_of(content_icon_placeholder(argv[2])).c_str()), 0;
    if ((argc == 3 || argc == 5) && std::string(argv[1]) == "disc-art") {
        const char* disc = argc == 5 && std::string(argv[3]) == "--disc" ? argv[4] : nullptr;
        if (argc == 5 && !disc) return usage();
        StockCatalog stock;
        std::string source, bin, note;
        if (!stock_catalog(disc, argv[0], &stock, &source, &bin) || bin.empty())
            return std::fprintf(stderr, "disc-art needs the disc image\n"), 2;
        const std::map<int, std::vector<uint8_t>> art = disc_art_of(bin, stock, argv[2], &note);
        std::printf("%s\n", note.c_str());
        for (const auto& [species, tim] : art) std::printf("%d %s\n", species, hex_of(tim).c_str());
        return art.empty() ? 1 : 0;
    }
    if (argc == 3 && std::string(argv[1]) == "dw15-state")
        return std::printf("%s\n", dw15_pack_state(fs::u8path(argv[2])).c_str()), 0;
    if (argc == 2 && std::string(argv[1]) == "text") {
        const std::string in((std::istreambuf_iterator<char>(std::cin)), std::istreambuf_iterator<char>());
        std::vector<uint8_t> out(in.size() * 2 + 1);
        ContentError err;
        const int n = content_text_to_game(in.c_str(), out.data(), out.size(), &err);
        if (n < 0) return std::printf("%s\n", err.message.c_str()), 1;
        for (int i = 0; i < n; ++i) std::printf(i ? " %02x" : "%02x", out[i]);
        return std::printf("\n"), 0;
    }
    if (argc == 4 && std::string(argv[1]) == "record") {  /* a content record read, then written to argv[3] */
        std::ifstream in(fs::u8path(argv[2]), std::ios::binary);
        const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        std::vector<RecordEntry> entries;
        std::string err;
        if (!content_record_parse(text, &entries, &err)) return std::printf("unreadable: %s\n", err.c_str()), 1;
        std::ofstream(fs::u8path(argv[3]), std::ios::binary) << content_record_text(entries);
        return std::printf("entries %zu\n", entries.size()), 0;
    }
    if (argc == 3 && std::string(argv[1]) == "record-load") {  /* the game's read of a record file, backup and all */
        std::vector<RecordEntry> entries;
        std::string err, note;
        if (!content_record_load(argv[2], &entries, &err, &note)) return std::printf("unreadable: %s\n", err.c_str()), 1;
        if (!note.empty()) std::printf("note: %s\n", note.c_str());
        return std::printf("entries %zu\n", entries.size()), 0;
    }
    if (argc == 4 && std::string(argv[1]) == "record-save") {  /* a record text read, then saved to argv[3] */
        std::ifstream in(fs::u8path(argv[2]), std::ios::binary);
        const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        std::vector<RecordEntry> entries;
        std::string err;
        if (!content_record_parse(text, &entries, &err)) return std::printf("unreadable: %s\n", err.c_str()), 1;
        if (!content_record_save(argv[3], entries, &err)) return std::printf("not saved: %s\n", err.c_str()), 1;
        return std::printf("saved %zu\n", entries.size()), 0;
    }
    if (argc == 4 && std::string(argv[1]) == "record-side") {  /* a record text read, then written as a side file */
        std::ifstream in(fs::u8path(argv[2]), std::ios::binary);
        const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        std::vector<RecordEntry> entries;
        std::string err;
        if (!content_record_parse(text, &entries, &err)) return std::printf("unreadable: %s\n", err.c_str()), 1;
        if (!content_record_save_new(argv[3], entries, &err)) return std::printf("not saved: %s\n", err.c_str()), 1;
        return std::printf("saved %zu\n", entries.size()), 0;
    }
    /* record-find ... --other-card: the record read only, as the game reads another card's (content_record_read_only) */
    const bool other_card = argc == 7 && std::string(argv[1]) == "record-find" && std::string(argv[6]) == "--other-card";
    if (other_card) --argc;
    if (argc == 6 && (std::string(argv[1]) == "record-add" || std::string(argv[1]) == "record-find")) {
        RecordEntry e;
        e.slot = std::atoi(argv[3]);
        e.checksum = (uint32_t)std::strtoul(argv[4], nullptr, 10);
        e.payload = (uint32_t)std::strtoul(argv[5], nullptr, 16);
        std::vector<RecordEntry> entries;
        std::string err, note, unread;
        if (other_card) entries = content_record_read_only(argv[2], &unread);
        else if (!content_record_load(argv[2], &entries, &err, &note))
            return std::printf("unreadable: %s\n", err.c_str()), 1;
        if (std::string(argv[1]) == "record-find") {
            RecordEntry got;
            bool bak = false;
            const bool found = content_record_lookup(argv[2], entries, e.slot, e.checksum, e.payload, &got, &bak, &err);
            std::printf("%s\n", !found ? "missing" : bak ? "backup" : "record");
            if (!found) std::printf("warning: %s\n", content_record_missing(argv[2], unread, err).c_str());
            return 0;
        }
        e.packs = {"dw.test 1.0.0"};
        e.partner.key = "dw.test:digimon/tester";
        e.partner.stand_in = 3;
        const std::vector<RecordEntry> read = entries;  /* as content_save_record passes what it read */
        entries = content_record_add(entries, e);
        if (!content_record_save(argv[2], entries, &err, &read)) return std::printf("not saved: %s\n", err.c_str()), 1;
        return std::printf("saved %zu\n", entries.size()), 0;
    }
#endif
    /* --pack <folder> (repeatable) after check: one more pack folder beside <packs-dir> (content_load) */
    std::vector<std::string> extra_packs;
    if (argc > 1 && std::string(argv[1]) == "check") {
        int n = 0;
        for (int i = 0; i < argc; ++i) {
            if (i >= 3 && std::string(argv[i]) == "--pack" && i + 1 < argc) extra_packs.push_back(argv[++i]);
            else argv[n++] = argv[i];
        }
        argc = n;
    }
    /* --disc <bin> may follow check and stock-keys */
    const char* disc = nullptr;
    if (argc >= 4 && std::string(argv[argc - 2]) == "--disc") {
        disc = argv[argc - 1];
        argc -= 2;
    }
#ifdef CONTENT_TEST_TYPES
    /* script-unbound <folder> [--packs <dir>] <key>...: `script` with each named key answering MAP_KEY_UNBOUND, as the
     * game's resolver does for a known key with no value now; the statements compiled to nothing follow as "skip <why>"
     * lines. A `<name>=<script id>` argument is a [[character]] standing, a bare `<name>` one not standing
     * (MAP_KEY_UNBOUND). With --packs, the folder's map entry there gives its spawns and its pack's call table, and a
     * `set:<flag>` argument is that pack flag set now. */
    if (argc >= 4 && std::string(argv[1]) == "script-unbound") {
        StockCatalog stock;
        std::string source;
        if (!stock_catalog(disc, argv[0], &stock, &source)) return 2;
        std::ifstream in(fs::u8path(argv[2]) / "script.txt", std::ios::binary);
        if (!in) return std::printf("script.txt: cannot be read\n"), 1;
        const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        std::vector<std::string> unbound(argv + 3, argv + argc);
        ContentRegistry reg;
        const ContentEntry* own = nullptr;
        int pack = 0;
        if (const auto at = std::find(unbound.begin(), unbound.end(), "--packs"); at != unbound.end() && at + 1 != unbound.end()) {
            ContentReport report;
            const auto dir = fs::u8path(at[1]).u8string();
            content_load(std::string(dir.begin(), dir.end()).c_str(), &stock, &reg, &report, {});
            unbound.erase(at, at + 2);
            std::error_code ec;
            for (const auto& [key, e] : reg.entries)
                if (std::string(e.type->type) == "map" &&
                    fs::equivalent(fs::u8path(content_map_files(e).script_path), fs::u8path(argv[2]) / "script.txt", ec)) {
                    own = &e;
                    for (size_t i = 0; i < reg.packs.size(); ++i)
                        if (reg.packs[i].id == e.pack) pack = (int)i + 1;
                }
        }
        const MapKeyResolver offline = content_mapscript_offline(&stock);
        MapKeyResolver keys = offline;
        keys.call = [&](const CallUse& u) { return content_call_find(reg.calls, pack, u); };
        keys.flag_set = [&](const std::string& n) { return std::count(unbound.begin(), unbound.end(), "set:" + n) > 0; };
        const auto is = [&](const std::string& k) { return std::count(unbound.begin(), unbound.end(), k) > 0; };
        keys.item = [&](const std::string& k) { return is(k) ? MAP_KEY_UNBOUND : offline.item(k); };
        keys.map_row = [&](const std::string& k) { return is(k) ? MAP_KEY_UNBOUND : offline.map_row(k); };
        keys.arrival = [&](const std::string& k, const std::string& n) { return is(k) ? -1 : offline.arrival(k, n); };
        keys.item_name = [&](int v) { return v < 0 ? std::string("_") : offline.item_name(v); };  /* no glyph: refused */
        keys.character = [&](const std::string& n) {
            for (const std::string& a : unbound)
                if (a == n && a.find(':') == std::string::npos) return MAP_KEY_UNBOUND;
                else if (!a.compare(0, n.size() + 1, n + "=")) return std::atoi(a.c_str() + n.size() + 1);
            return -1;
        };
        const std::vector<MapChest> chests = own ? content_map_chests(*own) : std::vector<MapChest>{};
        const std::vector<MapPickup> pickups = own ? content_map_pickups(*own) : std::vector<MapPickup>{};
        const std::vector<MapShop> shops = own ? content_map_shops(*own) : std::vector<MapShop>{};
        MapScriptOut out;
        std::string err;
        if (!content_mapscript_compile(text, "script.txt", keys, &out, &err, MapSpawns{&chests, &pickups, &shops}))
            return std::printf("%s\n", err.c_str()), 1;
        for (size_t i = 0; i < out.bytes.size(); ++i) std::printf(i ? " %02x" : "%02x", out.bytes[i]);
        std::printf("\n");
        for (const std::string& k : out.map_keys) std::printf("warp %s\n", k.c_str());
        for (const std::string& s : out.skipped) std::printf("skip %s\n", s.c_str());
        return 0;
    }
    /* map-moves <packs-dir> <key>: each stock-species [[character]] with `moves`, its record as the serve writes it
     * (content_character_moves over the disc's row): "record <n> " and the 16 bytes at +0x2C, moves[4] then movesPrio[4]
     * as i16 */
    if (argc == 4 && std::string(argv[1]) == "map-moves") {
        StockCatalog stock;
        std::string source;
        if (!stock_catalog(disc, argv[0], &stock, &source)) return 2;
        ContentRegistry reg;
        ContentReport report;
        const auto dir = fs::u8path(argv[2]).u8string();
        content_load(std::string(dir.begin(), dir.end()).c_str(), &stock, &reg, &report, {});
        const ContentEntry* e = content_find(&reg, argv[3]);
        if (!e || std::string(e->type->type) != "map") return std::printf("%s: not a loaded map\n", argv[3]), 1;
        std::ifstream in(fs::u8path(content_map_files(*e).map_path), std::ios::binary);
        const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        MapShape shape;
        content_map_shape(b.data(), b.size(), &shape);
        for (const MapCharacter& c : content_map_characters(*e)) {
            if (c.digimon.compare(0, 14, "stock:digimon/")) continue;
            const auto it = std::find(stock.digimon.begin(), stock.digimon.end(), c.digimon.substr(14));
            const size_t id = (size_t)(it - stock.digimon.begin());
            if (id >= stock.digimon_moves.size()) continue;
            const uint32_t at = shape.record_at[(size_t)c.record];
            int16_t built[4], out[8];
            for (uint32_t j = 0; j < 4; ++j) built[j] = (int16_t)(b[at + 0x34 + 2 * j] | b[at + 0x35 + 2 * j] << 8);
            if (!content_character_moves(c, stock, stock.digimon_moves[id].data(), built, out)) continue;
            std::vector<uint8_t> bytes;
            for (int16_t v : out) bytes.push_back((uint8_t)v), bytes.push_back((uint8_t)((uint16_t)v >> 8));
            std::printf("record %d %s\n", c.record, hex_of(bytes).c_str());
        }
        return 0;
    }
    /* flag-bits <packs-dir>: each pack flag's FLAG_BITS bit from the registry's call table, "<pack> <name> <bit>" */
    if (argc == 3 && std::string(argv[1]) == "flag-bits") {
        StockCatalog stock;
        std::string source;
        if (!stock_catalog(disc, argv[0], &stock, &source)) return 2;
        ContentRegistry reg;
        ContentReport report;
        const auto dir = fs::u8path(argv[2]).u8string();
        content_load(std::string(dir.begin(), dir.end()).c_str(), &stock, &reg, &report, {});
        for (const CallEntry& c : reg.calls)
            if (c.kind == CallKind::Flag) std::printf("%s %s %d\n", reg.packs[(size_t)c.pack - 1].id.c_str(), c.var.c_str(), c.bit);
        return 0;
    }
    /* record-flags <packs-dir> <record>: each entry's flags as a load takes them (content_record_flags): "slot <n>",
     * then "set <bit>", "dropped <pack> <name>", "unloaded <string>", "kept <pack> <name>" and "var <line>" lines */
    if (argc == 4 && std::string(argv[1]) == "record-flags") {
        StockCatalog stock;
        std::string source, err;
        if (!stock_catalog(disc, argv[0], &stock, &source)) return 2;
        ContentRegistry reg;
        ContentReport report;
        const auto dir = fs::u8path(argv[2]).u8string();
        content_load(std::string(dir.begin(), dir.end()).c_str(), &stock, &reg, &report, {});
        std::ifstream in(fs::u8path(argv[3]), std::ios::binary);
        const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        std::vector<RecordEntry> entries;
        if (!content_record_parse(text, &entries, &err)) return std::printf("unreadable: %s\n", err.c_str()), 1;
        std::vector<std::string> ids, partial;
        for (const ContentPack& p : reg.packs) {
            ids.push_back(p.id);
            if (p.maps_refused) partial.push_back(p.id);
        }
        for (const RecordEntry& e : entries) {
            const RecordFlags r = content_record_flags(reg.calls, ids, partial, e.flags, e.vars);
            std::printf("slot %d\n", e.slot);
            for (const int b : r.set) std::printf("set %d\n", b);
            for (const std::string& s : r.dropped) std::printf("dropped %s\n", s.c_str());
            for (const std::string& s : r.unloaded) std::printf("unloaded %s\n", s.c_str());
            for (const std::string& s : r.kept) std::printf("kept %s\n", s.c_str());
            for (const std::string& s : r.vars) std::printf("var %s\n", s.c_str());
        }
        return 0;
    }
#endif
    if ((argc == 3 || (argc == 5 && std::string(argv[3]) == "--packs")) && std::string(argv[1]) == "script") {
        StockCatalog stock;
        std::string source;
        if (!stock_catalog(disc, argv[0], &stock, &source)) return 2;
        std::ifstream in(fs::u8path(argv[2]) / "script.txt", std::ios::binary);
        if (!in) return std::printf("script.txt: cannot be read\n"), 1;
        const std::string text((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        std::map<std::string, std::vector<std::string>> arrivals;  /* with --packs: the pack screens a warp may name */
        ContentRegistry reg;
        int pack = 1;  /* the script's pack, 1-based in load order: one after the packs, unless it is a map of theirs */
        const ContentEntry* own = nullptr;  /* that map: a `fight` names its characters */
        if (argc == 5) {
            ContentReport report;
            const auto dir = fs::u8path(argv[4]).u8string();
            content_load(std::string(dir.begin(), dir.end()).c_str(), &stock, &reg, &report, {});
            pack = (int)reg.packs.size() + 1;
            for (const auto& [key, e] : reg.entries) {
                if (std::string(e.type->type) != "map") continue;
                arrivals[key] = content_map_arrivals(e);
                std::error_code ec;
                if (fs::equivalent(fs::u8path(content_map_files(e).script_path), fs::u8path(argv[2]) / "script.txt", ec)) {
                    own = &e;
                    for (size_t i = 0; i < reg.packs.size(); ++i)
                        if (reg.packs[i].id == e.pack) pack = (int)i + 1;
                }
            }
        }
        MapKeyResolver keys = content_mapscript_offline(&stock, argc == 5 ? &arrivals : nullptr);
        if (own) keys.character = [&](const std::string& n) { return content_map_character_sid(*own, n); };
        std::vector<CallEntry> calls = reg.calls;
        keys.call = [&](const CallUse& u) { return content_call_intern(&calls, pack, u); };
        const std::vector<MapChest> chests = own ? content_map_chests(*own) : std::vector<MapChest>{};
        const std::vector<MapPickup> pickups = own ? content_map_pickups(*own) : std::vector<MapPickup>{};
        const std::vector<MapShop> shops = own ? content_map_shops(*own) : std::vector<MapShop>{};
        MapScriptOut out;
        std::string err;
        if (!content_mapscript_compile(text, "script.txt", keys, &out, &err, MapSpawns{&chests, &pickups, &shops}))
            return std::printf("%s\n", err.c_str()), 1;
        for (size_t i = 0; i < out.bytes.size(); ++i) std::printf(i ? " %02x" : "%02x", out.bytes[i]);
        std::printf("\n");
        for (const std::string& k : out.map_keys) std::printf("warp %s\n", k.c_str());
        return 0;
    }
    /* map-section <packs-dir> <key>: the MAPHEAD section the pack screen gets bound to row 239 (script 241, offset
     * 0x65A8; content_maps.h), as hex: a stock Digimon as its id, a pack Digimon as ff (the game binds its slot), a
     * `when` flag by the registry's call table. */
    if (argc == 4 && std::string(argv[1]) == "map-section") {
        StockCatalog stock;
        std::string source, why;
        if (!stock_catalog(disc, argv[0], &stock, &source)) return 2;
        ContentRegistry reg;
        ContentReport report;
        const auto dir = fs::u8path(argv[2]).u8string();
        content_load(std::string(dir.begin(), dir.end()).c_str(), &stock, &reg, &report, {});
        const ContentEntry* e = content_find(&reg, argv[3]);
        if (!e || std::string(e->type->type) != "map") {
            for (const ContentProblem& p : report.problems) std::printf("%s\n", content_problem_text(p).c_str());
            return std::printf("%s: not a loaded map\n", argv[3]), 1;
        }
        std::ifstream in(fs::u8path(content_map_files(*e).map_path), std::ios::binary);
        const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        MapShape shape;
        content_map_shape(b.data(), b.size(), &shape);
        int pack = 0;
        for (size_t i = 0; i < reg.packs.size(); ++i)
            if (reg.packs[i].id == e->pack) pack = (int)i + 1;
        const auto value = [&](const MapCharacter& c) {
            const auto it = std::find(stock.digimon.begin(), stock.digimon.end(), c.digimon.substr(14));
            return c.digimon.compare(0, 14, "stock:digimon/") || it == stock.digimon.end() ? 0xFF
                                                                                          : (int)(it - stock.digimon.begin());
        };
        const auto flag = [&](const std::string& n) { return content_call_find(reg.calls, pack, {CallKind::Flag, n}); };
        const auto music = [&](const char* k) {
            const auto m = e->data.as_table().find("music");
            if (m == e->data.as_table().end() || !m->second.as_table().count(k)) return 0;
            return (int)m->second.as_table().at(k).as_integer();
        };
        std::vector<uint8_t> sec;
        const std::vector<MapPlace> recs = content_map_places(*e, shape, value, flag, &why);
        if (why.empty()) why = content_map_section(239, 241, 0x65A8, music("variant"), music("font"), recs, &sec);
        if (!why.empty()) return std::printf("%s\n", why.c_str()), 1;
        return std::printf("%s\n", hex_of(sec).c_str()), 0;
    }
    if (argc == 3 && std::string(argv[1]) == "service-script")
        return std::printf("%s\n", hex_of(content_service_script(std::atoi(argv[2]))).c_str()), 0;
    if (argc == 2 && std::string(argv[1]) == "efe-lists") {  /* "<move> <types>" per stock move 0x00-0x39, or "unknown" */
        StockCatalog st;
        std::string source;
        if (!stock_catalog(disc, argv[0], &st, &source)) return 2;
        if (st.efe_types.empty()) return std::printf("unknown\n"), 0;
        for (size_t m = 0; m < st.efe_types.size(); ++m) {
            std::printf("%zu", m);
            for (int16_t t : st.efe_types[m]) std::printf(" %d", t);
            std::printf("\n");
        }
        return 0;
    }
    if (argc == 2 && std::string(argv[1]) == "stock-keys") return stock_keys(disc, argv[0]);
    if (argc < 3) return usage();
    const std::string cmd = argv[1];
    if (cmd == "check" && argc == 3) {
        StockCatalog stock;
        std::string source;
        std::string bin;
        if (!stock_catalog(disc, argv[0], &stock, &source, &bin)) return 2;
        if (!source.empty()) std::fprintf(stderr, "content_check: using %s\n", source.c_str());
        ContentRegistry reg;
        ContentReport report;
        const auto dir = fs::path(argv[2]).u8string();
        content_load(std::string(dir.begin(), dir.end()).c_str(), &stock, &reg, &report, extra_packs);
        report.stock_source = source;
        for (const ContentProblem& p : report.problems) std::printf("%s\n", content_problem_text(p).c_str());
        for (const ContentProblem& p : report.conflicts) std::printf("%s\n", content_problem_text(p).c_str());
        for (const ContentProblem& p : report.warnings) std::printf("warning: %s\n", content_problem_text(p).c_str());
        const std::map<std::string, int> keep = check_move_slots(bin, stock, reg);
        /* Each [finisher] as the game resolves it (content_finisher_resolve), with the mod report. */
        for (const auto& [key, e] : reg.entries) {
            ContentFinisher fin;
            std::string field, why;
            if (std::string(e.type->type) != "digimon" ||
                content_finisher_resolve(content_fields(e), stock, &fin, &field, &why, key) != 1)
                continue;
            std::error_code ec;
            const auto size = fs::file_size(fs::u8path(content_asset_folder(reg, e, "finisher")) / fs::u8path(fin.effect), ec);
            std::string name;  /* the game's bytes; a Shift-JIS pair's (an apostrophe's) as \xNN, so the line is text */
            for (size_t i = 0, pair = 0; fin.name[i]; ++i) {
                pair = pair == 2 ? 1 : fin.name[i] >= 0x80 ? 2 : 0;  /* 2 a pair's first byte, 1 its second */
                name += pair ? "\\x" + hex_of(std::vector<uint8_t>(fin.name + i, fin.name + i + 1))
                             : std::string(1, (char)fin.name[i]);
            }
            std::fprintf(stderr, "finisher: %s: stand_in %d (%s), two_hit %s, name '%s', row %s, effect %s %llu B\n",
                         key.c_str(), fin.stand_in, fin.stand_in_from, fin.two_hit ? "true" : "false",
                         name.c_str(), hex_of(std::vector<uint8_t>(fin.row, fin.row + 16)).c_str(),
                         fin.effect.c_str(), (unsigned long long)(ec ? 0 : size));
        }
        /* Each pack item's effects as the game reads them (content_item_effects), with the mod report. */
        for (const auto& [key, e] : reg.entries) {
            if (std::string(e.type->type) != "item" || e.pack == "stock") continue;
            std::string line;
            for (const ItemEffect& x : content_item_effects(e)) {
                const auto n = [](const char* k, int32_t v) { return std::string(" ") + k + " " + std::to_string(v); };
                std::string s;
                switch (x.type) {
                case EffectType::Heal: s = "heal" + n("hp", x.hp) + n("mp", x.mp); break;
                case EffectType::Cure:
                    s = std::string("cure") + (x.status ? " status" : "") + (x.injury ? " injury" : "") +
                        (x.sickness ? " sickness" : "");
                    break;
                case EffectType::Revive: s = std::string("revive ") + (x.full ? "full" : "half"); break;
                case EffectType::Stat:
                    s = "stat" + n("offense", x.off) + n("defense", x.def) + n("speed", x.speed) + n("brain", x.brain) +
                        n("hp_max", x.hp_max) + n("mp_max", x.mp_max);
                    break;
                case EffectType::Food:
                    s = "food" + n("energy", x.energy) + n("weight", x.weight) + n("happiness", x.happiness) +
                        n("discipline", x.discipline) + n("tiredness", x.tiredness) + n("lifetime", x.lifetime) +
                        " hunger " + (x.hunger ? "true" : "false") + " refuse_when_full " +
                        (x.refuse_when_full ? "true" : "false");
                    break;
                case EffectType::Evolve:
                    s = "evolve into " + x.into;
                    for (size_t i = 0; i < x.from.size(); ++i) s += (i ? "," : " from ") + x.from[i];
                    break;
                case EffectType::SetVar:
                    s = "set_var " + x.var + (x.has_add ? " add " : " value ") + std::to_string(x.value);
                    break;
                case EffectType::Teach: s = "teach " + x.move; break;
                }
                line += (line.empty() ? "" : "; ") + s;
            }
            if (!line.empty()) std::fprintf(stderr, "effects: %s: %s\n", key.c_str(), line.c_str());
        }
        /* Each move's learners by the rule (content_moves.h): the mod report, and a warning when there are none. Without
         * a disc the stock move lists and effect lists are unknown. */
        for (const auto& [key, e] : reg.entries) {
            ContentMove mv;
            std::string field, why;
            if (std::string(e.type->type) != "move" || content_move_resolve(content_fields(e), stock, &mv, &field, &why, key) != 1)
                continue;
            if (stock.efe_types.empty() || stock.digimon_moves.empty()) {
                std::fprintf(stderr, "learners: %s: unknown (no disc)\n", key.c_str());
                continue;
            }
            std::string who;
            for (const std::string& k : content_move_learners(reg, stock, mv, &keep))
                who += (who.empty() ? "" : ", ") + k;
            if (who.empty()) std::printf("warning: %s: no Digimon can learn it\n", key.c_str());
            else std::fprintf(stderr, "learners: %s: %s\n", key.c_str(), who.c_str());
        }
        /* Each pack map as the loader read it (content_map_files), with the mod report. */
        for (const auto& [key, e] : reg.entries) {
            if (std::string(e.type->type) != "map" || e.pack == "stock") continue;
            const ContentFields f = content_fields(e);
            const MapFiles files = content_map_files(e);
            const auto count = [&](const char* k) {
                const ContentValue* v = content_field(f, k);
                return v && v->is_array() ? v->as_array().size() : (size_t)0;
            };
            std::error_code ec;
            const auto size = [&](const std::string& p) { return (unsigned long long)fs::file_size(fs::u8path(p), ec); };
            std::string doors;
            if (const ContentValue* v = content_field(f, "entrance"))
                for (const ContentValue& d : v->as_array())
                    doors += (doors.empty() ? "" : ", ") + d.as_table().at("host").as_string().str + " slot " +
                             std::to_string(d.as_table().at("slot").as_integer());
            std::fprintf(stderr, "map: %s: '%s', screen.map %llu B, screen.tfs %llu B, %zu arrivals, %zu exits, "
                                 "entrances: %s\n", key.c_str(), content_field(f, "name")->as_string().str.c_str(),
                         size(files.map_path), size(files.tfs_path), count("arrival"), count("exit"),
                         doors.empty() ? "none" : doors.c_str());
        }
        /* The chart: warnings with the others, placement with the mod report; icon sources with this disc's art (as
         * the game reports it: expected from the disc's files, not built; content_disc_art_expected). */
        std::string chart;
        const auto art = [&](int species) { return !bin.empty() && content_disc_art_expected(stock, species); };
        for (const std::string& l : content_chart_lines(reg, {false, nullptr, art})) {
            if (!l.compare(0, 9, "warning: ")) std::printf("%s\n", l.c_str());
            else chart += l + "\n";
        }
        if (!chart.empty())
            std::fprintf(stderr, "chart, as a new game with the Expanded Roster off sees it (page 1 is the stock "
                                 "chart):\n%s", chart.c_str());
        size_t cap = 1 << 20;
#ifdef CONTENT_TEST_TYPES
        if (const char* c = std::getenv("CONTENT_REPORT_CAP")) cap = (size_t)std::strtoul(c, nullptr, 10);
#endif
        std::vector<char> text(cap ? cap : 1);
        content_report_text(&report, text.data(), text.size());
        std::fputs(text.data(), stderr);
        return report.problems.empty() ? 0 : 1;
    }
    if (cmd == "schema" && argc == 3) {
        const ContentType* t = content_type(argv[2]);
        if (!t) {
            size_t n = 0;
            const ContentType* all = content_types(&n);
            std::string names;
            for (size_t i = 0; i < n; ++i)
                if (all[i].fields) names += (names.empty() ? "" : ", ") + std::string(all[i].type);
            std::fprintf(stderr, "unknown type '%s' (types: %s)\n", argv[2], names.c_str());
            return 2;
        }
        std::fputs(content_json_schema(*t).c_str(), stdout);
        return 0;
    }
    if (cmd == "new" && argc == 4) {
        const fs::path dir = argv[2];
        const std::string id = argv[3];
        if (!content_pack_id_valid(id)) {
            std::fprintf(stderr, "'%s' is not a pack id: lowercase a-z, 0-9 and dots, not stock or dw\n", id.c_str());
            return 2;
        }
        std::error_code ec;
        if (fs::exists(dir, ec) && !fs::is_empty(dir, ec)) {
            std::fprintf(stderr, "%s already exists and is not empty\n", argv[2]);
            return 2;
        }
        fs::create_directories(dir / "digimon" / "example", ec);
        fs::create_directories(dir / "items" / "example", ec);
        fs::create_directories(dir / "moves" / "example", ec);
        const std::vector<uint8_t> icon = content_icon_placeholder("Example Gem");
        std::ofstream tim(dir / "items" / "example" / "icon.tim", std::ios::binary);
        const bool tim_ok = (bool)tim.write((const char*)icon.data(), (std::streamsize)icon.size()) &&
                            (tim.close(), (bool)tim);
        if (ec || !tim_ok || !write_template(dir / "pack.toml", PACK_TOML, id) ||
            !write_template(dir / "digimon" / "example" / "digimon.toml", DIGIMON_TOML, id) ||
            !write_template(dir / "items" / "example" / "item.toml", ITEM_TOML, id) ||
            !write_template(dir / "moves" / "example" / "move.toml", MOVE_TOML, id)) {
            std::fprintf(stderr, "cannot write %s\n", argv[2]);
            return 1;
        }
        std::fprintf(stderr, "wrote %s (check it with: content_check check <its parent folder>)\n", argv[2]);
        return 0;
    }
    return usage();
}
