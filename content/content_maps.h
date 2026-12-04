/* Maps from files (docs/superpowers/specs/2026-12-04-maps-from-files-design.md). This part: entrances into stock
 * screens, added at run time.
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
    int host_row;                          /* the stock MAP_ENTRIES row the door is added to */
    int slot;                              /* the host's warp slot, 0-9; its cells become 110 + slot */
    std::vector<std::pair<int, int>> cells;  /* {row, column}, each 0-99 */
    int16_t back_x, back_y, back_z, back_facing;  /* the slot's spawn: where the tamer stands coming back */
    int target_row;                        /* the row the door leads to (resolved by the caller) */
    int target_exit;
    uint32_t host_hash;                    /* the host file's stock hash (content_maps_stock_hash) */
};

/* Replaces the list. */
void content_maps_set_entrances(std::vector<MapEntrance> e);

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
