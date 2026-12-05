/* The map script compiler (docs/CONTENT.md, "Map scripts"): script.txt to a DG script (docs/GAME.md 4.1: the section
 * table, then the bodies). The C++ twin of tools/newmap_engine.py (dialog_text, say, haul_tail) and the section table
 * tools/gen_newmap.py's boss_script writes. Pure: no disc, no game memory. */
#pragma once
#include <cstdint>
#include <functional>
#include <map>
#include <string>
#include <vector>

struct MapScriptOut {
    std::vector<uint8_t> bytes;
    std::vector<std::string> map_keys;  /* every key a `warp` names, once each, in script order (for row binding) */
    std::vector<std::string> skipped;   /* "<file>:<line>: <why>", one per statement compiled to nothing (MAP_KEY_UNBOUND) */
};

/* A resolver's answer for a key the registry knows that has no value right now: a pack screen with no row, a pack item
 * that cannot bind. The statement naming it compiles to nothing (a `warp` does nothing; a `reward` gives nothing and
 * leaves its flag unset, so a later win pays it) and is listed in MapScriptOut::skipped; the rest compiles. Only the
 * serve-time resolver answers it: offline every well-formed key has a placeholder, so an unknown key still refuses. */
constexpr int MAP_KEY_UNBOUND = -2;

/* How keys become numbers. item and map_row return the bound value, MAP_KEY_UNBOUND, or -1 (unknown); item_name is the
 * name the paid boxes print. Offline (content_check) they answer with placeholders so sizes and errors are checked. */
struct MapKeyResolver {
    std::function<int(const std::string&)> item;
    std::function<int(const std::string&)> map_row;
    /* a pack screen's arrival by name: its 0-based index in that screen's [[arrival]] list, or -1 */
    std::function<int(const std::string& key, const std::string& arrival)> arrival;
    std::function<std::string(int)> item_name;
};

/* True with *out filled; else false with *err "<file>:<line>: <reason>" ("line <n>: <reason>" for an empty file name,
 * and a bare reason for a fault of the whole script). A script over 0x4000 B (MAP_SCRIPT_BUFFER) is refused. */
bool content_mapscript_compile(const std::string& text, const std::string& file, const MapKeyResolver& keys,
                               MapScriptOut* out, std::string* err);

struct StockCatalog;
/* The resolver content_check and the load-time check use: a stock key answers with its stock id (item) or row (map),
 * any other well-formed key with a placeholder (item 128, map 239), anything else -1. With no catalog a stock key is
 * not checked (item 128, map 239). arrivals: pack map key -> its arrival names in order; a name is looked up there
 * (null: every name is index 0, so sizes and other errors are still checked). item_name is the game's name for a stock id, "Pack item" for the rest. */
MapKeyResolver content_mapscript_offline(
    const StockCatalog* stock, const std::map<std::string, std::vector<std::string>>* arrivals = nullptr);
