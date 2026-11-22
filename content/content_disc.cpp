/* content_stock_from_disc and content_stock_committed (content_stock.h): the stock names from the player's own disc
 * image, or from the committed USA list. Host only: the plugin does not link this file.
 * The layout is tools/extract_disc_file.py's (MODE2/2352: 24 header bytes, 2048 of data) and the addresses are
 * tools/dw_tables.py's. Nothing read here is kept beyond the key names. */
#include "content_stock.h"

#include "content_stock_names.inc"

#include <algorithm>
#include <cstdint>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <map>

namespace {
constexpr uint32_t EXE_BASE = 0x80090000;    /* SLUS_010.32 file offset 0 (dw_tables.Disc.ex) */
constexpr uint32_t DIGIMON_DATA = 0x8012CEB4, DIGIMON_STRIDE = 52, N_DIGIMON = 180;
constexpr uint32_t MOVE_NAMES = 0x80126054, N_MOVES = 122;

struct Image {
    std::ifstream f;
    bool sector(uint32_t lba, char* out) {
        f.seekg((std::streamoff)lba * 2352 + 24);
        return (bool)f.read(out, 2048);
    }
    bool extent(uint32_t lba, uint32_t size, std::string* out) {
        if (size > (64u << 20)) return false;
        out->assign(((size_t)size + 2047) / 2048 * 2048, '\0');
        for (size_t i = 0; i * 2048 < out->size(); ++i)
            if (!sector(lba + (uint32_t)i, &(*out)[i * 2048])) return false;
        out->resize(size);
        return true;
    }
};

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
}  // namespace

void content_stock_committed(StockCatalog* out) {
#define N(a) (sizeof(a) / sizeof((a)[0]))
    content_stock_build(STOCK_DIGIMON, N(STOCK_DIGIMON), STOCK_MOVES, N(STOCK_MOVES), STOCK_MODELS, N(STOCK_MODELS), out);
#undef N
}

int content_stock_from_disc(const char* bin_path, StockCatalog* out, std::string* error) {
    Image img;
    img.f.open(std::filesystem::u8path(bin_path), std::ios::binary);
    std::string pvd;
    if (!img.f || !img.extent(16, 2048, &pvd) || pvd.compare(1, 5, "CD001") != 0) {
        *error = std::string("cannot read ") + bin_path + " as a disc image (MODE2/2352 .bin)";
        return -1;
    }
    /* Every file by base name, iteratively, each directory once. */
    std::map<std::string, std::pair<uint32_t, uint32_t>> files;
    std::vector<std::pair<uint32_t, uint32_t>> dirs = {{u32(pvd, 156 + 2), u32(pvd, 156 + 10)}};
    std::map<uint32_t, bool> seen;
    while (!dirs.empty() && seen.size() < 4096) {
        const auto [lba, size] = dirs.back();
        dirs.pop_back();
        std::string d;
        if (seen[lba] || !img.extent(lba, size, &d)) continue;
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
    std::string exe;
    const auto e = files.find("SLUS_010.32");
    if (e == files.end() || !img.extent(e->second.first, e->second.second, &exe) ||
        exe.size() < DIGIMON_DATA + N_DIGIMON * DIGIMON_STRIDE - EXE_BASE) {
        *error = std::string(bin_path) + " is not Digimon World (USA): no SLUS_010.32 of the right size";
        return -1;
    }
    const auto cstr = [&](uint32_t addr, size_t max) {
        if (addr < EXE_BASE || addr - EXE_BASE >= exe.size()) return std::string();
        const size_t at = addr - EXE_BASE, n = std::min(max, exe.size() - at);
        const std::string s = exe.substr(at, n);
        return s.substr(0, s.find('\0'));
    };
    std::vector<std::string> digimon, moves, models;
    for (uint32_t i = 0; i < N_DIGIMON; ++i) digimon.push_back(cstr(DIGIMON_DATA + i * DIGIMON_STRIDE, 20));
    for (uint32_t i = 0; i < N_MOVES; ++i) {
        const uint32_t at = MOVE_NAMES + i * 4 - EXE_BASE;
        const uint32_t p = at + 4 <= exe.size() ? u32(exe, at) : 0;
        moves.push_back(p >= EXE_BASE && p < 0x80200000 ? cstr(p, 64) : "");
    }
    for (const auto& kv : files)
        if (kv.first.size() > 4 && kv.first.compare(kv.first.size() - 4, 4, ".MMD") == 0)
            models.push_back(kv.first.substr(0, kv.first.size() - 4));  /* map order: sorted */
    const auto ptrs = [](const std::vector<std::string>& v) {
        std::vector<const char*> p;
        for (const std::string& s : v) p.push_back(s.c_str());
        return p;
    };
    const auto d = ptrs(digimon), m = ptrs(moves), o = ptrs(models);
    content_stock_build(d.data(), d.size(), m.data(), m.size(), o.data(), o.size(), out);
    return 0;
}
