/* content_check: the modders' pack validator (docs/CONTENT.md).
 *   content_check check <packs-dir>      one line per problem; exit 0 clean, 1 problems
 *   content_check schema <type>          JSON Schema for a content type
 *   content_check new <dir> <pack-id>    a template pack with one complete Digimon */
#include "content_schema.h"

#include <cstdio>
#include <filesystem>
#include <fstream>
#include <string>

namespace fs = std::filesystem;

/* docs/CONTENT.md shows these two files exactly as written here for pack id "example"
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

# Stock move ids or move keys. With the finisher, 16 at most.
moves = [2, 0, 4, 5, 3]
finisher = 59

# Each is a file in this folder or a stock asset key.
model = "stock:model/agumon"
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
favorite_food = 0             # a stock item id or an item key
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
hidden = false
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
                 "usage: content_check check <packs-dir>\n"
                 "       content_check schema <type>\n"
                 "       content_check new <dir> <pack-id>\n");
    return 2;
}

int main(int argc, char** argv) {
    if (argc < 3) return usage();
    const std::string cmd = argv[1];
    if (cmd == "check" && argc == 3) {
        int packs = 0;
        const auto problems = content_check_packs(fs::path(argv[2]).u8string(), &packs);
        for (const ContentProblem& p : problems) std::printf("%s\n", content_problem_text(p).c_str());
        if (problems.empty()) std::fprintf(stderr, "ok: %d pack(s), no problems\n", packs);
        return problems.empty() ? 0 : 1;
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
        if (ec || !write_template(dir / "pack.toml", PACK_TOML, id) ||
            !write_template(dir / "digimon" / "example" / "digimon.toml", DIGIMON_TOML, id)) {
            std::fprintf(stderr, "cannot write %s\n", argv[2]);
            return 1;
        }
        std::fprintf(stderr, "wrote %s (check it with: content_check check <its parent folder>)\n", argv[2]);
        return 0;
    }
    return usage();
}
