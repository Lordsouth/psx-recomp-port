/* The stock game's content keys (docs/CONTENT.md, Keys and the appendix). Every catalog is built through
 * content_stock_build, from the player's own game or, on the host only, from the committed USA name list. */
#pragma once
#include <cstddef>
#include <cstdint>
#include <set>
#include <string>
#include <vector>

struct StockCatalog {
    std::vector<std::string> digimon;  /* key names by id: stock:digimon/<name>, and its texture and voice */
    std::vector<std::string> moves;    /* key names by id: stock:move/<name> */
    std::vector<std::string> models;   /* stock:model/<name>, the MMD base names, sorted */
    std::set<std::string> keys;        /* every stock key */
};

/* The one naming rule, which every filler uses, so the host and the game agree. A name is lowercased with every
 * character outside a-z and 0-9 turned into '_'. A name already taken by a lower id, or an empty one, gets "_<id>".
 * digimon[id]: DIGIMON_DATA (0x8012CEB4) names; moves[id]: MOVE_NAMES (0x80126054); models: MMD base names. */
void content_stock_build(const char* const* digimon, size_t n_digimon, const char* const* moves, size_t n_moves,
                         const char* const* models, size_t n_models, StockCatalog* out);

/* The game's names, read from a Digimon World (USA) disc through read: the 180 DIGIMON_DATA names and the 122
 * MOVE_NAMES from SLUS_010.32 as it is on the disc (no patch touches the file), and every .MMD base name from the disc's
 * directories. Both sides call it: content_check with a .bin image (content_stock_from_disc), the dw.content plugin with
 * the mounted disc (psx_mod_read_disc_sectors). read fills one 2048-byte user sector and returns false on failure.
 * Returns 0, or -1 with *error set. */
typedef bool (*ContentSectorReader)(void* ctx, uint32_t lba, char* out);
int content_stock_from_iso(ContentSectorReader read, void* ctx, StockCatalog* out, std::string* error);

/* Host only (content_disc.cpp; the plugin does not link it): content_stock_from_iso over a MODE2/2352 .bin image.
 * Returns 0, or -1 with *error set. */
int content_stock_from_disc(const char* bin_path, StockCatalog* out, std::string* error);

/* Host only (content_disc.cpp): the catalog from content_stock_names.inc, the USA names tools/gen_stock_keys.py
 * committed. A reference and a fallback for content_check; the game reads its own disc instead. */
void content_stock_committed(StockCatalog* out);
