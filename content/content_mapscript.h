/* The map script compiler (docs/CONTENT.md, "Map scripts"): script.txt to a DG script (docs/GAME.md 4.1: the section
 * table, then the bodies). The C++ twin of tools/newmap_engine.py (dialog_text, say, haul_tail) and the section table
 * tools/gen_newmap.py's boss_script writes. Pure: no disc, no game memory. */
#pragma once
#include <cstdint>
#include <functional>
#include <string>
#include <vector>

struct MapScriptOut {
    std::vector<uint8_t> bytes;
    std::vector<std::string> map_keys;  /* every key a `warp` names, once each, in script order (for row binding) */
};

/* How keys become numbers. item and map_row return the bound value or -1 (unknown); item_name is the name the paid
 * boxes print. Offline (content_check) they answer with placeholders so sizes and errors are checked. */
struct MapKeyResolver {
    std::function<int(const std::string&)> item;
    std::function<int(const std::string&)> map_row;
    std::function<std::string(int)> item_name;
};

/* True with *out filled; else false with *err "<file>:<line>: <reason>" ("line <n>: <reason>" for an empty file name,
 * and a bare reason for a fault of the whole script). A script over 0x4000 B (MAP_SCRIPT_BUFFER) is refused. */
bool content_mapscript_compile(const std::string& text, const std::string& file, const MapKeyResolver& keys,
                               MapScriptOut* out, std::string* err);

struct StockCatalog;
/* The resolver content_check and the load-time check use: a stock key answers with its stock id (item) or row (map),
 * any other well-formed key with a placeholder (item 128, map 239), anything else -1. With no catalog a stock key is
 * not checked (item 128, map 239). item_name is the game's name for a stock id, "Pack item" for the rest. */
MapKeyResolver content_mapscript_offline(const StockCatalog* stock);
