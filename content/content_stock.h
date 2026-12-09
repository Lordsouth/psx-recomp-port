/* The stock game's content keys (docs/CONTENT.md, Keys and the appendix). Every catalog is built through
 * content_stock_build, from the player's own game or, on the host only, from the committed USA name list. */
#pragma once
#include <cstddef>
#include <cstdint>
#include <functional>
#include <map>
#include <set>
#include <string>
#include <vector>

struct StockCatalog {
    std::vector<std::string> digimon;  /* key names by id: stock:digimon/<name>, and its texture and voice */
    std::vector<std::string> moves;    /* key names by id: stock:move/<name> */
    std::vector<std::string> items;    /* key names by id: stock:item/<name> */
    std::vector<std::string> models;   /* stock:model/<name>, the MMD base names, sorted */
    std::vector<std::string> shops;    /* stock:shop/<name>: port-defined, the same from a disc or the committed names */
    /* stock:map/<name>: the disc's MAP_ENTRIES (0x801292D4, 255 rows of 16 B; docs/GAME.md 3.1), the same from a disc or
     * the committed names. A file used by one row is keyed by its upper-case name ("MAYO03"); a file used by several
     * rows is keyed once per row ("YAKA25.65", "YAKA25.232") and its bare name is no key. Empty rows have no key.
     * maps: the key names in row order; map_rows: key name -> row. */
    std::vector<std::string> maps;
    std::map<std::string, int> map_rows;
    std::vector<std::string> item_names;  /* the items' names as the game prints them ("Off. Chip"), by id */
    std::set<std::string> keys;        /* every stock key */
    /* From a disc only (empty from the committed names), for content_check's move-count check (docs/CONTENT.md,
     * "Moves and a borrowed model"): each models[i]'s file extent (lba, bytes), and each Digimon's model as an index
     * into models (MMD_NAMES, -1 none) and its 16 move-list bytes (DIGIMON_DATA +35). */
    std::vector<std::pair<uint32_t, uint32_t>> model_extents;
    std::vector<int> digimon_model;
    std::vector<std::vector<uint8_t>> digimon_moves;
    /* From a disc only, for the chart layout (content_chart.h): each Digimon's level (DIGIMON_DATA +29), and the
     * (x, y) of EVO_CHART_BOXES' 61 rows (0x80124544), species i + 1 in row i. */
    std::vector<int> digimon_level;
    std::vector<std::pair<int, int>> chart_boxes;
    /* From a disc only: every file's extent (lba, bytes) by its upper-case base name (names are unique on the disc,
     * GAME.md 2.2), for content_disc_art (content_icons.h). */
    std::map<std::string, std::pair<uint32_t, uint32_t>> files;
    /* From a disc only: MOVE_DATA's 122 rows of 16 B (0x8012623C) and MOVE_NAMES' 122 words (0x80126054) as the disc's
     * executable holds them, the pristine copy a lent finisher row is restored from (content_finisher.h). */
    std::vector<uint8_t> move_data;
    std::vector<uint32_t> move_names;
    /* From a disc only, for sleep_anim (content_registry.cpp): each Digimon's boneCount (DIGIMON_DATA +20), and
     * models[i]'s bytes, set by the side that read the disc (content_stock_from_disc; dw_content.cpp's activation).
     * Empty: no disc, so a stock model's table is unknown. */
    std::vector<int> digimon_bones;
    /* From a disc only: each stock item's use gate by id, ITEM_PARA's itemColor byte (+0x1C): 0 field, 1 battle, 2
     * both, anything else none (inventory.c getItemOptionColor). Empty: no disc, so a stock item's gate is unknown and
     * an override of its `use` is refused (content_registry.cpp). */
    std::vector<uint8_t> item_gates;
    /* From a disc only: each stock item's price by id, ITEM_PARA's word at +0x14, for the shop price warning
     * (content_registry.cpp). Empty: no disc, so a stock good's own price is unknown and not checked. */
    std::vector<int32_t> item_prices;
    /* From a disc only: each stock MAP file's content_fnv over its whole extent as readFile delivers it, by the file's
     * upper-case name without ".MAP" ("MAYO03"). The entrance guard compares what loadMap read against it
     * (content_maps.h). */
    std::map<std::string, uint32_t> map_hashes;
    /* From a disc only: for each stock regular move 0x00-0x39, the union of the types on its species lists in
     * EFEDAT.EFE (the method of tools/dw_tables.py Disc.efe_lists), each sorted. Empty without a disc. */
    std::vector<std::vector<int16_t>> efe_types;
    /* From a disc only: ORIGINAL_DIGIMON_TYPES (0x8012A84C), the raw i16 row of each stock Digimon 0-0xB0 as the disc's
     * executable holds it (the rows getOriginalType answers from: content_stock_original_type). Empty without a disc. */
    std::vector<int16_t> original_types;
    std::function<bool(int model, std::vector<uint8_t>* out)> model_bytes;
};

/* Whether stock move `move` has a species list holding `type` (StockCatalog::efe_types); false for an unknown move or no disc. */
bool content_stock_effect_lists(const StockCatalog& st, int move, int16_t type);
/* The species-list types of one effect file (an EFEDAT entry's bytes, n of them): the sorted union of every list the
 * script's compatibility check reads (BTL_checkTechCompatibility: op 0x0C, offset, a nonzero head, 0x000E; Disc.efe_lists
 * in tools/dw_tables.py), each list 10-byte entries ended by a negative type; a match whose entries pass 176 is no
 * species list and is left out. The one parser: StockCatalog::efe_types is built by it, and a pack move's own effect
 * file is read by it. */
std::vector<int16_t> content_efe_types(const uint8_t* b, size_t n);
/* What getOriginalType answers for stock species d (src/main/effect_common.c:320): -1 above 0xB0 or with no disc, else
 * its row, or d itself when the row is negative. */
int content_stock_original_type(const StockCatalog& st, int d);

/* How many move slots a model's animation table holds: its entries less the 0x2E before the first move (GAME.md
 * 11.2). The table's offset is the file's second word; its entries are offsets from the table, and the table ends
 * where the lowest non-zero one points (the first animation's data follows it). -1 when the bytes are not such a
 * file. An equipped move n plays animation 0x2E + n, so a move list longer than this reads past the table. */
int content_mmd_move_slots(const uint8_t* mmd, size_t size);

/* Entry id of an animation table as tickAnimation plays it (src/main/anim.c:276-340). tbl: the table (the file's
 * second word on, or animPtr in RAM), n bytes of it readable; its entries are offsets from it. bones: the drawn
 * Digimon's boneCount, which sizes the header startAnimation reads before the instructions (anim.c:216-270).
 * 1: it plays to its frameCount (an instruction past it, or the stream's closing 0x0000). 0: it loops forever, a
 * 0x1000 loop of count 0xFF closed by a 0x2000 within its frames (an idle or a walk), so an animation that waits for
 * its end never ends. -1: entry 0 (startAnimation starts nothing) or it cannot be read (past n with no closing 0x0000,
 * or an instruction tickAnimation does not advance past). */
int content_anim_ends(const uint8_t* tbl, size_t n, uint32_t id, int bones);

/* The TMD's object count: the file's first word is the TMD's offset (loadMMD, src/main/model.c:3356), the TMD a header
 * {id 0x41, flags, nobj} and nobj 28-byte objects (TMDModel, include/dw/model.h). A skeleton bone's object indexes
 * them (initializeDigimonObject, src/main/model.c:2800). -1 if unreadable: not such a file, or the objects pass its
 * end. */
int content_mmd_object_count(const uint8_t* mmd, size_t size);

/* The disc's map file for each MAP_ENTRIES row ("" for an empty row), as the game builds the path (buildMapPath,
 * src/main/map.c:4101); 255 rows. */
#define CONTENT_MAP_ROWS 255

/* The shops' key names (stock:shop/<name>), port-defined and fixed, in the appendix's order. */
const std::vector<std::string>& content_stock_shops();

/* The one naming rule, which every filler uses, so the host and the game agree. A name is lowercased with every
 * character outside a-z and 0-9 turned into '_'. A name already taken by a lower id, or an empty one, gets "_<id>".
 * digimon[id]: DIGIMON_DATA (0x8012CEB4) names; moves[id]: MOVE_NAMES (0x80126054); items[id]: ITEM_PARA (0x801269DC)
 * names; models: MMD base names; map_files: MAP_ENTRIES' file names by row, "" for an empty row (the key rule above). */
void content_stock_build(const char* const* digimon, size_t n_digimon, const char* const* moves, size_t n_moves,
                         const char* const* items, size_t n_items,
                         const char* const* models, size_t n_models, const char* const* map_files, size_t n_map_files,
                         StockCatalog* out);

/* The game's names, read from a Digimon World (USA) disc through read: the 180 DIGIMON_DATA names, the 122
 * MOVE_NAMES and the 128 ITEM_PARA names from SLUS_010.32 as it is on the disc (no patch touches the file), and every .MMD base name from the disc's
 * directories. Both sides call it: content_check with a .bin image (content_stock_from_disc), the dw.content plugin with
 * the mounted disc (psx_mod_read_disc_sectors). read fills one 2048-byte user sector and returns false on failure.
 * Returns 0, or -1 with *error set. */
typedef bool (*ContentSectorReader)(void* ctx, uint32_t lba, char* out);
int content_stock_from_iso(ContentSectorReader read, void* ctx, StockCatalog* out, std::string* error);
/* Every file of an ISO 9660 disc read through read, by its upper-case base name (no ";1"): its extent (lba, bytes).
 * A directory that cannot be read is skipped. Returns 0, or -1 with *error set (no volume descriptor). */
int content_iso_files(ContentSectorReader read, void* ctx, std::map<std::string, std::pair<uint32_t, uint32_t>>* out,
                      std::string* error);

/* Host only (content_disc.cpp; the plugin does not link it): content_stock_from_iso over a MODE2/2352 .bin image.
 * Returns 0, or -1 with *error set. */
int content_stock_from_disc(const char* bin_path, StockCatalog* out, std::string* error);
/* Host only (content_disc.cpp): `size` bytes from sector lba of a MODE2/2352 .bin image (a model_extents entry). */
bool content_disc_read(const char* bin_path, uint32_t lba, uint32_t size, std::vector<uint8_t>* out);

/* Host only (content_disc.cpp): the catalog from content_stock_names.inc, the USA names tools/gen_stock_keys.py
 * committed. A reference and a fallback for content_check; the game reads its own disc instead. */
void content_stock_committed(StockCatalog* out);
