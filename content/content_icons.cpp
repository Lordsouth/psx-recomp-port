/* content_icons.h: the evolution chart's icons. */
#include "content_icons.h"

#include <algorithm>
#include <cctype>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <fstream>
#include <iterator>

namespace fs = std::filesystem;

namespace {
const std::string STOCK_TEXTURE = "stock:texture/";
constexpr uint32_t STD_REL_BASE = 0x80052AE0;  /* where STD_REL and VS_REL load (GAME.md 10.2) */
constexpr uint32_t STD_CLUT = 0x8007A49C, VS_CLUT = 0x8006FA28;  /* STD_/VS_DIGIMON_SPRITE_CLUT */
constexpr int ROSTER_MACHINEDRAMON = 114, VS_MACHINEDRAMON = 0x73;  /* the roster's 114 is loaded as 115 */
constexpr char CACHE_MAGIC[] = "DWCHARTICONS1\n";

uint32_t u16(const uint8_t* b, size_t n, size_t at) { return at + 2 <= n ? (uint32_t)(b[at] | b[at + 1] << 8) : 0u; }
uint32_t u32(const uint8_t* b, size_t n, size_t at) { return u16(b, n, at) | u16(b, n, at + 2) << 16; }
void put16(std::vector<uint8_t>& v, uint32_t x) { v.push_back((uint8_t)x), v.push_back((uint8_t)(x >> 8)); }
void put32(std::vector<uint8_t>& v, uint32_t x) { put16(v, x & 0xFFFF), put16(v, x >> 16); }

uint64_t fnv(uint64_t h, const std::vector<uint8_t>& b) {
    for (uint8_t c : b) h = (h ^ c) * 1099511628211ull;
    return h;
}

using Tim = ContentTim;

/* x < t.width, y < t.height (callers check): inside the image content_tim4 bounded within b. */
int nib(const std::vector<uint8_t>& b, const Tim& t, uint32_t x, uint32_t y) {
    return b[t.image + (size_t)y * (t.width / 2) + x / 2] >> (4 * (x & 1)) & 15;
}

/* Frame 0 (16x16 at u, v) of a sheet with CLUT row (VRAM) row_y; empty when the frame has no pixels. */
std::vector<uint8_t> cut(const std::vector<uint8_t>& b, const Tim& t, uint32_t u, uint32_t v, uint32_t row_y) {
    if (row_y < t.clut_y || row_y >= t.clut_y + t.clut_rows || u + 16 > t.width || v + 16 > t.height) return {};
    uint16_t clut[16];
    uint8_t px[256];
    bool any = false;
    for (int i = 0; i < 16; ++i) clut[i] = (uint16_t)u16(b.data(), b.size(), 20 + 32 * (row_y - t.clut_y) + 2 * i);
    for (uint32_t y = 0; y < 16; ++y)
        for (uint32_t x = 0; x < 16; ++x) any |= (px[y * 16 + x] = (uint8_t)nib(b, t, u + x, v + y)) != 0;
    return any ? content_icon_tim(clut, px) : std::vector<uint8_t>();
}

bool read_file(ContentSectorReader read, void* ctx, const StockCatalog& st, const char* name, std::vector<uint8_t>* out) {
    const auto it = st.files.find(name);
    if (it == st.files.end()) return false;
    out->assign(it->second.second, 0);
    char sector[2048];
    for (uint32_t done = 0; done < it->second.second; done += 2048) {
        if (!read(ctx, it->second.first + done / 2048, sector)) return false;
        std::memcpy(out->data() + done, sector, std::min<uint32_t>(2048, it->second.second - done));
    }
    return true;
}

std::map<int, std::vector<uint8_t>> read_cache(const fs::path& path) {
    std::map<int, std::vector<uint8_t>> out;
    std::ifstream in(path, std::ios::binary);
    const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    const size_t head = sizeof CACHE_MAGIC - 1, rec = 2 + CONTENT_ICON_TIM_SIZE;
    if (b.size() < head || std::memcmp(b.data(), CACHE_MAGIC, head) || (b.size() - head) % rec) return {};
    for (size_t at = head; at < b.size(); at += rec) {
        std::vector<uint8_t> tim(b.begin() + (long)at + 2, b.begin() + (long)(at + rec));
        if (!content_icon_problem(tim.data(), tim.size()).empty()) return {};
        out[(int)u16(b.data(), b.size(), at)] = std::move(tim);
    }
    return out;
}

void write_cache(const fs::path& path, const std::map<int, std::vector<uint8_t>>& art) {
    std::error_code ec;
    fs::create_directories(path.parent_path(), ec);
    fs::path tmp = path;
    tmp += ".tmp";
    {
        std::ofstream out(tmp, std::ios::binary | std::ios::trunc);
        out.write(CACHE_MAGIC, sizeof CACHE_MAGIC - 1);
        for (const auto& [s, tim] : art) {
            const uint8_t id[2] = {(uint8_t)s, (uint8_t)(s >> 8)};
            out.write((const char*)id, 2).write((const char*)tim.data(), (std::streamsize)tim.size());
        }
        if (!out.flush()) return (void)fs::remove(tmp, ec);
    }
    fs::rename(tmp, path, ec);
    if (ec) fs::remove(tmp, ec);
}

std::string name_of(const ContentRegistry& reg, const std::string& key) {
    if (const ContentEntry* e = content_find(&reg, key.c_str())) {
        const ContentFields f = content_fields(*e);
        if (const ContentValue* v = content_field(f, "name"); v && v->is_string()) return v->as_string().str;
    }
    return key.substr(key.find('/') + 1);
}
}  // namespace

bool content_tim4(const std::vector<uint8_t>& b, ContentTim* t) {
    const size_t n = b.size();
    if (n < 20 || u32(b.data(), n, 0) != 0x10 || u32(b.data(), n, 4) != 8) return false;
    const uint64_t cl = u32(b.data(), n, 8), rows = u16(b.data(), n, 18);
    if (u16(b.data(), n, 16) != 16 || rows < 1 || rows > CONTENT_TIM_MAX_H || cl != 12 + 32 * rows) return false;
    const uint64_t io = 8 + cl;  /* the image block's header: 12 bytes */
    if (io + 12 > n) return false;
    const uint64_t w = u16(b.data(), n, (size_t)io + 8), h = u16(b.data(), n, (size_t)io + 10);  /* halfwords, rows */
    if (w < 1 || w > CONTENT_TIM_MAX_W || h < 1 || h > CONTENT_TIM_MAX_H || io + 12 + 2 * w * h > n) return false;
    *t = {u16(b.data(), n, 12), u16(b.data(), n, 14), (uint32_t)rows, (uint32_t)(io + 12), (uint32_t)(4 * w),
          (uint32_t)h};
    return true;
}

std::vector<uint8_t> content_file_head(const fs::path& file, size_t max) {
    std::ifstream in(file, std::ios::binary);
    std::vector<uint8_t> head(max);
    in.read((char*)head.data(), (std::streamsize)head.size());
    head.resize(in ? head.size() : (size_t)std::max<std::streamsize>(0, in.gcount()));
    return head;
}

std::vector<uint8_t> content_icon_file_head(const fs::path& file) {
    return content_file_head(file, CONTENT_ICON_TIM_SIZE);
}

std::string content_tim4_problem(const uint8_t* b, size_t n, uint32_t w_px, uint32_t h_px) {
    const uint32_t bytes = w_px * h_px / 2;
    if (u32(b, n, 0) != 0x10) return "not a TIM file";
    if (u32(b, n, 4) != 8) return "not a 4-bit TIM with a CLUT";
    if (u32(b, n, 8) != 12 + 32 || u16(b, n, 16) != 16 || u16(b, n, 18) != 1) return "its CLUT is not one row of 16 colours";
    if (u32(b, n, 52) != 12 + bytes || u16(b, n, 60) != w_px / 4 || u16(b, n, 62) != h_px)
        return "its image is not " + std::to_string(w_px) + " x " + std::to_string(h_px) + " pixels";
    if (n < 64 + (size_t)bytes) return "the file ends inside its image";
    return "";
}

std::string content_icon_problem(const uint8_t* b, size_t n) {
    return content_tim4_problem(b, n, 16, 16);
}

std::vector<uint8_t> content_icon_tim(const uint16_t clut[16], const uint8_t px[256]) {
    std::vector<uint8_t> t;
    put32(t, 0x10), put32(t, 8), put32(t, 12 + 32), put16(t, 0), put16(t, 0), put16(t, 16), put16(t, 1);
    for (int i = 0; i < 16; ++i) put16(t, clut[i]);
    put32(t, 12 + 128), put16(t, 0), put16(t, 0), put16(t, 4), put16(t, 16);
    for (int i = 0; i < 256; i += 2) t.push_back((uint8_t)((px[i] & 15) | (px[i + 1] & 15) << 4));
    return t;
}

const uint8_t* content_glyph5x7(char c) {
    static const uint8_t G[36][7] = {
        {14, 17, 17, 31, 17, 17, 17}, {30, 17, 17, 30, 17, 17, 30}, {14, 17, 16, 16, 16, 17, 14},  /* A B C */
        {30, 17, 17, 17, 17, 17, 30}, {31, 16, 16, 30, 16, 16, 31}, {31, 16, 16, 30, 16, 16, 16},  /* D E F */
        {14, 17, 16, 23, 17, 17, 14}, {17, 17, 17, 31, 17, 17, 17}, {14, 4, 4, 4, 4, 4, 14},       /* G H I */
        {7, 2, 2, 2, 2, 18, 12},      {17, 18, 20, 24, 20, 18, 17}, {16, 16, 16, 16, 16, 16, 31},  /* J K L */
        {17, 27, 21, 21, 17, 17, 17}, {17, 17, 25, 21, 19, 17, 17}, {14, 17, 17, 17, 17, 17, 14},  /* M N O */
        {30, 17, 17, 30, 16, 16, 16}, {14, 17, 17, 17, 21, 18, 13}, {30, 17, 17, 30, 20, 18, 17},  /* P Q R */
        {15, 16, 16, 14, 1, 1, 30},   {31, 4, 4, 4, 4, 4, 4},       {17, 17, 17, 17, 17, 17, 14},  /* S T U */
        {17, 17, 17, 17, 17, 10, 4},  {17, 17, 17, 21, 21, 21, 10}, {17, 17, 10, 4, 10, 17, 17},   /* V W X */
        {17, 17, 10, 4, 4, 4, 4},     {31, 1, 2, 4, 8, 16, 31},                                    /* Y Z */
        {14, 17, 19, 21, 25, 17, 14}, {4, 12, 4, 4, 4, 4, 14},      {14, 17, 1, 2, 4, 8, 31},      /* 0 1 2 */
        {30, 1, 1, 14, 1, 1, 30},     {2, 6, 10, 18, 31, 2, 2},     {31, 16, 30, 1, 1, 17, 14},    /* 3 4 5 */
        {6, 8, 16, 30, 17, 17, 14},   {31, 1, 2, 4, 8, 8, 8},       {14, 17, 17, 14, 17, 17, 14},  /* 6 7 8 */
        {14, 17, 17, 15, 1, 2, 12},                                                                /* 9 */
    };
    if (c >= 'A' && c <= 'Z') return G[c - 'A'];
    if (c >= '0' && c <= '9') return G[26 + c - '0'];
    return nullptr;
}

std::vector<uint8_t> content_icon_placeholder(const std::string& name) {
    /* Words: runs of letters and digits, a capital after a small letter starting a new one ("MetalGreymon"). */
    std::vector<std::string> words;
    char prev = ' ';
    for (char c : name) {
        const bool alnum = (c >= 'A' && c <= 'Z') || (c >= 'a' && c <= 'z') || (c >= '0' && c <= '9');
        if (alnum && (words.empty() || !std::isalnum((unsigned char)prev) || (std::isupper((unsigned char)c) &&
                                                                              std::islower((unsigned char)prev))))
            words.emplace_back();
        if (alnum) words.back() += (char)std::toupper((unsigned char)c);
        prev = alnum ? c : ' ';
    }
    std::string ini = words.size() >= 2 ? std::string{words[0][0], words[1][0]} : words.empty() ? "" : words[0].substr(0, 2);
    uint64_t h = 14695981039346656037ull;
    for (char c : name) h = (h ^ (uint8_t)c) * 1099511628211ull;
    /* A dark tile (each channel 4-15 of 31) and a frame 10 lighter; white letters. Index 0 stays transparent. */
    const uint32_t r = 4 + (h & 0xFF) % 12, g = 4 + (h >> 8 & 0xFF) % 12, b = 4 + (h >> 16 & 0xFF) % 12;
    const uint16_t clut[16] = {0, (uint16_t)(r | g << 5 | b << 10),
                               (uint16_t)((r + 10) | (g + 10) << 5 | (b + 10) << 10), 0x7FFF};
    uint8_t px[256];
    for (int y = 0; y < 16; ++y)
        for (int x = 0; x < 16; ++x) px[y * 16 + x] = x == 0 || y == 0 || x == 15 || y == 15 ? 2 : 1;
    for (size_t i = 0, x0 = ini.size() == 2 ? 2 : 5; i < ini.size(); ++i, x0 += 6)
        if (const uint8_t* rows = content_glyph5x7(ini[i]))
            for (int y = 0; y < 7; ++y)
                for (int bit = 0; bit < 5; ++bit)
                    if (rows[y] >> (4 - bit) & 1) px[(4 + y) * 16 + x0 + bit] = 3;
    return content_icon_tim(clut, px);
}

std::map<int, std::vector<uint8_t>> content_disc_art(ContentSectorReader read, void* ctx, const StockCatalog& stock,
                                                     const std::string& cache_dir, std::string* note) {
    std::vector<uint8_t> std_tim, std_rel, vs_tim, vs_rel;
    if (!read_file(read, ctx, stock, "STDTIM.BIN", &std_tim) || !read_file(read, ctx, stock, "STD_REL.BIN", &std_rel) ||
        !read_file(read, ctx, stock, "16TAISEN.TIM", &vs_tim) || !read_file(read, ctx, stock, "VS_REL.BIN", &vs_rel)) {
        *note = "none: the disc's STDTIM.BIN, STD_REL.BIN, 16TAISEN.TIM or VS_REL.BIN cannot be read";
        return {};
    }
    uint64_t h = 14695981039346656037ull;
    for (const auto* b : {&std_tim, &std_rel, &vs_tim, &vs_rel}) h = fnv(h, *b);
    char name[40];
    std::snprintf(name, sizeof name, "chart-icons-%016llx.bin", (unsigned long long)h);
    const fs::path cache = cache_dir.empty() ? fs::path() : fs::u8path(cache_dir) / name;
    if (!cache.empty()) {
        std::map<int, std::vector<uint8_t>> got = read_cache(cache);
        if (!got.empty()) return *note = "cached", got;
    }
    std::map<int, std::vector<uint8_t>> art;
    Tim sheet[2], vs;
    const bool std_ok = content_tim4(std_tim, &sheet[0]);
    std::vector<uint8_t> second;
    if (std_ok)  /* the second sheet follows the first's image (both bounded by content_tim4) */
        second.assign(std_tim.begin() + (long)(sheet[0].image + (size_t)sheet[0].width / 2 * sheet[0].height),
                      std_tim.end());
    const bool std2_ok = std_ok && content_tim4(second, &sheet[1]);
    const auto rel = [&](const std::vector<uint8_t>& b, uint32_t addr) { /* the overlay's byte at addr, as loaded */
        return addr - STD_REL_BASE < b.size() ? b[addr - STD_REL_BASE] : 0xFFu;
    };
    for (int t = 1; std2_ok && t <= 112; ++t) {  /* STD_renderBracketDigimon (src/std/std_main.c:3356-3363), frame 0 */
        const int s = (t - 1) / 64, c = (t - 1) % 64;  /* (t - 1) / 64, not the code's t / 64: type 64 is on sheet 0 */
        const Tim& sh = sheet[s];
        if (sh.clut_x != 0x120u + 16u * (uint32_t)s) continue;
        std::vector<uint8_t> tim = cut(s ? second : std_tim, sh, (uint32_t)(c % 8) * 32, (uint32_t)(c / 8) * 32,
                                       0x1E0 + rel(std_rel, STD_CLUT + (uint32_t)t));
        if (!tim.empty()) art[t] = std::move(tim);
    }
    if (content_tim4(vs_tim, &vs) && vs.clut_x == 0x120) {  /* VS_renderFighterNamePlate (src/vs/vs_scene.c:1341-1350) */
        std::vector<uint8_t> tim = cut(vs_tim, vs, 0xE0, 0xE0, 0x1E0 + rel(vs_rel, VS_CLUT + VS_MACHINEDRAMON));
        if (!tim.empty()) art[ROSTER_MACHINEDRAMON] = std::move(tim);
    }
    if (!cache.empty() && !art.empty()) write_cache(cache, art);
    *note = art.empty() ? "none: the disc's portrait sheets hold no art" : "built";
    return art;
}

bool content_disc_art_expected(const StockCatalog& stock, int species) {
    const auto has = [&](const char* a, const char* b) { return stock.files.count(a) && stock.files.count(b); };
    return species >= 1 && species <= 112 ? has("STDTIM.BIN", "STD_REL.BIN")
           : species == ROSTER_MACHINEDRAMON ? has("16TAISEN.TIM", "VS_REL.BIN")
                                             : false;
}

bool content_icon_build(const ChartBox& b, const ContentIconSources& src, std::vector<uint8_t>* tim16) {
    const StockCatalog& st = src.reg->stock;
    switch (b.icon) {
    case ChartIcon::Stock:
        return false;
    case ChartIcon::File: {
        /* the file of the entry's chart.icon in its pack's own folder, a generated pack's included */
        const ContentEntry* e = content_find(src.reg, b.key.c_str());
        const ContentValue* icon = e ? content_field(content_fields(*e), "chart.icon") : nullptr;
        const fs::path file = icon && icon->is_string()
                                  ? fs::u8path(content_asset_folder(*src.reg, *e, "chart.icon")) /
                                        fs::u8path(icon->as_string().str)
                                  : fs::u8path(src.packs_dir) / fs::u8path(b.icon_ref);
        std::vector<uint8_t> head = content_icon_file_head(file);
        if (content_icon_problem(head.data(), head.size()).empty()) return *tim16 = std::move(head), true;
        break;
    }
    case ChartIcon::DiscArt: {
        const auto it = std::find(st.digimon.begin(), st.digimon.end(), b.icon_ref.substr(STOCK_TEXTURE.size()));
        if (src.disc_art) {
            const auto art = src.disc_art->find((int)(it - st.digimon.begin()));
            if (art != src.disc_art->end()) return *tim16 = art->second, true;
        }
        break;
    }
    case ChartIcon::Placeholder:
        break;
    }
    *tim16 = content_icon_placeholder(name_of(*src.reg, b.key));
    return true;
}
