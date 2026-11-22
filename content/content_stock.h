/* The stock game's content keys (docs/CONTENT.md, Keys and the appendix). */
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

/* Builds the catalog from the game's own names; every filler uses it, so the host and the game agree. A name is
 * lowercased with every character outside a-z and 0-9 turned into '_'. A name already taken by a lower id, or an
 * empty one, gets "_<id>". digimon[id]: DIGIMON_DATA names; moves[id]: MOVE_NAMES; models: MMD base names. */
void content_stock_build(const char* const* digimon, size_t n_digimon, const char* const* moves, size_t n_moves,
                         const char* const* models, size_t n_models, StockCatalog* out);

/* The host's catalog: the names tools/gen_stock_keys.py read from the stock disc (content_stock_names.inc). The game
 * fills the same catalog from its guest tables with content_stock_build (Task 5). Returns 0. */
int content_stock_catalog(StockCatalog* out);
