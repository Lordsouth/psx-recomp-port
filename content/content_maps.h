/* Maps from files (docs/superpowers/specs/2026-12-04-maps-from-files-design.md): entrances into stock screens, added
 * at run time, and pack screens on rotating MAP_ENTRIES rows, served from their folders.
 *
 * THE HOOK (docs/GAME.md 3.2). loadMap is called only by MAPHEAD op FB, as loadMap(CURRENT_SCREEN_ID)
 * (src/main/script_interp.c:2853). It reads the row's MAP into GENERAL_BUFFER with readFile, then hands the entity
 * block to loadMapEntities (which copies the warps and places the tamer at spawn CURRENT_EXIT) and the collision block
 * to loadMapCollisionData (src/main/map.c:4033-4081). dw.content's readFile override wraps that one read: the original
 * runs, then content_maps_patch_host writes each entrance's warp slot (six i16 fields) and door cells (warp cell 110 +
 * slot) into the buffer, before anything reads it. SKIP_MAP_FILE_READ, the only way loadMap skips the read, is never
 * set nonzero by the game (GAME.md 3.2), so every load of a host runs through the wrap.
 *
 * The guard: an entrance is applied only when the row being loaded is its host row, the bytes just read hash
 * (content_fnv over the file's size) to its host_hash, and its warp slot is empty in them (targetMap -1). Otherwise the
 * host loads as read, a line says why and content.map.entrance_refused counts it.
 *
 * Emulation thread only (the disc reads). The list is host state, fixed between calls to content_maps_set_entrances. */
#pragma once
#include <cstdint>
#include <string>
#include <utility>
#include <vector>

struct MapEntrance {
    std::string key;                       /* who asked (a pack screen's key; test entrances say "test:...") */
    std::string target_key;                /* the pack screen it leads to, bound by the patch; "" for target_row */
    int host_row;                          /* the stock MAP_ENTRIES row the door is added to */
    int slot;                              /* the host's warp slot, 0-9; its cells become 110 + slot */
    std::vector<std::pair<int, int>> cells;  /* {row, column}, each 0-99 */
    int16_t back_x, back_y, back_z, back_facing;  /* the slot's spawn: where the tamer stands coming back */
    int target_row;                        /* the row the door leads to when target_key is "" */
    int target_exit;
    uint32_t host_hash;                    /* the host file's stock hash (content_maps_stock_hash) */
};

/* Replaces the list (content_maps_activate sets the folders'); _add appends one (the test verb). */
void content_maps_set_entrances(std::vector<MapEntrance> e);
void content_maps_add_entrance(MapEntrance e);

/* True when this readFile path is the MAP of the row loadMap is loading and an entrance names that row: the read is
 * wrapped. */
bool content_maps_host_read(uint32_t path_ptr);

/* After the original readFile of a host's MAP: applies each entrance on that row whose guard holds. `size` is the
 * file's size. True when it changed the buffer; refusals and applications are appended to *log, one line each. */
bool content_maps_patch_host(uint32_t path_ptr, uint32_t buffer, uint32_t size, std::string* log);

/* The MAP path loadMap builds for a row (buildMapPath, src/main/map.c:4101): \MAP\MAP<row/15+1>\<file>.MAP; empty for
 * an empty row. */
std::string content_maps_path(int row);

/* A stock row's MAP file hash, content_fnv over its size as the disc holds it. False if it cannot be read. */
bool content_maps_stock_hash(int row, uint32_t* out);

/* ---- Pack screens on rotating rows ------------------------------------------------------------------------------
 * THE POOL. MAP_ENTRIES rows 239-246 and 250-252 (empty on the stock disc, docs/GAME.md 3.1) whose 16 bytes are zero at
 * the arena fill: a SlotTable (content_slots.h) "map row" over values 239-252 in the arena's MAP_SLOT_TABLE, 247-249
 * and every row a package still patches reserved. A pack screen holds a row only while bound. Exhaustion is the loud
 * error `ERROR: map rows exhausted: <key> not bound` (counter content.map.rows_exhausted), never a reuse.
 *
 * BINDING A ROW writes, in guest memory (so savestates carry it):
 *   - MAP_ENTRIES[row]: file "PK<row>" (never a disc name: its reads are answered here), n8 and n4 from the built
 *     MAP's TIMs, flags = [music] bank | 0x40 unless time_of_day | 0x80 (records are read), loading_name;
 *   - its MAPHEAD section, `FB 00 <script id> <row>`, `1E 00 F5 <variant>`, `5D <font>`, one `46 <type>` per species and
 *     `47 <type> <slot> <autotalk>` per record placed always, then each conditional record's IF (content_map_section,
 *     content_registry.h), `FE 00`, at
 *     MAPHEAD offset 0x65A8 + 93 x the row's pool index (table entries 256-511, which the Black Market's DLL package
 *     used until Part 8 Phase B; never read by getScript, docs/GAME.md 4.1), and row's entry in MAPHEAD's section table
 *     repointed there. Script id 241 + (row - 239) for rows 239-246, 249 + (row - 250) for 250-252.
 *
 * WHAT BINDS: the entrance patch, the screen its door leads to (before it writes targetMap); serving a pack screen's
 * MAP, every pack screen its [[exit]]s and its script's warps name (before loadMapEntities copies the warps); the
 * `content map bind` verb; a save's record entry naming the screen, at its load (content_saves.cpp). WHAT HOLDS
 * (the sweep at every map load, content_maps_map_loaded): CURRENT_SCREEN_ID (the row loading: CURRENT_SCREEN is still
 * the last one at loadMapCollisionData), CURRENT_SCREEN, PREVIOUS_SCREEN,
 * TARGET_MAP and the live MAP_WARPS' targetMap, all strict. A freed row's MAP_ENTRIES row is zeroed and the poop piles
 * on it removed (WORLD_POOP, as the save remap does at a save). A bind during a MAP read that finds no free row
 * reclaims first (content.map.rows_reclaimed): a sweep holding the rows above but MAP_WARPS (still the screen being
 * left's) and, in their place, what the loading row names (a host's entrance targets, a pack screen's [[exit]]s and
 * script warps), so a screen's exits are not refused for rows only the screen being left holds.
 *
 * SERVING (dw.content's file overrides, content_assets.cpp): \MAP\MAP<n>\PK<row>.MAP and .TFS of a bound row are the
 * folder's screen.map and screen.tfs. The MAP is written first: warp slot i's spawn from [[arrival]] i; each
 * [[exit]]'s slot to its bound row and arrival; a slot no exit names, or an exit whose pack screen got no row, gets
 * targetMap -1 and its 110 + slot cells become wall (0x80): a warp cell reads targetMap with no check
 * (src/main/tamer.c:694-698), so -1 there would change map to row 255. getScript(script id) is answered by compiling
 * script.txt with the values bound now (items bound in the item table), every call: values rotate, so an active id is
 * never trusted. A statement naming a pack key with no value now (MAP_KEY_UNBOUND, content_mapscript.h) compiles to
 * nothing, with a WARN line and content.map.script_skipped. A bind reads and checks both files and keeps them for the session, so a bound row's bytes are in
 * memory whenever asked for. If serving still fails (an exception), the disc's PK<row> path, which does not exist, is
 * never read: the row becomes the stock MAYO03 for that load (its MAP_ENTRIES row copied, so the TFS comes from the
 * disc too; the section stops after its music, no cast) with an ERROR line and content.map.serve_failed. Emulation
 * thread, but for dw_content_map_tfs. */
struct ContentRegistry;
struct ContentEntry;
struct StockCatalog;

/* The registry's map entries become the pool's, their [[entrance]]s the entrance list (one line each to *log for an
 * entrance that cannot be guarded). Both null: inert. */
void content_maps_activate(const StockCatalog* stock, const ContentRegistry* reg, std::vector<std::string>* log);
/* At the arena fill: the pool's rows cleared and the reserved ones marked. Returns the report line. */
std::string content_maps_fill();
/* At every map load: the sweep. One line per freed row and per broken reference. Run before the Digimon sweep, so a
 * freed row's characters are released by that same load. */
std::vector<std::string> content_maps_map_loaded();
/* CHARACTERS (docs/CONTENT.md, "Characters and fights"). A [[character]]'s Digimon binds when its row binds (a stock key
 * is its stock id); one with no slot is not placed (ERROR "map <key>: character <name> (<digimon>) not placed: no
 * slot", content.map.character_unbound), the rest of the screen binds. The section's SET_DIGIMON types are the cast:
 * serving the MAP writes each record's typeId from them (-1 for a record not placed), and content_maps_species adds
 * them to the Digimon sweep's references (strict) while the row stays bound. */
void content_maps_species(void (*add)(uint32_t, const char*, bool));
#ifdef DW_TEST_HOOKS
/* `content map unbind-character <key> <name>`: that character is never placed this session; a bound row's section is
 * written again now. " -> ..." or " refused: <why>". Emulation thread. */
std::string content_map_unbind_character_test(const std::string& key, const std::string& name);
/* `content map test-script <key> [<token>...]`: the pack screen's script is served as these bytes until cleared (no
 * tokens), assembled at each serve: a hex run as bytes, `flag:<name>` its pack flag's call id (u16), `item:<key>` the
 * item's value now (u8; a pack item bound then, as the compiler's resolver does). " ok", " cleared" or " refused". */
std::string content_map_test_script(const std::string& key, const std::string& tokens);
#endif
/* A bound pack screen's MAP (written as above) or TFS for this readFile path; false for any other path. */
bool content_maps_serve(uint32_t path_ptr, std::vector<uint8_t>* out);

int content_map_row(const std::string& key);       /* the row a pack screen is bound to, or -1 */
std::string content_map_key(int row);               /* the pack screen bound to a row, or "" */
const ContentEntry* content_map_entry(int row);     /* likewise its entry, or nullptr */
/* pickupItem's wrap (content_items.cpp): item value v taken from field cell (cx, cy). On a bound pack screen every once
 * [[pickup]] of that item on that cell gets its flag set (docs/CONTENT.md, "Chests and pickups"). Emulation thread. */
void content_map_picked_up(uint8_t v, int cx, int cy);
int content_map_bind(const std::string& key, std::string* why);  /* binds (or finds) a pack screen's row; -1 with *why */
std::string content_map_rows_text();                /* `content map rows`: "row <n> <key|free|reserved> refs <r>" */

/* Where a memory card made on a bound pack row puts the tamer: the folder's [save] (host row, the host's stock exit,
 * spawn), else its first [[entrance]]'s host at its `back`, exit 0 (a folder with neither is refused when it loads).
 * False for a row no pack screen holds. */
struct MapSaveSpot {
    int host_row = -1, exit = 0;
    int x = 0, y = 0, z = 0, facing = 0;
};
bool content_map_save_spot(int row, MapSaveSpot* out);
/* True when an entrance adds warp slot `slot` to stock row `host_row` (a slot the stock file leaves empty). */
bool content_map_entrance_slot(int host_row, int slot);
std::string content_map_stock_key(int row);        /* stock:map/<FILE> or <FILE>.<row> (the key rule); "" if empty */

/* dw_ws_sliver.c's TFS source: a bound pack row's screen.tfs (1, *size its bytes), 0 for any other row, -1 for a
 * bound row whose file cannot be copied (ERROR line, content.map.sliver_tfs_failed; the sliver then draws no edges and
 * reads nothing from the disc). Any thread. */
extern "C" int dw_content_map_tfs(int32_t row, uint8_t* buf, uint32_t cap, uint32_t* size);
