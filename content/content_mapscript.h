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
 * leaves its flag unset, so a later win pays it; a `give item` or `take item` does nothing) and is listed in
 * MapScriptOut::skipped; the rest compiles. An `if item` on such an item is not skipped but folded: it counts 0, only
 * the branch that then holds is emitted, and nothing in the other branch is listed. Only the
 * serve-time resolver answers it: offline every well-formed key has a placeholder, so an unknown key still refuses. */
constexpr int MAP_KEY_UNBOUND = -2;

/* A pack flag or variable a script names (docs/CONTENT.md, "Map scripts"). The call table (built at registry load from
 * every pack script, in pack load order, then folder, then source order) holds one entry per flag name, serving test,
 * set and clear, and one per distinct variable test or action; entry i is trigger id CALL_BAND + i, which the script's
 * SET_TRIGGER, UNSET_TRIGGER and IF name and dw.content's getTriggerOffset override answers (content_flags.h). */
enum class CallKind : uint8_t { Flag, VarTest, VarSet, VarAdd, Teach, Knows };
/* Teach and Knows name a pack move, not a flag or variable: var is its key ("<pack>:move/<name>"), run by dw_moves
 * (Teach on a set, Knows on a test). They take no flag bit and no variable row. */
enum class Cmp : uint8_t { Eq, Ne, Lt, Le, Gt, Ge };
struct CallUse {
    CallKind kind = CallKind::Flag;
    std::string var;     /* the flag's or variable's name, a pack variable's rules (content_saves.h) */
    Cmp cmp = Cmp::Eq;   /* VarTest's; Eq for the others */
    int32_t value = 0;   /* VarTest's operand, the value VarSet sets or VarAdd adds; 0 for Flag */
    int line = 0;        /* where the script names it; not part of the entry */
    std::string field;   /* line 0: the map.toml field naming it ("character[<n>].when", "chest[<n>].flag") */
};
struct CallEntry {
    int pack;  /* 1-based in the registry's load order, as the variable rows hold it */
    CallKind kind;
    std::string var;
    Cmp cmp;
    int32_t value;
    int bit = -1;  /* a Flag's bit in the arena's FLAG_BITS: its place among the table's Flag entries (content_flags.h) */
};
constexpr int CALL_BAND = 0x8000;    /* the first call id: ids below it are the stock triggers' (docs/GAME.md 4.8) */
constexpr size_t CALL_MAX = 0x7FFF;  /* ids 0x8000-0xFFFE: 0xFFFF is the game's "none" (dw_decomp/src/main/utils2.c:561) */
/* The id of pack's use in the table, or -1. intern: the same, appending a new entry (-1 once CALL_MAX are held). */
int content_call_find(const std::vector<CallEntry>& table, int pack, const CallUse& use);
int content_call_intern(std::vector<CallEntry>* table, int pack, const CallUse& use);

/* A record entry's pack flags read against this session's table (pack_ids: the loaded packs in load order; partial:
 * those of them with a map folder refused at load, whose table may lack flags they still have; content_saves applies
 * it at a load, and at a save to the stamped entry's strings for the carry; content_check_test record-flags prints
 * it). flags: the entry's "<pack> <name>..." strings; vars: its "<pack> <name> <value>" lines, where a card from
 * before record format 7 kept a set flag as a line holding 1. */
struct RecordFlags {
    std::vector<int> set;               /* the bits to set */
    std::vector<std::string> dropped;   /* "<pack> <name>": a loaded pack's name that is no longer one of its flags */
    std::vector<std::string> unloaded;  /* the flags strings of packs not loaded, as written (the next save carries them) */
    std::vector<std::string> kept;      /* "<pack> <name>": a partial pack's name not in the table, carried, not dropped */
    std::vector<std::string> vars;      /* the vars lines that are not a current flag's: real variables */
};
RecordFlags content_record_flags(const std::vector<CallEntry>& table, const std::vector<std::string>& pack_ids,
                                 const std::vector<std::string>& partial, const std::vector<std::string>& flags,
                                 const std::vector<std::string>& vars);

/* How keys become numbers. item and map_row return the bound value, MAP_KEY_UNBOUND, or -1 (unknown); item_name is the
 * name the paid boxes print. Offline (content_check) they answer with placeholders so sizes and errors are checked. */
struct MapKeyResolver {
    std::function<int(const std::string&)> item;
    std::function<int(const std::string&)> map_row;
    /* a pack screen's arrival by name: its 0-based index in that screen's [[arrival]] list, or -1 */
    std::function<int(const std::string& key, const std::string& arrival)> arrival;
    std::function<std::string(int)> item_name;
    /* a flag or variable use: its call id (CALL_BAND up), or -1 when the table has none (content_mapscript_offline's
     * answers -1: a resolver that compiles flag scripts binds its pack's table) */
    std::function<int(const CallUse&)> call;
    /* a [[character]] of the screen by name: its record's talk script id (0-254), MAP_KEY_UNBOUND for one not
     * standing now (the serve-time resolver: left out of its `fight`, which compiles to nothing when none stands), or
     * -1 (offline: -1, so a `fight` compiles only where the screen's map.toml is known) */
    std::function<int(const std::string&)> character;
    /* a pack flag of the script's pack by name: set now (the serve-time resolver reads FLAG_BITS); null: clear. A chest
     * whose flag is set is placed open with stock item 0 and its item is never asked for. */
    std::function<bool(const std::string& flag)> flag_set;
};

/* What a pack screen's map.toml places (docs/CONTENT.md, "Chests and pickups"), compiled into its arrival. */
struct MapChest {
    std::string name, item, flag;  /* flag: its pack flag's name, `<folder>_<name>` when map.toml names none */
    int x, z, facing;
};
struct MapPickup {
    std::string name, item, flag;  /* flag: "" when not once */
    int x, z;
    bool once;
    int chance;                    /* 1-100 */
};
/* A pickup's cell, its SPAWN_ITEM's operands: the inverse of spawnItem's placement of cell (cx, cy) at
 * ((cx - 50) * 100 + 50, (50 - cy) * 100 - 50) (docs/GAME.md 4.6), floored. */
inline std::pair<int, int> content_pickup_cell(int x, int z) {
    const auto floor100 = [](int v) { return v >= 0 ? v / 100 : -((99 - v) / 100); };
    return {floor100(x - 50) + 50, 50 - floor100(z + 50)};
}
struct MapShop {  /* goods are (item key, price); price 0 = the item's own */
    std::string name;
    std::vector<std::pair<std::string, int>> goods;
};
/* `shop <name>` opens the stock buy shop (CALL_ROUTINE 8, docs/GAME.md 17.11) with SHOP_PSTAT (free and not saved,
 * docs/GAME.md 4.7) holding the shop's index + 1 and trigger SHOP_FOUND set for openShop's `found` gate; dw.content's
 * shopFillBuyItemList wrap lists the goods of the shop SHOP_PSTAT names (content_items.cpp). */
constexpr int SHOP_PSTAT = 46;
constexpr int SHOP_FOUND = 0x180;
struct MapSpawns {  /* null members: none */
    const std::vector<MapChest>* chests = nullptr;
    const std::vector<MapPickup>* pickups = nullptr;
    const std::vector<MapShop>* shops = nullptr;
};

/* True with *out filled; else false with *err "<file>:<line>: <reason>" ("line <n>: <reason>" for an empty file name,
 * and a bare reason for a fault of the whole script). A script over 0x4000 B (MAP_SCRIPT_BUFFER) is refused. A `shop`
 * names one of spawns.shops (none: every name is unknown). spawns:
 * the screen's chests, each a SPAWN_CHEST at the start of the arrival (one is made when the script has none), its
 * flag's id from keys.call; a chest whose item answers MAP_KEY_UNBOUND (its flag clear) is not placed and is listed in
 * out->skipped as "map.toml: chest <name>: ...". Then the pickups, each a SPAWN_ITEM: a once pickup under an IF on its
 * flag (clear), and nothing at all while keys.flag_set says it is set; one with chance < 100 under STORE_RANDOM into
 * pstat 90 and an IF on it. A pickup whose item answers MAP_KEY_UNBOUND is skipped likewise ("map.toml: pickup ..."). */
bool content_mapscript_compile(const std::string& text, const std::string& file, const MapKeyResolver& keys,
                               MapScriptOut* out, std::string* err, const MapSpawns& spawns = {});

struct StockCatalog;
/* The resolver content_check and the load-time check use: a stock key answers with its stock id (item) or row (map),
 * any other well-formed key with a placeholder (item 128, map 239), anything else -1. With no catalog a stock key is
 * not checked (item 128, map 239). arrivals: pack map key -> its arrival names in order; a name is looked up there
 * (null: every name is index 0, so sizes and other errors are still checked). item_name is the game's name for a stock id, "Pack item" for the rest. */
MapKeyResolver content_mapscript_offline(
    const StockCatalog* stock, const std::map<std::string, std::vector<std::string>>* arrivals = nullptr);
