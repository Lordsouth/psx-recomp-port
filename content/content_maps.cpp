/* Entrances into stock screens at run time (content_maps.h; docs/GAME.md 3.2, 3.7, 3.9). */
#include "content_maps.h"
#include "content_record.h"  /* content_fnv */

#include "mod_plugins.h"

#include <cstdio>

namespace {

constexpr uint32_t MAP_ENTRIES = 0x801292D4u;      /* MapEntry[255], 16 B: filename[10], n8, n4, flags, ... */
constexpr uint32_t CURRENT_SCREEN_ID = 0x80134FFEu;  /* u16: op FB stores it, then calls loadMap(it) */
constexpr int ROWS = 255;
constexpr uint32_t WARPS_SIZE = 120, COLLISION_SIZE = 10000;  /* GAME.md 3.7, 3.9 */

std::vector<MapEntrance> g_entrances;

std::string file_of(int row) {
    std::string s;
    for (uint32_t i = 0; i < 10; ++i) {
        const char c = (char)psx_mod_read_byte(MAP_ENTRIES + (uint32_t)row * 16 + i);
        if (!c) break;
        s += c;
    }
    return s;
}

/* stock:map/<FILE>, or stock:map/<FILE>.<row> when several rows use the file (the key rule). */
std::string host_key(int row) {
    const std::string f = file_of(row);
    int uses = 0;
    for (int r = 0; r < ROWS; ++r) uses += file_of(r) == f;
    return "stock:map/" + f + (uses > 1 ? "." + std::to_string(row) : "");
}

std::string guest_str(uint32_t at, size_t max) {
    std::string s;
    for (size_t i = 0; i < max; ++i) {
        const char c = (char)psx_mod_read_byte(at + (uint32_t)i);
        if (!c) break;
        s += c;
    }
    return s;
}

int16_t half(uint32_t at) { return (int16_t)psx_mod_read_half(at); }

}  // namespace

void content_maps_set_entrances(std::vector<MapEntrance> e) { g_entrances = std::move(e); }

std::string content_maps_path(int row) {
    if (row < 0 || row >= ROWS) return "";
    const std::string f = file_of(row);
    return f.empty() ? "" : "\\MAP\\MAP" + std::to_string(row / 15 + 1) + "\\" + f + ".MAP";
}

bool content_maps_host_read(uint32_t path_ptr) {
    if (g_entrances.empty()) return false;
    const int row = psx_mod_read_half(CURRENT_SCREEN_ID);
    bool named = false;
    for (const MapEntrance& e : g_entrances) named |= e.host_row == row;
    return named && guest_str(path_ptr, 48) == content_maps_path(row);
}

bool content_maps_stock_hash(int row, uint32_t* out) {
    const std::string p = content_maps_path(row);
    uint32_t size = 0;
    if (p.empty() || !psx_mod_read_disc_file(p.c_str(), nullptr, 0, &size) || !size) return false;
    std::vector<uint8_t> b(size);
    if (!psx_mod_read_disc_file(p.c_str(), b.data(), size, &size)) return false;
    *out = content_fnv(b.data(), size);
    return true;
}

bool content_maps_patch_host(uint32_t path_ptr, uint32_t buffer, uint32_t size, std::string* log) {
    const int row = psx_mod_read_half(CURRENT_SCREEN_ID);
    if (guest_str(path_ptr, 48) != content_maps_path(row)) return false;
    std::vector<uint8_t> b(size);
    for (uint32_t i = 0; i < size; ++i) b[i] = psx_mod_read_byte(buffer + i);
    const uint32_t hash = content_fnv(b.data(), size);
    /* The offsets loadMap consumes (src/main/map.c:4039-4080): setup, n8 + n4 TIMs, objects if any TIM, entities,
     * collision. */
    const uint8_t n8 = psx_mod_read_byte(MAP_ENTRIES + (uint32_t)row * 16 + 10);
    const uint8_t n4 = psx_mod_read_byte(MAP_ENTRIES + (uint32_t)row * 16 + 11);
    const uint32_t at = 4u * (1u + n8 + n4 + (n8 || n4 ? 1u : 0u));
    const uint32_t ent = at + 8 <= size ? psx_mod_read_word(buffer + at) : ~0u;
    const uint32_t col = at + 8 <= size ? psx_mod_read_word(buffer + at + 4) : ~0u;
    const bool shaped = ent <= size && size - ent >= WARPS_SIZE && col <= size && size - col >= COLLISION_SIZE;
    const std::string host = host_key(row);
    bool changed = false;
    for (const MapEntrance& e : g_entrances) {
        if (e.host_row != row) continue;
        std::string why;
        char hx[64];
        if (hash != e.host_hash) {
            std::snprintf(hx, sizeof hx, "the file read hashes to %08x, not the stock %08x", hash, e.host_hash);
            why = hx;
        } else if (!shaped) {
            why = "its entity and collision blocks are not where the file's offsets say";
        } else if (e.slot < 0 || e.slot > 9) {
            why = "warp slot " + std::to_string(e.slot) + " is not 0-9";
        } else if (half(buffer + ent + 0x50 + (uint32_t)e.slot * 2) != -1) {
            why = "warp slot " + std::to_string(e.slot) + " is not empty (targetMap " +
                  std::to_string(half(buffer + ent + 0x50 + (uint32_t)e.slot * 2)) + ")";
        }
        for (const auto& [r, c] : e.cells)
            if (why.empty() && (r < 0 || r > 99 || c < 0 || c > 99))
                why = "cell [" + std::to_string(r) + ", " + std::to_string(c) + "] is outside 0-99";
        if (!why.empty()) {
            psx_mod_counter_add("content.map.entrance_refused", 1);
            *log += "entrance " + e.key + " -> " + host + ": not applied: " + why + "\n";
            continue;
        }
        /* MapWarps: six parallel i16[10] arrays (GAME.md 3.7). */
        const int16_t fields[6] = {e.back_x, e.back_y, e.back_z, e.back_facing, (int16_t)e.target_row,
                                   (int16_t)e.target_exit};
        for (uint32_t k = 0; k < 6; ++k)
            psx_mod_write_half(buffer + ent + k * 0x14 + (uint32_t)e.slot * 2, (uint16_t)fields[k]);
        for (const auto& [r, c] : e.cells)  /* warp cell 110 + slot (GAME.md 3.9; src/main/tamer.c:695) */
            psx_mod_write_byte(buffer + col + (uint32_t)(c + r * 100), (uint8_t)(110 + e.slot));
        psx_mod_counter_add("content.map.entrance_applied", 1);
        *log += "entrance " + e.key + " -> " + host + ": applied, slot " + std::to_string(e.slot) + " to row " +
                std::to_string(e.target_row) + " exit " + std::to_string(e.target_exit) + "\n";
        changed = true;
    }
    return changed;
}
