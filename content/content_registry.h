/* The pack loader and the content registry (docs/CONTENT.md; docs/INTERNALS.md 3.6). content_check and the dw.content
 * plugin link the same code. Nothing here prints, exits or lets an exception out, and there is no global state. */
#pragma once
#include "content_mapscript.h"
#include "content_schema.h"
#include "content_stock.h"

#include <cstdint>

/* A pack's budget, checked from the folder listing before any of its files is read. The slowest file inside the
 * CONTENT_TOML_* caps parses in about 1 s per 256 KiB (content_schema.h), so 512 KiB bounds one pack at about 2 s.
 * A real digimon.toml is about 1.8 KB, so 256 Digimon fit both caps. */
#define CONTENT_PACK_MAX_FOLDERS 256        /* content folders, every type together */
#define CONTENT_PACK_MAX_TOML (512 * 1024)  /* bytes of pack.toml plus every content folder's file */

/* The launch's budget, over every pack: at most this much TOML is parsed (about 2,000 typical Digimon; at the worst
 * shape about 16 s, measured), and at most this many packs load. pack.toml files count as they are read, in folder order;
 * content counts in load order, and a pack past either limit is refused there. */
#define CONTENT_LAUNCH_MAX_TOML (4 * 1024 * 1024)
#define CONTENT_LAUNCH_MAX_PACKS 64

/* A Digimon's asset files (docs/CONTENT.md): a model must fit the partner buffer (gen_content_core.py PARTNER_BUFFER),
 * a texture is one ALLTIM row, 9 sectors, what loadDigimonTexture reads. */
#define CONTENT_MODEL_MAX 0x18800u
#define CONTENT_TEXTURE_ROW 0x4800u

/* Why a Digimon's texture file of these n bytes is not one ALLTIM row (CONTENT_TEXTURE_ROW: a 4-bit TIM with a
 * 16-colour CLUT of 1-16 rows and an image of at most 64 x 128 halfwords), or "": the check content_load makes of every
 * texture file. */
std::string content_texture_problem(const uint8_t* b, size_t n);

struct ContentPack {
    std::string id, version, folder;
    std::string root;  /* the absolute folder that `folder` is relative to: root + "/" + folder is the pack's folder */
    bool maps_refused = false;  /* a map folder of it was refused at load: its flags table is partial (content_saves) */
};

struct ContentOverride {
    std::string pack;  /* the pack id that set it: the last in load order */
    ContentValue value;
};

struct ContentEntry {
    std::string key;     /* <pack>:<type>/<name> */
    const ContentType* type;
    std::string pack;    /* its pack id; "stock" for stock content a pack overrides */
    std::string folder;  /* "<pack folder>/<type dir>/<name>", under root; empty for stock */
    std::string root;    /* its pack's ContentPack::root; empty for stock */
    ContentValue data;   /* its file as written (checked); an empty table for stock */
    std::map<std::string, ContentOverride> overrides;  /* by field: "radius", "stats.hp" */
};

/* Immutable once loaded. */
struct ContentRegistry {
    std::vector<ContentPack> packs;               /* the loaded packs, in load order */
    std::map<std::string, ContentEntry> entries;  /* by key: every loaded entry, and stock content with overrides */
    StockCatalog stock;  /* the catalog content_load was given (empty without one), for the chart layout; not hashed */
    /* The call table (content_mapscript.h): every loaded map script's flag and variable uses, in pack load order, then
     * folder, then source order. Host memory, the same for the same pack set, so it is not hashed either. */
    std::vector<CallEntry> calls;
};

struct ContentPackReport {
    std::string folder, id, version;  /* id and version are empty when pack.toml was not read */
    bool loaded = false;
    std::vector<std::string> contents;   /* keys */
    std::vector<std::string> overrides;  /* "<key> <field>" */
};

struct ContentReport {
    int found = 0;                          /* pack folders */
    std::vector<ContentPackReport> packs;   /* loaded ones in load order, then refused ones by folder */
    std::vector<ContentProblem> problems;   /* everything refused: one line each */
    std::vector<ContentProblem> conflicts;  /* a field two packs override: all named, the later wins */
    std::vector<ContentProblem> warnings;   /* loaded, but not supported yet: said every time, never refused */
    uint64_t hash = 0;                      /* content_registry_hash */
    bool stock_checked = false;             /* false: no StockCatalog, so stock keys were taken unchecked */
    std::string stock_source;               /* set by the caller after loading: where the catalog came from, when
                                               the report should say ("the committed USA name list (no disc)") */
};

/* Loads every pack in packs_dir (UTF-8; a missing folder holds no packs): checks, dependencies, load order, keys and
 * overrides (docs/CONTENT.md). A bad content folder, override or pack is refused whole and the rest loads. stock may
 * be nullptr when no catalog is available (content_check without a disc): stock: keys are then not checked, and the
 * report says so. Returns the number of problems.
 * packs_dir as before, then each extra pack folder (itself one pack, e.g. mods/generated/dw15; a missing one holds no
 * pack), reported as "<parent name>/<name>" ("generated/dw15"). Same rules, budgets and duplicate-id refusal across
 * all of them. */
int content_load(const char* packs_dir, const StockCatalog* stock, ContentRegistry* out, ContentReport* report,
                 const std::vector<std::string>& extra_packs = {});

/* A loaded entry, or stock content a pack overrides; nullptr otherwise (a plain stock key is in StockCatalog). */
const ContentEntry* content_find(const ContentRegistry* reg, const char* key);

/* An entry's fields by dotted name ("radius", "raise.energy_cap", "evolution.requirements.hp"): its file, then the
 * overrides other packs set on it, which win. The one lookup every reader of an entry uses. */
using ContentFields = std::map<std::string, const ContentValue*>;
ContentFields content_fields(const ContentEntry& e);
const ContentValue* content_field(const ContentFields& f, const char* name);
/* A pack map's built files (docs/CONTENT.md, "Maps"), absolute paths; e is a loaded `map` entry (its folder checked to
 * hold them, each MAP and TFS within the game's 0x78800-byte read buffer). */
struct MapFiles {
    std::string map_path, tfs_path, script_path;
};
MapFiles content_map_files(const ContentEntry& e);
/* What loadMap reads of a built MAP (docs/GAME.md 3.3, 3.7-3.9; src/main/map.c:4033-4081): its TIM counts by depth
 * (MAP_ENTRIES' n8 and n4, which the file does not store: each TIM's pmode says), the entity and collision blocks'
 * offsets, the non -1 tiles of its grid and each map-Digimon record's typeId. content_map_shape returns why the bytes
 * are not a MAP the game can load ("" when they are); content_tfs_problem why a TFS is not one for `tiles` tiles
 * (at least docs/GAME.md 3.5's size, which every stock pair is exactly; a longer file's tail is never read). The load refuses a folder either fails (so a placeholder is
 * never served). */
struct MapShape {
    uint32_t n8 = 0, n4 = 0, entities = 0, collision = 0, tiles = 0;
    std::vector<int16_t> record_types;
    std::vector<uint32_t> record_at;  /* each record's file offset: typeId at +0, scriptId at +0x14 (docs/GAME.md 3.8) */
};
std::string content_map_shape(const uint8_t* b, size_t n, MapShape* out);
std::string content_tfs_problem(const uint8_t* b, size_t n, uint32_t tiles);
/* A loaded `map` entry's [[arrival]] names in order (a script's `warp` names one; its index is what the port uses). */
std::vector<std::string> content_map_arrivals(const ContentEntry& e);

/* A pack screen's characters (docs/CONTENT.md, "Characters and fights"): its [[character]] tables in order. */
struct MapCharacter {
    std::string name;
    int record;
    std::string digimon;  /* a Digimon key */
    std::string when;     /* "", "flag <name>", "not flag <name>", "trigger <n>" or "not trigger <n>" */
    int autotalk = 0;
    std::vector<std::string> moves;  /* its `moves`: 1-4 move keys, or empty (the record's own) */
};
std::vector<MapCharacter> content_map_characters(const ContentEntry& e);
/* A character's `moves` served into its record (Part 9 Phase B; docs/GAME.md 3.8 and 7.4). row: its species' 16 move-list
 * bytes as the fight reads them; built: the record's own movesPrio (+0x34). out[0..3], moves[4] (+0x2C): 0x2E + k for a
 * stock move in row slot k, 0xFF for a pack move (the fight's lend fills it) or a stock move the row lacks, 0xFF past
 * the list. out[4..7], movesPrio: a listed slot keeps its built weight, or takes the record's largest when that is 0 (1
 * when every weight is 0), so the pick can take it; an unlisted slot gets 0, so it draws no idle waits. False (out
 * untouched) when c lists no moves. */
bool content_character_moves(const MapCharacter& c, const StockCatalog& st, const uint8_t row[16], const int16_t built[4],
                             int16_t out[8]);
/* A pack screen's chests (docs/CONTENT.md, "Chests and pickups"): its [[chest]] tables in order, each flag named
 * (`<folder>_<name>` when map.toml names none). */
std::vector<MapChest> content_map_chests(const ContentEntry& e);
/* Its pickups likewise: its [[pickup]] tables in order, a once pickup's flag named as a chest's. */
std::vector<MapPickup> content_map_pickups(const ContentEntry& e);
/* Its shops (docs/CONTENT.md, "Shops on pack screens"): its [[shop]] tables in order, a good's price 0 when map.toml
 * names none (the item's own). */
std::vector<MapShop> content_map_shops(const ContentEntry& e);
/* A character's talk script id: its record's scriptId in screen.map (read now), or -1 (no such name or record). */
int content_map_character_sid(const ContentEntry& e, const std::string& name);

/* One record as the row's MAPHEAD section places it: type -1 is not placed; cond -1 always, else placed while trigger
 * id is set (0) or clear (1), the IF of docs/GAME.md 4.5 around its LOAD_DIGIMON and SET_DIGIMON. */
struct MapPlace {
    int type = -1;
    int autotalk = 0;
    int cond = -1;
    unsigned id = 0;
};
/* Each record of e's built file (shape) as placed: a record no character names keeps its built type, autotalk 0,
 * always; a character's type is value(character) (-1: not placed) and its `when` resolves through flag_id (a pack
 * flag's call id, -1 when it has none). Empty with *why when a `when` cannot be resolved. */
std::vector<MapPlace> content_map_places(const ContentEntry& e, const MapShape& shape,
                                         const std::function<int(const MapCharacter&)>& value,
                                         const std::function<int(const std::string&)>& flag_id, std::string* why);
/* The section of a pack screen on `row` with script `sid`, at MAPHEAD offset `at` (content_maps.h, BINDING A ROW):
 * FB 00 sid row, 1E 00 F5 variant, 5D font, then a LOAD_DIGIMON per species and a SET_DIGIMON per record placed
 * always, then one IF per run of consecutive records on one condition (the species only it places loaded inside),
 * FE 00. "" with *out, else why: over CONTENT_MAP_SECTION_MAX bytes. */
#define CONTENT_MAP_SECTION_MAX 93u
std::string content_map_section(unsigned row, unsigned sid, unsigned at, int variant, int font,
                                const std::vector<MapPlace>& recs, std::vector<uint8_t>* out);
/* The absolute folder (root + "/" + folder) a file asset `field` of e is read from: the overriding pack's folder when
 * another pack's override set it (its paths are from that pack's root), else the entry's own folder. "" when none. */
std::string content_asset_folder(const ContentRegistry& reg, const ContentEntry& e, const char* field);

/* A Digimon's own finisher, `finisher` as a table (docs/CONTENT.md, "[finisher]"; content_finisher.h lends it). The
 * effect is one EFEDAT entry's bytes: at least its 13-word header, at most what the CD read of an effect fills
 * (addFileReadRequest's 0x5000, src/btl/battle_effect.c:1614). */
#define CONTENT_EFFECT_MIN 0x34u
#define CONTENT_EFFECT_MAX 0x5000u
/* An effect's header (EfeFileHeader, include/dw/efe.h) against the n bytes of its file. Each mode's loader trusts it
 * (BTL_setupLoadedEFEFile state 0x15, src/btl/battle_effect.c:1786-1821; STD and VS the same): the EFE heap moves on
 * by tmdEnd + 0x34, and startScript, initScript, uvAnims, uvAnimsEnd and subEffects are offsets from +0x34, where the
 * load writes each of the numSubEffects 28-byte EfeSubEffect entries (efe.h). So: 0 <= tmdStart <= tmdEnd,
 * tmdEnd + 0x34 <= n, each offset in [0, n - 0x34), and subEffects + 28 x numSubEffects <= n - 0x34 (numSubEffects
 * >= 0). "" when it holds, else what does not. */
std::string content_effect_header_problem(const uint8_t* b, size_t n);
/* A Digimon's own voice (docs/CONTENT.md, "[voice]"; content_voice.h serves it): one chunk of the game's voice banks,
 * u32 vhOffset, u32 vbOffset, a VAB header ("pBAV"), then the body. The game reads 7 sectors of VBALL.VHB (battle) or
 * 15 of VLALL.VHB (field) into GENERAL_BUFFER, copies vbOffset - vhOffset bytes into a 0x1000-byte header buffer
 * (VHB_HEADER_*, src/main/sound.c:25-29) and transfers the body into its bank's sound memory: 0x2800 B for each battle
 * bank (vab 4-7), 0x7800 B for the field bank (vab 3) (VHB_SOUNDBUFFER_START, GAME.md 11.1). */
#define CONTENT_VOICE_BATTLE_MAX 14336u   /* 7 sectors */
#define CONTENT_VOICE_FIELD_MAX 30720u    /* 15 sectors */
/* Why n bytes are not one battle (field false) or field voice chunk, or "": the size, the pBAV header at a 4-aligned
 * vhOffset, a header of 1-0x1000 B that holds the VAG size table (after 32 + 128 x 16 + programs x 512 B), at least one
 * program (playSound plays program 0, src/main/sound.c:641-648), and a body (the table's sizes, u16 << 3 each, for
 * entries 0..vs) inside the file and within the bank's sound memory. */
std::string content_voice_problem(const uint8_t* b, size_t n, bool field);
struct ContentFinisher {
    uint8_t row[16] = {};      /* the MOVE_DATA row a fight lends: inline numbers, or the numbers key's stock row */
    uint8_t name[17] = {};     /* the game's bytes (content_text_to_game), NUL-terminated */
    int numbers = -1;          /* a numbers key's stock id; -1 inline */
    int stand_in = -1;         /* the id its move list holds outside fights; -1 unknown (no disc catalog) */
    const char* stand_in_from = "";  /* "given", "numbers'", "effect_type's", "its model lender's" */
    bool two_hit = false;
    std::string effect;        /* the effect file, relative to the folder content_asset_folder(.., "finisher") gives */
};
/* f: a Digimon's fields (content_fields), st: the catalog, key: the entry's key (a stock Digimon's implicit
 * effect_type is itself). 0: `finisher` is no table; 1: resolved into *out; -1: refused, *field ("finisher.<part>")
 * and *why say why. A row or stand_in the catalog cannot give (no disc: no MOVE_DATA rows, no stock move lists; no
 * catalog: no names) is left zero / -1, never refused. */
int content_finisher_resolve(const ContentFields& f, const StockCatalog& st, ContentFinisher* out, std::string* field,
                             std::string* why, const std::string& key = "");

/* A starter's starting move (docs/CONTENT.md, "starter"; content_starter.h): its table's move, else its first move.
 * Returns the stock move id (a stock key resolved through stock, which may be nullptr) or -1 when it cannot be named,
 * -2 when f is no starter (`starter` absent or false). *index (may be nullptr) is its slot in `moves`, -1 when it is not
 * one of them. */
int content_starter_move(const ContentFields& f, const StockCatalog* stock, int* index);

/* FNV-1a 64 over the load order (ids, versions) and every entry (key, data, overrides). No packs: 0xcbf29ce484222325. */
uint64_t content_registry_hash(const ContentRegistry* reg);

/* The mod report: each pack, its version, contents and overrides, then refusals and conflicts. Cut to fit cap. */
void content_report_text(const ContentReport* report, char* buf, size_t cap);
