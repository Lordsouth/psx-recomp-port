/* content_stock.h: stock keys from the game's names. */
#include "content_stock.h"

#include <algorithm>
#include <map>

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
constexpr uint32_t MOVE_DATA = 0x8012623C;  /* Move[122], 16 B rows (include/dw/move.h) */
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

void content_stock_build(const char* const* digimon, size_t n_digimon, const char* const* moves, size_t n_moves,
                         const char* const* models, size_t n_models, StockCatalog* out) {
    *out = {};
    out->digimon = key_names(digimon, n_digimon);
    out->moves = key_names(moves, n_moves);
    out->models = key_names(models, n_models);
    for (const std::string& n : out->digimon)
        for (const char* type : {"digimon", "texture", "voice"}) out->keys.insert("stock:" + std::string(type) + "/" + n);
    for (const std::string& n : out->moves) out->keys.insert("stock:move/" + n);
    for (const std::string& n : out->models) out->keys.insert("stock:model/" + n);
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
    std::vector<std::string> digimon, moves, models;
    std::vector<std::pair<uint32_t, uint32_t>> extents;
    for (uint32_t i = 0; i < N_DIGIMON; ++i) digimon.push_back(cstr(DIGIMON_DATA + i * DIGIMON_STRIDE, 20));
    for (uint32_t i = 0; i < N_MOVES; ++i) {
        const uint32_t at = MOVE_NAMES + i * 4 - EXE_BASE;
        const uint32_t p = at + 4 <= exe.size() ? u32(exe, at) : 0;
        moves.push_back(p >= EXE_BASE && p < 0x80200000 ? cstr(p, 64) : "");
    }
    for (const auto& kv : files)
        if (kv.first.size() > 4 && kv.first.compare(kv.first.size() - 4, 4, ".MMD") == 0)
            models.push_back(kv.first.substr(0, kv.first.size() - 4)), extents.push_back(kv.second);  /* sorted */
    const auto ptrs = [](const std::vector<std::string>& v) {
        std::vector<const char*> p;
        for (const std::string& s : v) p.push_back(s.c_str());
        return p;
    };
    const auto d = ptrs(digimon), m = ptrs(moves), o = ptrs(models);
    content_stock_build(d.data(), d.size(), m.data(), m.size(), o.data(), o.size(), out);
    out->model_extents = extents;
    out->files = files;
    for (const auto& [lba, size] : extents) {  /* the header's sector, then the two from the table's: a table holds at
                                                * most 0x2E + 16 entries, and the rest of the file is left zero */
        std::string head, table;
        int n = -1;
        if (size >= 8 && extent(read, ctx, lba, std::min(size, 2048u), &head)) {
            const uint32_t at = u32(head, 4) / 2048 * 2048;
            if (at < size && extent(read, ctx, lba + at / 2048, std::min(size - at, 4096u), &table)) {
                std::vector<uint8_t> b(size);
                std::copy(head.begin(), head.end(), b.begin());
                std::copy(table.begin(), table.end(), b.begin() + at);
                const int slots = content_mmd_move_slots(b.data(), b.size());
                n = slots < 0 ? -1 : slots + 0x2E;
            }
        }
        out->model_anims.push_back(n);
    }
    for (uint32_t i = 0; i < N_MOVES; ++i) {  /* the finisher rows' pristine copy (content_finisher.h) */
        const uint32_t at = MOVE_NAMES + i * 4 - EXE_BASE;
        out->move_names.push_back(at + 4 <= exe.size() ? u32(exe, at) : 0);
    }
    out->move_data.assign(exe.begin() + (MOVE_DATA - EXE_BASE), exe.begin() + (MOVE_DATA - EXE_BASE) + N_MOVES * 16);
    for (uint32_t i = 0; i < N_DIGIMON; ++i) {
        const uint32_t at = MMD_NAMES + i * 4 - EXE_BASE;
        const std::string name = upper(at + 4 <= exe.size() ? cstr(u32(exe, at), 16) : "");
        const auto it = std::find(models.begin(), models.end(), name);
        out->digimon_model.push_back(name.empty() || it == models.end() ? -1 : (int)(it - models.begin()));
        const size_t mv = DIGIMON_DATA + i * DIGIMON_STRIDE + 35 - EXE_BASE;
        out->digimon_moves.emplace_back(exe.begin() + mv, exe.begin() + mv + 16);
        out->digimon_level.push_back((uint8_t)exe[DIGIMON_DATA + i * DIGIMON_STRIDE + 29 - EXE_BASE]);
    }
    const auto i16 = [&](uint32_t addr) {
        return (int)(int16_t)((uint8_t)exe[addr - EXE_BASE] | (uint8_t)exe[addr + 1 - EXE_BASE] << 8);
    };
    for (uint32_t i = 0; i < N_CHART_BOXES; ++i)
        out->chart_boxes.push_back({i16(EVO_CHART_BOXES + i * 8), i16(EVO_CHART_BOXES + i * 8 + 2)});
    return 0;
}
