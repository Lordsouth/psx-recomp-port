/* The stock game's content keys (docs/CONTENT.md, Keys). No game names are in the repo: every catalog is built from
 * the player's own game, through content_stock_build. */
#pragma once
#include <cstddef>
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

/* The fillers, one per side:
 * - host (content_check): content_stock_from_disc below, from the player's disc image;
 * - game (Task 5, the dw.content plugin): reads the same three lists from the stock tables in guest memory, before
 *   any patch or fill changes them (the roster rewrites row 114), and the disc's file list, then calls
 *   content_stock_build. */

/* Host only (content_disc.cpp; the plugin does not link it): the catalog from a Digimon World (USA) image, MODE2/2352
 * .bin, read the way tools/dw_tables.py reads it. Returns 0, or -1 with *error set. */
int content_stock_from_disc(const char* bin_path, StockCatalog* out, std::string* error);
