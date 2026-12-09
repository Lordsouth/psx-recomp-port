/* content_stock.h: stock keys from the game's names. */
#include "content_stock.h"
#include "content_record.h"  /* content_fnv */

#include <algorithm>
#include <map>
#include <set>

namespace {
std::vector<std::string> key_names(const char* const* names, size_t n) {
    std::vector<std::string> out;
    std::set<std::string> taken;
    for (size_t id = 0; id < n; ++id) {
        std::string s = names[id];
        for (char& c : s) {
            if (c >= 'A' && c <= 'Z') c = (char)(c - 'A' + 'a');
            if (!((c >= 'a' && c <= 'z') || (c >= '0' && c <= '9'))) c = '_';
        }
        if (s.empty() || taken.count(s)) s += "_" + std::to_string(id);
        taken.insert(s);
        out.push_back(s);
    }
    return out;
}

/* The layout and addresses of tools/dw_tables.py. */
constexpr uint32_t EXE_BASE = 0x80090000;    /* SLUS_010.32 file offset 0 (dw_tables.Disc.ex) */
constexpr uint32_t DIGIMON_DATA = 0x8012CEB4, DIGIMON_STRIDE = 52, N_DIGIMON = 180;
constexpr uint32_t MOVE_NAMES = 0x80126054, N_MOVES = 122;
constexpr uint32_t ORIGINAL_TYPES = 0x8012A84C;  /* i16[0xB1] (tools/dw_tables.py Disc.ot_at) */
constexpr uint32_t N_EFE_MOVES = 0x3A;  /* the stock regular moves 0x00-0x39 */
constexpr uint32_t ITEM_PARA = 0x801269DC, ITEM_STRIDE = 32, N_ITEMS = 128;  /* names first, NUL-terminated */
constexpr uint32_t MOVE_DATA = 0x8012623C;  /* Move[122], 16 B rows (include/dw/move.h) */
constexpr uint32_t MAP_ENTRIES = 0x801292D4, MAP_STRIDE = 16, MAP_NAME_MAX = 10;  /* GAME.md 3.1 */
constexpr uint32_t MMD_NAMES = 0x8011D19C;  /* char*[180], PTR_DIGIMON_FILE_NAMES (gen_content_core.py) */
constexpr uint32_t EVO_CHART_BOXES = 0x80124544, N_CHART_BOXES = 61;  /* 8-byte rows {i16 x, i16 y, ...} */

uint32_t u32(const std::string& b, size_t at) {
    uint32_t v = 0;
    for (int k = 3; k >= 0; --k) v = (v << 8) | (uint8_t)b[at + k];
    return v;
}

std::string upper(std::string s) {
    for (char& c : s)
        if (c >= 'a' && c <= 'z') c = (char)(c - 'a' + 'A');
    return s;
}

bool extent(ContentSectorReader read, void* ctx, uint32_t lba, uint32_t size, std::string* out) {
    if (size > (64u << 20)) return false;
    out->assign(((size_t)size + 2047) / 2048 * 2048, '\0');
    for (size_t i = 0; i * 2048 < out->size(); ++i)
        if (!read(ctx, lba + (uint32_t)i, &(*out)[i * 2048])) return false;
    out->resize(size);
    return true;
}
}  // namespace

std::vector<int16_t> content_efe_types(const uint8_t* b, size_t n) {
    const auto h = [&](size_t at) { return (int)(int16_t)(b[at] | b[at + 1] << 8); };
    std::set<int16_t> u;
    for (size_t p = 0x34; p + 8 < n; p += 2) {
        if (b[p] != 0x0C || !h(p + 4) || h(p + 6) != 0x000E) continue;
        std::vector<int> types;
        for (long q = 0x34 + h(p + 2); q >= 0 && q + 2 < (long)n && h(q) >= 0; q += 10) types.push_back(h(q));
        if (!types.empty() && *std::max_element(types.begin(), types.end()) <= 176) u.insert(types.begin(), types.end());
    }
    return std::vector<int16_t>(u.begin(), u.end());
}

int content_stock_original_type(const StockCatalog& st, int d) {
    if (d < 0 || (size_t)d >= st.original_types.size()) return -1;
    return st.original_types[d] < 0 ? d : st.original_types[d];
}

bool content_stock_effect_lists(const StockCatalog& st, int move, int16_t type) {
    return move >= 0 && (size_t)move < st.efe_types.size() &&
           std::binary_search(st.efe_types[move].begin(), st.efe_types[move].end(), type);
}

const std::vector<std::string>& content_stock_shops() {
    static const std::vector<std::string> shops = {"market_manager", "betamon", "item_shop", "secret_numemon",
                                                   "secret_mojyamon", "secret_mamemon", "secret_devimon"};
    return shops;
}

void content_stock_build(const char* const* digimon, size_t n_digimon, const char* const* moves, size_t n_moves,
                         const char* const* items, size_t n_items, const char* const* models, size_t n_models,
                         const char* const* map_files, size_t n_map_files, StockCatalog* out) {
    *out = {};
    out->digimon = key_names(digimon, n_digimon);
    out->moves = key_names(moves, n_moves);
    out->items = key_names(items, n_items);
    out->item_names.assign(items, items + n_items);
    out->models = key_names(models, n_models);
    for (const std::string& n : out->digimon)
        for (const char* type : {"digimon", "texture", "voice"}) out->keys.insert("stock:" + std::string(type) + "/" + n);
    for (const std::string& n : out->moves) out->keys.insert("stock:move/" + n);
    for (const std::string& n : out->items) out->keys.insert("stock:item/" + n);
    for (const std::string& n : out->models) out->keys.insert("stock:model/" + n);
    std::map<std::string, int> uses;
    for (size_t row = 0; row < n_map_files; ++row) ++uses[map_files[row]];
    for (size_t row = 0; row < n_map_files; ++row) {
        const std::string f = map_files[row];
        if (f.empty()) continue;
        const std::string name = f + (uses[f] > 1 ? "." + std::to_string(row) : "");
        out->maps.push_back(name);
        out->map_rows[name] = (int)row;
        out->keys.insert("stock:map/" + name);
    }
    out->shops = content_stock_shops();
    for (const std::string& n : out->shops) out->keys.insert("stock:shop/" + n);
}

int content_mmd_move_slots(const uint8_t* mmd, size_t size) {
    const auto word = [&](size_t at) {
        return (uint32_t)mmd[at] | (uint32_t)mmd[at + 1] << 8 | (uint32_t)mmd[at + 2] << 16 | (uint32_t)mmd[at + 3] << 24;
    };
    if (!mmd || size < 8) return -1;
    const uint32_t table = word(4);
    if (table % 4 || table >= size) return -1;
    size_t end = size;  /* where the lowest non-zero entry seen so far points */
    size_t at = table;
    for (; at + 4 <= end; at += 4) {
        const uint32_t e = word(at);
        if (e && e < end - table) {
            if (table + e <= at) return -1;  /* an entry pointing into the table */
            end = table + e;
        }
    }
    const int entries = (int)((at - table) / 4);
    return entries >= 0x2E ? entries - 0x2E : -1;
}

int content_anim_ends(const uint8_t* tbl, size_t n, uint32_t id, int bones) {
    const auto half = [&](size_t at) { return (uint32_t)tbl[at] | (uint32_t)tbl[at + 1] << 8; };
    if (!tbl || (size_t)id * 4 + 4 > n) return -1;
    /* every offset in size_t: an entry is a file's word, up to 0xFFFFFFFF, and must not wrap past n */
    const size_t e = half((size_t)id * 4) | (size_t)half((size_t)id * 4 + 2) << 16;
    if (!e || e + 2 > n) return -1;
    const uint32_t head = half(e), frames = head & 0x7FFF;  /* frameCount; bit 15: each bone has a scale too */
    size_t p = e + 2 * (1 + (size_t)std::max(0, bones - 1) * ((head & 0x8000) ? 9 : 6));
    bool endless = false, first = true;
    for (; p + 2 <= n;) {
        const uint32_t w = half(p), op = w & 0xF000;
        if (op == 0x1000) {  /* a loop's start: count in the low byte, 0xFF never counts down */
            endless = endless || (w & 0xFF) == 0xFF;
            p += 2;
            continue;
        }
        if (op > 0x4000) return -1;  /* tickAnimation's switch has no case: the instruction never advances */
        if ((w & 0xFFF) > frames) return 1;  /* never reached before frameCount ends the animation */
        /* The closing 0x0000: loopEndFrame 0 never meets animFrame (1 up to frameCount), so the animation ends there,
         * whatever follows (the next animation, padding, or the file's end) (anim.c:348-354). Not the first
         * instruction, which startAnimation's loopEndFrame 1 runs whatever its frame (anim.c:228-230, 302). */
        if (!w && !first) return 1;
        first = false;
        if (op == 0x2000) {
            if (endless) return 0;
            p += 4;
        } else if (op == 0x0000) {  /* a key frame: entries {instruction, divisor, one value per flag 0x4000 >> i} */
            for (p += 2; p + 2 <= n && (half(p) & 0x8000);) {
                size_t k = 0;
                for (uint32_t f = (half(p) >> 6) & 0x1FF; f; f &= f - 1) ++k;
                p += 4 + 2 * k;
            }
        } else {
            p += op == 0x3000 ? 8 : 4;  /* a texture move, a sound */
        }
    }
    return -1;
}

int content_mmd_object_count(const uint8_t* mmd, size_t size) {
    const auto word = [&](size_t at) {
        return (uint32_t)mmd[at] | (uint32_t)mmd[at + 1] << 8 | (uint32_t)mmd[at + 2] << 16 | (uint32_t)mmd[at + 3] << 24;
    };
    if (!mmd || size < 8) return -1;
    const uint32_t tmd = word(0);
    if (tmd % 4 || tmd > size || size - tmd < 12 || word(tmd) != 0x41) return -1;
    const uint32_t n = word(tmd + 8);
    return n <= (size - tmd - 12) / 28 ? (int)n : -1;
}

int content_iso_files(ContentSectorReader read, void* ctx, std::map<std::string, std::pair<uint32_t, uint32_t>>* out,
                      std::string* error) {
    std::string pvd;
    if (!extent(read, ctx, 16, 2048, &pvd) || pvd.compare(1, 5, "CD001") != 0) {
        *error = "not an ISO 9660 disc (no volume descriptor at sector 16)";
        return -1;
    }
    /* Every file by base name, iteratively, each directory once. */
    std::map<std::string, std::pair<uint32_t, uint32_t>>& files = *out;
    files.clear();
    std::vector<std::pair<uint32_t, uint32_t>> dirs = {{u32(pvd, 156 + 2), u32(pvd, 156 + 10)}};
    std::map<uint32_t, bool> seen;
    while (!dirs.empty() && seen.size() < 4096) {
        const auto [lba, size] = dirs.back();
        dirs.pop_back();
        std::string d;
        if (seen[lba] || !extent(read, ctx, lba, size, &d)) continue;
        seen[lba] = true;
        for (size_t i = 0; i + 33 < d.size();) {
            const uint8_t len = (uint8_t)d[i];
            if (!len) {  /* records never span sectors */
                i = (i / 2048 + 1) * 2048;
                continue;
            }
            const uint8_t name_len = (uint8_t)d[i + 32];
            if (i + 33 + name_len > d.size()) break;
            const std::string name = d.substr(i + 33, name_len);
            if (name != std::string(1, '\0') && name != "\x01") {
                if ((uint8_t)d[i + 25] & 2)
                    dirs.push_back({u32(d, i + 2), u32(d, i + 10)});
                else
                    files[upper(name.substr(0, name.find(';')))] = {u32(d, i + 2), u32(d, i + 10)};
            }
            i += len;
        }
    }
    return 0;
}

int content_stock_from_iso(ContentSectorReader read, void* ctx, StockCatalog* out, std::string* error) {
    std::map<std::string, std::pair<uint32_t, uint32_t>> files;
    if (content_iso_files(read, ctx, &files, error) != 0) return -1;
    std::string exe;
    const auto e = files.find("SLUS_010.32");
    if (e == files.end() || !extent(read, ctx, e->second.first, e->second.second, &exe) ||
        exe.size() < DIGIMON_DATA + N_DIGIMON * DIGIMON_STRIDE - EXE_BASE) {
        *error = "not Digimon World (USA): no SLUS_010.32 of the right size";
        return -1;
    }
    const auto cstr = [&](uint32_t addr, size_t max) {
        if (addr < EXE_BASE || addr - EXE_BASE >= exe.size()) return std::string();
        const size_t at = addr - EXE_BASE, n = std::min(max, exe.size() - at);
        const std::string s = exe.substr(at, n);
        return s.substr(0, s.find('\0'));
    };
    std::vector<std::string> digimon, moves, items, models, maps;
    std::vector<std::pair<uint32_t, uint32_t>> extents;
    for (uint32_t i = 0; i < N_DIGIMON; ++i) digimon.push_back(cstr(DIGIMON_DATA + i * DIGIMON_STRIDE, 20));
    for (uint32_t i = 0; i < N_MOVES; ++i) {
        const uint32_t at = MOVE_NAMES + i * 4 - EXE_BASE;
        const uint32_t p = at + 4 <= exe.size() ? u32(exe, at) : 0;
        moves.push_back(p >= EXE_BASE && p < 0x80200000 ? cstr(p, 64) : "");
    }
    for (uint32_t i = 0; i < N_ITEMS; ++i) items.push_back(cstr(ITEM_PARA + i * ITEM_STRIDE, ITEM_STRIDE));
    for (const auto& kv : files)
        if (kv.first.size() > 4 && kv.first.compare(kv.first.size() - 4, 4, ".MMD") == 0)
            models.push_back(kv.first.substr(0, kv.first.size() - 4)), extents.push_back(kv.second);  /* sorted */
    const bool have_maps = exe.size() >= MAP_ENTRIES + CONTENT_MAP_ROWS * MAP_STRIDE - EXE_BASE;
    for (uint32_t i = 0; i < CONTENT_MAP_ROWS; ++i)
        maps.push_back(have_maps ? cstr(MAP_ENTRIES + i * MAP_STRIDE, MAP_NAME_MAX) : "");
    const auto ptrs = [](const std::vector<std::string>& v) {
        std::vector<const char*> p;
        for (const std::string& s : v) p.push_back(s.c_str());
        return p;
    };
    const auto d = ptrs(digimon), m = ptrs(moves), t = ptrs(items), o = ptrs(models), mf = ptrs(maps);
    content_stock_build(d.data(), d.size(), m.data(), m.size(), t.data(), t.size(), o.data(), o.size(), mf.data(),
                        mf.size(), out);
    out->model_extents = extents;
    out->files = files;
    for (uint32_t i = 0; i < N_ITEMS; ++i)  /* the use gates (StockCatalog::item_gates): inside the size checked above */
        out->item_gates.push_back((uint8_t)exe[ITEM_PARA + i * ITEM_STRIDE + 0x1C - EXE_BASE]);
    for (uint32_t i = 0; i < N_ITEMS; ++i)  /* the prices (StockCatalog::item_prices), likewise */
        out->item_prices.push_back((int32_t)u32(exe, ITEM_PARA + i * ITEM_STRIDE + 0x14 - EXE_BASE));
    for (const std::string& f : maps) {  /* the entrance guard's hashes: a file's bytes as readFile delivers them */
        const auto m = files.find(f + ".MAP");
        std::string b;
        if (!f.empty() && !out->map_hashes.count(f) && m != files.end() &&
            extent(read, ctx, m->second.first, m->second.second, &b))
            out->map_hashes[f] = content_fnv((const uint8_t*)b.data(), b.size());
    }
    for (uint32_t i = 0; i < N_MOVES; ++i) {  /* the finisher rows' pristine copy (content_finisher.h) */
        const uint32_t at = MOVE_NAMES + i * 4 - EXE_BASE;
        out->move_names.push_back(at + 4 <= exe.size() ? u32(exe, at) : 0);
    }
    if (MOVE_DATA - EXE_BASE + N_MOVES * 16 <= exe.size())  /* else empty: content_finisher lends nothing */
        out->move_data.assign(exe.begin() + (MOVE_DATA - EXE_BASE),
                              exe.begin() + (MOVE_DATA - EXE_BASE) + N_MOVES * 16);
    for (uint32_t i = 0; i < N_DIGIMON; ++i) {
        const uint32_t at = MMD_NAMES + i * 4 - EXE_BASE;
        const std::string name = upper(at + 4 <= exe.size() ? cstr(u32(exe, at), 16) : "");
        const auto it = std::find(models.begin(), models.end(), name);
        out->digimon_model.push_back(name.empty() || it == models.end() ? -1 : (int)(it - models.begin()));
        const size_t mv = DIGIMON_DATA + i * DIGIMON_STRIDE + 35 - EXE_BASE;
        out->digimon_moves.emplace_back(exe.begin() + mv, exe.begin() + mv + 16);
        out->digimon_level.push_back((uint8_t)exe[DIGIMON_DATA + i * DIGIMON_STRIDE + 29 - EXE_BASE]);
        out->digimon_bones.push_back((int)u32(exe, DIGIMON_DATA + i * DIGIMON_STRIDE + 20 - EXE_BASE));
    }
    const auto efe = files.find("EFEDAT.EFE");  /* Disc.efe_lists, move by move */
    for (uint32_t mv = 0; efe != files.end() && mv < N_EFE_MOVES; ++mv) {
        std::string b;
        if (!extent(read, ctx, efe->second.first + mv * 10, 10 * 2048, &b)) { out->efe_types.clear(); break; }
        out->efe_types.push_back(content_efe_types((const uint8_t*)b.data(), b.size()));
    }
    for (uint32_t i = 0; i <= 0xB0; ++i) {  /* ORIGINAL_DIGIMON_TYPES, for the learner rule (content_moves.h) */
        const uint32_t at = ORIGINAL_TYPES + i * 2 - EXE_BASE;
        if (at + 2 > exe.size()) { out->original_types.clear(); break; }
        out->original_types.push_back((int16_t)((uint8_t)exe[at] | (uint8_t)exe[at + 1] << 8));
    }
    const auto i16 = [&](uint32_t addr) {
        return (int)(int16_t)((uint8_t)exe[addr - EXE_BASE] | (uint8_t)exe[addr + 1 - EXE_BASE] << 8);
    };
    for (uint32_t i = 0; i < N_CHART_BOXES; ++i)
        out->chart_boxes.push_back({i16(EVO_CHART_BOXES + i * 8), i16(EVO_CHART_BOXES + i * 8 + 2)});
    return 0;
}
