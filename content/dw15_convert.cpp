/* dw15_convert.h: the 1.5 Digimon as pack dw15. Addresses are 1.5's RAM after its entry stub ran (RELOCATED,
 * tools/dw15_image.py RELOCATED) unless marked stock; the recon is .superpowers/sdd/2026-11-26-part3-recon. 1.5's data
 * files are read through 1.5's own file table, never the ISO directory, whose ALLTIM/VBALL/VLALL entries are stale
 * stock copies. A value the rules below do not fix is an error naming the species id, never a default. */
#include "dw15_convert.h"

#include "content_icons.h"
#include "content_registry.h"
#include "content_schema.h"
#include "content_stock.h"
#include "content_text.h"
#include "psx_sha256.h"

#include <algorithm>
#include <cctype>
#include <cstring>
#include <fstream>
#include <map>
#include <stdexcept>
#include <vector>

namespace fs = std::filesystem;

namespace {
/* The 1.5 image */
constexpr uint32_t EXE_LBA = 170423, EXE_SIZE = 759808;  /* SYSTEM.CNF's BOOT file */
constexpr uint32_t RELOCATED[3][3] = {{0x80135100, 0x801F0000, 40960},  /* the entry stub's copies: src, dst, n */
                                      {0x8013F100, 0x801FA000, 12032},
                                      {0x80142000, 0x80089000, 30720}};
constexpr uint32_t FILE_TABLE = 0x801F1000, FILE_TABLE_MAX = 4096;  /* {u32 lba, u32 size, char* path}, ended by 0, 0 */
constexpr uint32_t STOCK_DISC_END = 162318;                         /* a file below this LBA is the stock disc's */
constexpr uint32_t DIGIMON_DATA = 0x801F4300, DD_ROW = 0x34;        /* [type], dw_content.cpp's row offsets */
constexpr uint32_t SKELETONS = 0x801209D4;                          /* SkeletonBone* [type]: {s8 object, s8 parent} */
constexpr uint32_t MMD_NAMES = 0x80120FD4;                          /* char* [type] */
constexpr uint32_t ORIGINAL_TYPES = 0x801225A0;                     /* i16 [type] */
constexpr uint32_t MOVE_DATA = 0x8012ABEC, MOVE_ROW = 16;           /* [move] */
constexpr uint32_t VBALL = 0x8011D19C, VLALL = 0x801F924C;          /* u8 [type] */
constexpr uint32_t REWRITTEN = 114, REWRITTEN_VLALL = 16;          /* 1.5 rewrites 114; its VLALL chunk is fixed */
constexpr uint32_t RAISE = 0x801FA01C, RAISE_ROW = 28;              /* RaiseData [type] */
constexpr uint32_t ITEM_TAKE = 0x801FCA40;                          /* i8 [type - 1] */
constexpr uint32_t TRAINING = 0x8012ED14, TRN2 = 0x8012F014;        /* {u8 anim, u8 hit frame} [type] */
constexpr uint32_t EVO_REQ = 0x80089020, REQ_ROW = 0x1C;            /* EvoRequirements [type] */
constexpr uint32_t EVO_GAINS = 0x8008BA20, GAINS_ROW = 14;          /* EvoStatsGains [type]; type 114 reads row 3 */
constexpr uint32_t REWRITTEN_GAINS_ROW = 3;                         /* 1.5 reads type 114's gains at row 3 */
constexpr uint32_t EVO_PATHS = 0x8008CF20, PATH_ROW = 0x18;         /* [type - 1]: i16 from[5] +0, i16 into[7] +10 */
constexpr uint32_t STARTERS = 0x801F9F60, N_STARTERS = 4;           /* {u16 species, u8 move, u8 anim} */
constexpr uint32_t ALLTIM_ROW = 9;                                  /* sectors per ALLTIM row, at [type * 9] */
constexpr uint32_t REMAP = 0x801F07E0;  /* u16 [type - 180], 0 none: finisher move b9-15, two-hit b8, slot b0-7 */
constexpr uint32_t EFE_FIRST = 178, EFE_ID = 0x1B2, EFE_SECTORS = 10;  /* a slot's EFEDAT record and its header id */
constexpr uint32_t SLEEP_STUB = 0x801F9F80, SLEEP_STUB_MAX = 64;    /* li t1, <type> ... li a1, <anim> pairs, then j */
constexpr uint32_t EGG_OVERLAY_LBA = 170406, EGG_OVERLAY_SECTORS = 17;  /* 1.5's egg scene, loaded where DOOA loads */
constexpr uint32_t GUIDE_SPECIES = 240;  /* 1.5's evolution guide, Renamon (model RNPC), in Jijimon's house */
constexpr uint32_t EGG_MAX = 19, EGG_ROW = 8;  /* its box takes 1-19 eggs: {u16 baby, u8 shape, u8 texture, rgb, pad} */
constexpr uint32_t ITEM_PARA = 0x801269DC, ITEM_ROW = 32, GEM = 127;  /* Item [128], the name first; stock's address */
/* The stock image */
constexpr uint32_t STOCK_MOVE_DATA = 0x8012623C;                    /* [move] */
constexpr uint32_t STOCK_VBALL = 0x80127F40, STOCK_VLALL = 0x80127EFC;  /* u8 [type]; VLALL for 1-65, else 15 */
constexpr uint32_t DEFAULT_VLALL = 15;
constexpr uint32_t STOCK_ITEM_CLUT = 0x80127BDC;                       /* u8 [item]: its ITEM.TIM CLUT row */
constexpr uint32_t AGUMON = 3;
constexpr uint32_t VBALL_SECTORS = 7, VLALL_SECTORS = 15;               /* a chunk of each bank (1.5's strides too) */
constexpr uint32_t OWN_VOICES = 24;                                     /* species whose pair is no stock one's */

constexpr uint32_t RAM_BASE = 0x80000000, RAM_SIZE = 0x200000;
constexpr const char* LEVELS[] = {"fresh", "in_training", "rookie", "champion", "ultimate"};
constexpr const char* ATTRS[] = {"data", "vaccine", "virus"};
constexpr const char* SPECIALS[] = {"fire", "battle", "air", "earth", "ice", "mech", "filth"};
constexpr const char* REQ_FIELDS[13] = {"previous_form", "hp", "mp", "off", "def", "speed", "brains", "care_mistakes",
                                        "weight", "discipline", "happiness", "battles", "techs"};

/* Every error is thrown as this and caught in dw15_convert. */
struct Fail : std::runtime_error {
    using std::runtime_error::runtime_error;
};
Fail fail(uint32_t id, const std::string& why) { return Fail("species " + std::to_string(id) + ": " + why); }

/* One image's sectors. The first failed read is kept in *err (the library calls through it may go on). */
struct Image {
    const Dw15Read& read;
    const char* label;
    std::string err;
    bool sector(uint32_t lba, uint8_t* out) {
        uint8_t raw[2352];
        if (!read || !read(lba, raw)) {
            if (err.empty()) err = "cannot read " + std::string(label) + " sector " + std::to_string(lba);
            return false;
        }
        std::memcpy(out, raw + 24, 2048);  /* MODE2/2352: 24 header bytes, 2048 of data */
        return true;
    }
    std::vector<uint8_t> extent(uint32_t lba, uint32_t size) {
        std::vector<uint8_t> b(((size_t)size + 2047) / 2048 * 2048);
        for (size_t i = 0; i * 2048 < b.size(); ++i)
            if (!sector(lba + (uint32_t)i, &b[i * 2048])) throw Fail(err);
        b.resize(size);
        return b;
    }
    void check() const {
        if (!err.empty()) throw Fail(err);
    }
};
bool user_sector(void* ctx, uint32_t lba, char* out) { return static_cast<Image*>(ctx)->sector(lba, (uint8_t*)out); }

/* A PS-EXE as loaded: its text at t_addr, zero elsewhere. */
struct Ram {
    std::vector<uint8_t> m = std::vector<uint8_t>(RAM_SIZE);
    explicit Ram(const std::vector<uint8_t>& exe) {
        if (exe.size() < 0x800) throw Fail("the executable has no PS-EXE header");
        const uint32_t t_addr = word(exe.data() + 0x18), t_size = word(exe.data() + 0x1C);
        if (t_size > exe.size() - 0x800 || (t_addr & 0x1FFFFFFF) + (uint64_t)t_size > RAM_SIZE)
            throw Fail("the executable's text does not fit guest RAM");
        std::memcpy(&m[t_addr & 0x1FFFFFFF], exe.data() + 0x800, t_size);
    }
    static uint32_t word(const uint8_t* p) { return p[0] | p[1] << 8 | p[2] << 16 | (uint32_t)p[3] << 24; }
    const uint8_t* at(uint32_t a, uint32_t n) const {
        const uint32_t o = a & 0x1FFFFFFF;  /* KUSEG/KSEG0/KSEG1 alias the RAM */
        if ((uint64_t)o + n > RAM_SIZE) throw Fail("address " + std::to_string(a) + " is outside guest RAM");
        return &m[o];
    }
    uint8_t u8(uint32_t a) const { return *at(a, 1); }
    int8_t s8(uint32_t a) const { return (int8_t)u8(a); }
    int16_t i16(uint32_t a) const { return (int16_t)(at(a, 2)[0] | at(a, 2)[1] << 8); }
    uint32_t u32(uint32_t a) const { return word(at(a, 4)); }
    std::vector<uint8_t> bytes(uint32_t a, uint32_t n) const { return {at(a, n), at(a, n) + n}; }
    std::string cstr(uint32_t a, uint32_t max) const {
        std::string s;
        for (uint32_t i = 0; i < max && u8(a + i); ++i) s += (char)u8(a + i);
        return s;
    }
};

std::string upper(std::string s) {
    for (char& c : s) c = (char)std::toupper((unsigned char)c);
    return s;
}
std::string lower(std::string s) {
    for (char& c : s) c = (char)std::tolower((unsigned char)c);
    return s;
}
std::string quote(const std::string& s) { return "\"" + s + "\""; }
std::string list(const std::vector<std::string>& v) {
    std::string s = "[";
    for (size_t i = 0; i < v.size(); ++i) s += (i ? ", " : "") + v[i];
    return s + "]";
}

/* The schema's field at a dotted name ("raise.poop_timer"): its range bounds every number written. */
long long in_range(uint32_t id, const std::string& name, long long v) {
    const ContentType* t = content_type("digimon");
    const ContentField* fields = t->fields;
    size_t n = t->n;
    const ContentField* f = nullptr;
    for (size_t at = 0; at <= name.size();) {
        const size_t dot = std::min(name.find('.', at), name.size());
        const std::string part = name.substr(at, dot - at);
        f = nullptr;
        for (size_t i = 0; i < n; ++i)
            if (part == fields[i].name) f = &fields[i];
        if (!f) throw fail(id, name + ": no such schema field");
        fields = f->fields, n = f->n_fields;
        at = dot + 1;
    }
    if (v < f->min || v > f->max)
        throw fail(id, name + ": " + std::to_string(v) + " is out of range " + std::to_string(f->min) + ".." +
                           std::to_string(f->max));
    return v;
}

/* A TIM's bytes: the header, its CLUT block when flagged, and the image block. 0 when they pass max. */
size_t tim_length(const std::vector<uint8_t>& b) {
    if (b.size() < 12) return 0;
    size_t at = 8;
    if (Ram::word(&b[4]) & 8) at += Ram::word(&b[8]);
    if (at + 4 > b.size()) return 0;
    const size_t n = at + (size_t)Ram::word(&b[at]);
    return n <= b.size() ? n : 0;
}

std::string hex(const uint8_t* h, size_t n) {
    static const char* d = "0123456789abcdef";
    std::string s;
    for (size_t i = 0; i < n; ++i) s += d[h[i] >> 4], s += d[h[i] & 15];
    return s;
}
std::string sha256_hex(const std::vector<uint8_t>& b) {
    uint8_t h[32];
    psx_sha256_compute(b.data(), b.size(), h);
    return hex(h, 32);
}
bool file_sha256(const fs::path& p, std::string* out) {
    std::ifstream in(p, std::ios::binary);
    if (!in) return false;
    psx_sha256_ctx c;
    psx_sha256_init(&c);
    std::vector<char> buf(1 << 16);
    while (in.read(buf.data(), (std::streamsize)buf.size()) || in.gcount())
        psx_sha256_update(&c, (const uint8_t*)buf.data(), (size_t)in.gcount());
    if (in.bad()) return false;
    uint8_t h[32];
    psx_sha256_final(&c, h);
    *out = hex(h, 32);
    return true;
}

/* The species converted: 114 (a row 1.5 rewrites) and 1.5's new ids 180-216, 220-222 and 240 (not 217-219 or 300). */
std::vector<uint32_t> species() {
    std::vector<uint32_t> v = {REWRITTEN};
    for (uint32_t t = 180; t <= 216; ++t) v.push_back(t);
    for (uint32_t t : {220u, 221u, 222u, 240u}) v.push_back(t);
    return v;
}

struct Inputs {
    Ram dw15, stock;
    StockCatalog st;
    std::map<std::string, std::pair<uint32_t, uint32_t>> files;  /* 1.5's file table by upper-case base name */
};

struct Converter {
    const Inputs& in;
    Image& img;
    std::map<uint32_t, std::string> keys;  /* converted id -> key */
    std::map<uint32_t, uint32_t> sleep;    /* converted id -> the animation 1.5's sleep stub plays in place of 11 */
    std::map<uint32_t, uint32_t> eggs;     /* converted id -> its egg shape (1.5's egg table) */
    std::map<uint32_t, uint32_t> egg_tex;  /* converted id -> its egg texture, 4 or more (1.5's egg table) */
    std::vector<uint8_t> tama;             /* 1.5's TAMA.TIM, read when an egg has a texture of its own */

    /* 1.5's TAMA.TIM (GAME.md 8.8): a 4-bit TIM, CLUT 32 x 16 (rows of two 16-colour palettes), image 64 x 144
     * halfwords. Texture t >= 4 (i = t - 4) is CLUT row i's second palette; its icon is a 28 x 32 picture at
     * u 28 (i mod 9), v 80 (112 past 8), as 1.5's egg box draws it. */
    void read_tama() {
        const auto f = in.files.find("TAMA.TIM");
        if (f == in.files.end()) throw Fail("the 1.5 image has no TAMA.TIM");
        tama = img.extent(f->second.first, f->second.second);
        const auto u16 = [&](size_t o) { return o + 2 <= tama.size() ? (uint32_t)(tama[o] | tama[o + 1] << 8) : 0u; };
        const auto u32 = [&](size_t o) { return u16(o) | u16(o + 2) << 16; };
        if (u32(0) != 0x10 || u32(4) != 8 || u32(8) != 12 + 32 * 2 * 16 || u16(16) != 32 || u16(18) != 16 ||
            u32(1044) != 12 + 128 * 144 || u16(1052) != 64 || u16(1054) != 144 || tama.size() < 1056 + 128 * 144)
            throw Fail("1.5's TAMA.TIM is not a 4-bit TIM with a 32 x 16 CLUT and a 64 x 144 image");
    }

    /* An egg texture's or icon's TIM (content_icons.h): texture t's palette and a w x h px picture of 1.5's art at
     * (u, v), placed `pad` px in from the left of a w + 2 pad wide image. */
    std::vector<uint8_t> egg_tim(uint32_t t, uint32_t u, uint32_t v, uint32_t w, uint32_t h, uint32_t pad) const {
        const uint32_t i = t - 4, out_w = w + 2 * pad;
        std::vector<uint8_t> b;
        const auto put16 = [&](uint32_t x) { b.push_back((uint8_t)x), b.push_back((uint8_t)(x >> 8)); };
        const auto put32 = [&](uint32_t x) { put16(x & 0xFFFF), put16(x >> 16); };
        put32(0x10), put32(8), put32(12 + 32), put16(0), put16(0), put16(16), put16(1);
        b.insert(b.end(), tama.begin() + 20 + 64 * i + 32, tama.begin() + 20 + 64 * i + 64);  /* colours 16-31 */
        put32(12 + out_w * h / 2), put16(0), put16(0), put16(out_w / 4), put16(h);
        for (uint32_t y = 0; y < h; ++y) {
            b.insert(b.end(), pad / 2, 0);
            const size_t row = 1056 + 128 * (size_t)(v + y) + u / 2;
            b.insert(b.end(), tama.begin() + row, tama.begin() + row + w / 2);
            b.insert(b.end(), pad / 2, 0);
        }
        return b;
    }

    /* 1.5's egg table (GAME.md 8.8), found in its egg overlay by its checks: a u16 count of 1-19, a u16, then the
     * entries, the first four the stock babies 1, 15, 29, 43. Every other entry must be a converted species. */
    void read_eggs() {
        const std::vector<uint8_t> b = img.extent(EGG_OVERLAY_LBA, EGG_OVERLAY_SECTORS * 2048);
        const auto u16 = [&](size_t o) { return (uint32_t)(b[o] | b[o + 1] << 8); };
        for (size_t o = 0; o + 4 + EGG_ROW * EGG_MAX <= b.size(); o += 2) {
            const uint32_t n = u16(o);
            if (n < 4 || n > EGG_MAX || u16(o + 4) != 1 || u16(o + 4 + EGG_ROW) != 15 || u16(o + 4 + 2 * EGG_ROW) != 29 ||
                u16(o + 4 + 3 * EGG_ROW) != 43)
                continue;
            for (uint32_t k = 4; k < n; ++k) {
                const uint32_t t = u16(o + 4 + EGG_ROW * k), shape = b[o + 4 + EGG_ROW * k + 2];
                if (!keys.count(t)) throw Fail("1.5's egg table names type " + std::to_string(t) + ", not converted");
                if (shape > 3) throw fail(t, "its egg shape " + std::to_string(shape) + " is not 0-3");
                eggs[t] = shape;
                const uint32_t tex = b[o + 4 + EGG_ROW * k + 3];
                if (tex >= 4 && tex - 4 >= 16) throw fail(t, "its egg texture " + std::to_string(tex) + " is past TAMA.TIM");
                if (tex >= 4) egg_tex[t] = tex;
            }
            return;
        }
        throw Fail("1.5's egg table was not found in its egg overlay");
    }

    /* 1.5's sleep stub (GAME.md 11.2): each li t1, <type> it compares is followed by the li a1, <anim> it forces. */
    void read_sleep() {
        int64_t type = -1;
        for (uint32_t i = 0;; ++i) {
            if (i == SLEEP_STUB_MAX) throw Fail("1.5's sleep stub has no jump to startAnimation");
            const uint32_t w = in.dw15.u32(SLEEP_STUB + 4 * i);
            if (w >> 26 == 2) return;
            if (w >> 16 == 0x2409) type = w & 0xFFFF;
            if (w >> 16 != 0x2405) continue;
            if (type < 0 || !keys.count((uint32_t)type))
                throw Fail("1.5's sleep stub forces an animation for type " + std::to_string(type) + ", not converted");
            sleep[(uint32_t)type] = w & 0xFFFF;
        }
    }

    /* A species id as a key: a converted one's dw15 key, a stock one's stock key, or "" (dropped). */
    std::string ref(int id) const {
        const auto k = keys.find((uint32_t)id);
        if (id >= 0 && k != keys.end()) return quote("dw15:digimon/" + k->second);
        if (id >= 0 && (size_t)id < in.st.digimon.size()) return quote("stock:digimon/" + in.st.digimon[id]);
        return "";
    }

    /* The key: the name lower-cased with every non-alphanumeric removed; a clash among the converted gives the higher
     * id "_<id>". The name must be printable ASCII the TOML string holds as is. */
    void make_keys() {
        for (uint32_t t : species()) {
            const std::string name = in.dw15.cstr(DIGIMON_DATA + t * DD_ROW, 20);
            std::string key;
            for (char c : name) {
                if (c < 0x20 || c > 0x7E || c == '"' || c == '\\')
                    throw fail(t, "its name is not printable ASCII a TOML string holds as is");
                if (std::isalnum((unsigned char)c)) key += (char)std::tolower((unsigned char)c);
            }
            if (key.empty()) throw fail(t, "its name has no letter or digit to make a key of");
            for (const auto& [id, k] : keys)
                if (k == key) key += "_" + std::to_string(t);
            keys[t] = key;
        }
    }

    /* digimon/<key>/: digimon.toml, texture.tim and, for its own model, model.mmd. */
    void convert(uint32_t t, std::map<std::string, std::vector<uint8_t>>* files) const {
        const Ram& r = in.dw15;
        const uint32_t row = DIGIMON_DATA + t * DD_ROW;
        const std::string dir = "digimon/" + keys.at(t) + "/";
        std::string s = "format = 1\n";
        const auto kv = [&](const std::string& k, const std::string& v) { s += k + " = " + v + "\n"; };
        const auto num = [&](const std::string& k, long long v) {
            kv(k.substr(k.rfind('.') + 1), std::to_string(in_range(t, k, v)));
        };

        kv("name", quote(r.cstr(row, 20)));
        const uint8_t level = r.u8(row + 29), attr = r.u8(row + 28);
        if (level < 1 || level > 5) throw fail(t, "level " + std::to_string(level) + " is not 1 to 5");
        if (attr < 1 || attr > 3) throw fail(t, "type " + std::to_string(attr) + " is not 1 to 3");
        kv("level", quote(LEVELS[level - 1]));
        kv("type", quote(ATTRS[attr - 1]));
        /* Packed from the first: the schema cannot express a hole in special[3] yet (parked for Part 4). */
        std::vector<std::string> sp;
        for (uint32_t i = 0; i < 3; ++i) {
            const uint8_t x = r.u8(row + 30 + i);
            if (x == 0xFF) continue;
            if (x > 6) throw fail(t, "special " + std::to_string(x) + " is not 0 to 6");
            sp.push_back(quote(SPECIALS[x]));
        }
        if (sp.empty()) throw fail(t, "it has no special");
        kv("special", list(sp));
        num("radius", r.i16(row + 24));
        num("height", r.i16(row + 26));
        const uint32_t raise = RAISE + t * RAISE_ROW;
        num("weight", r.u8(raise + 21));
        num("drop_item", r.u8(row + 33));
        num("drop_chance", r.u8(row + 34));
        const int ot = r.i16(ORIGINAL_TYPES + 2 * t);
        if (ot < 0 || (size_t)ot >= in.st.digimon.size())
            throw fail(t, "its original type " + std::to_string(ot) + " is not a stock Digimon");
        const auto [listed, fin] = moves(t, row, ot, kv);
        const uint16_t remap = t >= 180 ? (uint16_t)r.i16(REMAP + 2 * (t - 180)) : 0;
        if (!remap && fin >= 0) kv("finisher", std::to_string(in_range(t, "finisher", fin)));

        /* The model: a file the stock disc holds is its stock model; else the file, with its skeleton. */
        std::vector<uint8_t> own;
        const std::string mmd = upper(r.cstr(r.u32(MMD_NAMES + 4 * t), 16));
        const auto f = in.files.find(mmd + ".MMD");
        if (mmd.empty() || f == in.files.end()) throw fail(t, "its MMD '" + mmd + "' is not in the file table");
        if (f->second.first < STOCK_DISC_END) {
            const auto& m = in.st.models;
            if (std::find(m.begin(), m.end(), lower(mmd)) == m.end())
                throw fail(t, "its MMD '" + mmd + "' is on the stock disc but not a stock model");
            kv("model", quote("stock:model/" + lower(mmd)));
        } else {
            if (f->second.second > CONTENT_MODEL_MAX) throw fail(t, "its MMD is larger than the partner buffer");
            own = img.extent(f->second.first, f->second.second);
            (*files)[dir + "model.mmd"] = own;
            kv("model", quote("model.mmd"));
            kv("skeleton", skeleton(t, row, own));
        }
        kv("effect_type", quote("stock:digimon/" + in.st.digimon[ot]));
        (*files)[dir + "texture.tim"] = texture(t);
        kv("texture", quote("texture.tim"));
        const std::string v = voice(t);
        if (!v.empty()) kv("voice", quote(v));
        if (sleep.count(t)) num("sleep_anim", sleep.at(t));
        if (t == GUIDE_SPECIES) kv("guide", "true");  /* 1.5's Renamon in Jijimon's house (Part 5) */
        if (eggs.count(t)) {
            s += "\n[egg]\nshape = " + std::to_string(eggs.at(t)) + "\n";
            if (egg_tex.count(t)) {  /* the art all shapes share (u 0-95, v 0-79), and the icon 1.5 draws */
                const uint32_t tex = egg_tex.at(t), i = tex - 4;
                (*files)[dir + "egg_texture.tim"] = egg_tim(tex, 0, 0, 96, 80, 0);
                (*files)[dir + "egg_icon.tim"] = egg_tim(tex, 28 * (i % 9), i <= 8 ? 80 : 112, 28, 32, 2);
                s += "texture = \"egg_texture.tim\"\nicon = \"egg_icon.tim\"\n";
            }
        }
        for (uint32_t i = 0; i < N_STARTERS; ++i)  /* {u16 species, u8 move, u8 anim}: anim = 0x2E + the move's slot */
            if ((uint16_t)r.i16(STARTERS + 4 * i) == t) {
                const uint32_t move = r.u8(STARTERS + 4 * i + 2), anim = r.u8(STARTERS + 4 * i + 3);
                uint32_t slot = 0;
                while (slot < 16 && r.u8(row + 35 + slot) != 0xFF && r.u8(row + 35 + slot) != move) ++slot;
                if (slot == 16 || r.u8(row + 35 + slot) != move || anim != 0x2E + slot || move >= in.st.moves.size())
                    throw fail(t, "its starting move " + std::to_string(move) + " (animation " + std::to_string(anim) +
                                      ") is not its move list's slot " + std::to_string(slot));
                s += "\n[starter]\nmove = " + quote("stock:move/" + in.st.moves[move]) + "\n";
                break;
            }
        if (v.empty()) {  /* a voice of its own: both whole chunks, each one the game's loader accepts */
            const auto [vb, vl] = chunks(t);
            (*files)[dir + "voice_battle.vhb"] = chunk(t, "VBALL.VHB", vb, VBALL_SECTORS, false);
            (*files)[dir + "voice_field.vhb"] = chunk(t, "VLALL.VHB", vl, VLALL_SECTORS, true);
            s += "\n[voice]\nbattle = \"voice_battle.vhb\"\nfield = \"voice_field.vhb\"\n";
        }

        s += "\n[raise]\n";
        std::vector<std::string> hunger;
        for (uint32_t i = 0; i < 8; ++i) {
            const int h = r.s8(raise + i);
            if (h == -1) continue;  /* -1 fills the unused ones */
            if (hunger.size() < i) throw fail(t, "raise.hunger_hours: an hour after an unused one");
            hunger.push_back(std::to_string(in_range(t, "raise.hunger_hours", h)));
        }
        kv("hunger_hours", list(hunger));
        num("raise.energy_cap", r.u8(raise + 8));
        num("raise.energy_threshold", r.u8(raise + 9));
        num("raise.energy_usage", r.u8(raise + 10));
        num("raise.poop_timer", r.i16(raise + 12));
        num("raise.poop_size", r.u8(raise + 16));
        num("raise.favorite_food", r.u8(raise + 17));
        num("raise.sleep_cycle", r.u8(raise + 18));
        num("raise.favored_region", r.u8(raise + 19));
        num("raise.training_type", r.u8(raise + 20));
        num("raise.view_x", r.i16(raise + 22));
        num("raise.view_y", r.i16(raise + 24));
        num("raise.view_z", r.i16(raise + 26));
        num("raise.item_take_distance", r.s8(ITEM_TAKE + t - 1));

        s += "\n[training_anims]\n";
        num("training_anims.offense", r.u8(TRAINING + 2 * t));
        num("training_anims.offense_hit_frame", r.u8(TRAINING + 2 * t + 1));
        num("training_anims.mp", r.u8(TRN2 + 2 * t));
        num("training_anims.mp_hit_frame", r.u8(TRN2 + 2 * t + 1));

        evolution(t, level, s);

        s += "\n[gains]\n";
        const uint32_t g = EVO_GAINS + (t == REWRITTEN ? REWRITTEN_GAINS_ROW : t) * GAINS_ROW;
        const char* gains[6] = {"hp", "mp", "off", "def", "speed", "brains"};
        for (uint32_t i = 0; i < 6; ++i) num(std::string("gains.") + gains[i], r.i16(g + 2 * i));
        if (remap) finisher(t, remap, listed, fin, own, s, &(*files)[dir + "finisher.efe"]);
        (*files)[dir + "digimon.toml"] = std::vector<uint8_t>(s.begin(), s.end());
    }

    /* A remapped species' own finisher (1.5's effect remap): its EFEDAT record whole (ruling R2: no header parsing; +0x30
     * keeps 1.5's id, the lent id is written when served), the name in its MMD's last 16 B, numbers as a stock key when
     * 1.5's row is stock's, else inline (byte 15 the multiplier), and Phase A's interim finisher as the stand_in. */
    void finisher(uint32_t t, uint16_t remap, int listed, int fin, const std::vector<uint8_t>& mmd, std::string& s,
                  std::vector<uint8_t>* efe) const {
        const Ram& r = in.dw15;
        const int move = remap >> 9;
        const uint32_t slot = remap & 0xFF, rec = EFE_FIRST + slot;
        if (move != listed)
            throw fail(t, "finisher: the remap's move " + std::to_string(move) + " is not its move list's finisher");
        if (fin < 0 || (size_t)fin >= in.st.moves.size()) throw fail(t, "finisher: no stock finisher to stand in");
        if (mmd.size() < 16) throw fail(t, "finisher: a stock model holds no name of its own");
        std::string name;
        for (size_t i = mmd.size() - 16; i < mmd.size() && mmd[i]; ++i) name += (char)mmd[i];
        uint8_t game[17];
        ContentError err;
        const bool toml = std::all_of(name.begin(), name.end(),  /* printable ASCII a TOML string holds as is */
                                      [](char c) { return c >= 0x20 && c <= 0x7E && c != '"' && c != '\\'; });
        if (name.empty() || !toml || content_text_to_game(name.c_str(), game, sizeof game, &err) < 0)
            throw fail(t, "finisher: its MMD's last 16 B are no name the game draws" +
                              (err.message.empty() ? "" : ": " + err.message));
        const auto f = in.files.find("EFEDAT.EFE");
        if (f == in.files.end()) throw Fail("EFEDAT.EFE is not in the 1.5 file table");
        if ((uint64_t)(rec + 1) * EFE_SECTORS * 2048 > f->second.second)
            throw fail(t, "finisher: EFEDAT has no record " + std::to_string(rec));
        *efe = img.extent(f->second.first + rec * EFE_SECTORS, EFE_SECTORS * 2048);
        if (Ram::word(efe->data() + 0x30) != EFE_ID + slot)
            throw fail(t, "finisher: EFEDAT record " + std::to_string(rec) + "'s header is not effect " +
                              std::to_string(EFE_ID + slot));
        const std::vector<uint8_t> row = r.bytes(MOVE_DATA + move * MOVE_ROW, MOVE_ROW);
        const std::string MOVE = "stock:move/";
        s += "\n[finisher]\neffect = \"finisher.efe\"\nname = " + quote(name) + "\n";
        const bool stock = (size_t)move < in.st.moves.size() &&
                           row == in.stock.bytes(STOCK_MOVE_DATA + move * MOVE_ROW, MOVE_ROW);
        if (stock) s += "numbers = " + quote(MOVE + in.st.moves[move]) + "\n";
        s += std::string("two_hit = ") + (remap & 0x100 ? "true" : "false") + "\n";
        s += "stand_in = " + quote(MOVE + in.st.moves[fin]) + "\n";
        if (stock) return;
        if (row[14]) throw fail(t, "finisher: its row's byte 14 is " + std::to_string(row[14]) + ", not 0");
        s += "\n[finisher.numbers]\n";
        const auto n = [&](const char* k, long long v) {
            s += std::string(k) + " = " + std::to_string(in_range(t, std::string("finisher.numbers.") + k, v)) + "\n";
        };
        n("distance", (int32_t)Ram::word(&row[0]));
        n("power", (int16_t)(row[4] | row[5] << 8));
        static const char* const bytes[] = {"mp", "iframes", "range", "special", "status", "accuracy",
                                            "status_chance", "flags"};
        for (int i = 0; i < 8; ++i) n(bytes[i], row[6 + i]);
        n("multiplier", row[15]);
    }

    /* moves: the row's entries before the finisher, each with stock's MOVE_DATA row. Returns {the list's finisher, the
     * finisher written}: kept when its row is stock's, else effect_type's stock Digimon's own finisher; -1 none. */
    template <class KV>
    std::pair<int, int> moves(uint32_t t, uint32_t row, int ot, const KV& kv) const {
        const Ram& r = in.dw15;
        std::vector<int> list_;
        for (uint32_t i = 0; i < 16 && r.u8(row + 35 + i) != 0xFF; ++i) list_.push_back(r.u8(row + 35 + i));
        int fin = -1;
        if (!list_.empty() && list_.back() >= 0x3A && list_.back() <= 0x70) fin = list_.back(), list_.pop_back();
        const int listed = fin;
        const auto stock_row = [&](int m) {
            return (size_t)m < in.st.moves.size() && r.bytes(MOVE_DATA + m * MOVE_ROW, MOVE_ROW) ==
                                                         in.stock.bytes(STOCK_MOVE_DATA + m * MOVE_ROW, MOVE_ROW);
        };
        std::vector<std::string> out;
        for (int m : list_) {
            if (!stock_row(m)) throw fail(t, "move " + std::to_string(m) + ": its MOVE_DATA row is not stock's");
            out.push_back(std::to_string(in_range(t, "moves", m)));
        }
        if (out.empty()) throw fail(t, "it has no move");
        kv("moves", list(out));
        if (fin >= 0 && !stock_row(fin)) {
            const auto& b = in.st.digimon_moves.at((size_t)ot);
            const auto end = std::find(b.begin(), b.end(), 0xFF);
            fin = end != b.begin() && *(end - 1) >= 0x3A && *(end - 1) <= 0x70 ? *(end - 1) : -1;
        }
        return {listed, fin};
    }

    std::string skeleton(uint32_t t, uint32_t row, const std::vector<uint8_t>& mmd) const {
        const Ram& r = in.dw15;
        const int32_t bones = (int32_t)r.u32(row + 20);
        if (bones < 1 || bones > 34) throw fail(t, "skeleton: " + std::to_string(bones) + " bones, not 1 to 34");
        const int objects = content_mmd_object_count(mmd.data(), mmd.size());
        const uint32_t at = r.u32(SKELETONS + 4 * t);
        std::vector<std::string> out;
        for (int i = 0; i < bones; ++i) {
            const int o = r.s8(at + 2 * i), p = r.s8(at + 2 * i + 1);
            const std::string bone = "skeleton[" + std::to_string(i) + "]: ";
            if (o < -1 || o >= objects) throw fail(t, bone + "object " + std::to_string(o) + " is not in its model");
            if (p < -1 || p >= i) throw fail(t, bone + "parent " + std::to_string(p) + " is not an earlier bone");
            out.push_back("[" + std::to_string(o) + ", " + std::to_string(p) + "]");
        }
        return list(out);
    }

    /* The ALLTIM copy's row (the file table's ALLTIM.TIM, 9 sectors a type), trimmed to the TIM. */
    std::vector<uint8_t> texture(uint32_t t) const {
        const auto f = in.files.find("ALLTIM.TIM");
        if (f == in.files.end()) throw Fail("ALLTIM.TIM is not in the 1.5 file table");
        if ((uint64_t)(t + 1) * ALLTIM_ROW * 2048 > f->second.second) throw fail(t, "ALLTIM has no row for it");
        std::vector<uint8_t> b = img.extent(f->second.first + t * ALLTIM_ROW, ALLTIM_ROW * 2048);
        const size_t n = tim_length(b);
        if (!n) throw fail(t, "its ALLTIM row is not a TIM");
        b.resize(n);
        const std::string why = content_texture_problem(b.data(), b.size());
        if (!why.empty()) throw fail(t, "its ALLTIM row is not one: " + why);
        return b;
    }

    /* 1.5's (VBALL, VLALL) chunks for type t: VBALL_SOUND's row, and the field chunk 1.5's stubs pick for types past
     * 65 (0x801F94C0, 0x801F9540; GAME.md 11.1): 114 gets 16, 180 and up the byte's low 7 bits (0: 15). */
    std::pair<uint32_t, uint32_t> chunks(uint32_t t) const {
        const uint32_t b = in.dw15.u8(VLALL + t);
        return {in.dw15.u8(VBALL + t), t == REWRITTEN ? REWRITTEN_VLALL : b ? (b & 0x7F) : DEFAULT_VLALL};
    }

    /* Chunk c of 1.5's voice bank `file` (its file table's), `sectors` long, checked as the loader checks it. */
    std::vector<uint8_t> chunk(uint32_t t, const char* file, uint32_t c, uint32_t sectors, bool field) const {
        const auto f = in.files.find(file);
        if (f == in.files.end()) throw Fail(std::string(file) + " is not in the 1.5 file table");
        if ((uint64_t)(c + 1) * sectors * 2048 > f->second.second)
            throw fail(t, std::string(file) + " has no chunk " + std::to_string(c));
        std::vector<uint8_t> b = img.extent(f->second.first + c * sectors, sectors * 2048);
        const std::string why = content_voice_problem(b.data(), b.size(), field);
        if (!why.empty()) throw fail(t, std::string(file) + " chunk " + std::to_string(c) + " is not one: " + why);
        return b;
    }

    /* The lowest stock id whose (VBALL, VLALL) pair is this one's, as a voice key; "" when none is. */
    std::string voice(uint32_t t) const {
        const auto [vb, vl] = chunks(t);
        for (uint32_t s = 0; s < in.st.digimon.size(); ++s) {
            const uint32_t svl = s >= 1 && s <= 65 ? in.stock.u8(STOCK_VLALL + s) : DEFAULT_VLALL;
            if (in.stock.u8(STOCK_VBALL + s) == vb && svl == vl) return "stock:voice/" + in.st.digimon[s];
        }
        return "";
    }

    /* items/glimpup_gem: 1.5's item 127, the Glimpup Gem, as a pack item (the stock game's 127 is Metalbanana): its
     * name from 1.5's ITEM_PARA row, asserted; its icon ITEM.TIM's cell 127 (u 240, v 112; the file is unchanged on 1.5)
     * cut from the stock disc with stock's ITEM_CLUT_DATA row for 127. ITEM.TIM is a 4-bit TIM, CLUT 16 x 24 at byte
     * 20, image 64 x 128 halfwords from byte 800. The description is the spec's, not 1.5's "Digivolve to Glimpup!". */
    void glimpup_gem(Image& stock, std::map<std::string, std::vector<uint8_t>>* files) const {
        const std::string name = in.dw15.cstr(ITEM_PARA + GEM * ITEM_ROW, ITEM_ROW);
        if (name != "Glimpup Gem") throw Fail("1.5's item 127 is \"" + name + "\", not the Glimpup Gem");
        const auto f = in.st.files.find("ITEM.TIM");
        if (f == in.st.files.end()) throw Fail("the stock image has no ITEM.TIM");
        const std::vector<uint8_t> t = stock.extent(f->second.first, f->second.second);
        const auto u16 = [&](size_t o) { return o + 2 <= t.size() ? (uint32_t)(t[o] | t[o + 1] << 8) : 0u; };
        const auto u32 = [&](size_t o) { return u16(o) | u16(o + 2) << 16; };
        if (u32(0) != 0x10 || u32(4) != 8 || u32(8) != 12 + 32 * 24 || u16(16) != 16 || u16(18) != 24 ||
            u32(788) != 12 + 128 * 128 || u16(796) != 64 || u16(798) != 128 || t.size() < 800 + 128 * 128)
            throw Fail("the stock ITEM.TIM is not a 4-bit TIM with a 16 x 24 CLUT and a 64 x 128 image");
        const uint32_t row = in.stock.u8(STOCK_ITEM_CLUT + GEM), u = GEM % 16 * 16, v = GEM / 16 * 16;
        if (row >= 24) throw Fail("stock item 127's CLUT row " + std::to_string(row) + " is past ITEM.TIM's 24");
        uint16_t clut[16];
        uint8_t px[256];
        for (uint32_t i = 0; i < 16; ++i) clut[i] = (uint16_t)u16(20 + row * 32 + 2 * i);
        for (uint32_t i = 0; i < 256; ++i) {
            const uint8_t b = t[800 + (v + i / 16) * 128 + (u + i % 16) / 2];
            px[i] = i & 1 ? b >> 4 : b & 15;
        }
        (*files)["items/glimpup_gem/icon.tim"] = content_icon_tim(clut, px);
        const std::string s = "# dw15:item/glimpup_gem: Digimon World 1.5's item 127. Written by dw15_convert.\n"
                              "format = 1\nname = " + quote(name) + "\ndescription = \"Digivolve to Veemon!\"\nprice = 0\n"
                              "merit_price = 0\nuse = \"field\"\ndroppable = true\nsort = \"evolution\"\n"
                              "icon = \"icon.tim\"\n\n[[effect]]\ntype = \"evolve\"\ninto = " + ref(REWRITTEN) +
                              "\nfrom = [" + ref(AGUMON) + "]\n";
        (*files)["items/glimpup_gem/item.toml"] = std::vector<uint8_t>(s.begin(), s.end());
    }

    void evolution(uint32_t t, uint8_t level, std::string& s) const {
        const Ram& r = in.dw15;
        const uint32_t path = EVO_PATHS + (t - 1) * PATH_ROW;
        std::vector<std::string> from, into;
        for (uint32_t i = 0; i < 5; ++i) {
            const int id = r.i16(path + 2 * i);
            if (id != -1 && !ref(id).empty()) from.push_back(ref(id));
        }
        bool first = true;
        for (uint32_t i = 0; i < 7; ++i) {
            const int id = r.i16(path + 10 + 2 * i);
            if (id == -1) continue;
            /* Ruling P8: a Fresh's first into is the one the Fresh chooser takes; dropping it would change it. */
            if (first && level == 1 && ref(id).empty())
                throw fail(t, "evolution.into: its first target " + std::to_string(id) +
                                  " is neither converted nor stock");
            first = false;
            if (!ref(id).empty()) into.push_back(ref(id));
        }
        const uint32_t req = EVO_REQ + t * REQ_ROW;
        const uint8_t flags = r.u8(req + 26);
        if (flags & ~0x11)
            throw fail(t, "evolution.requirements: flags " + std::to_string(flags) + " beyond 0x10 and 0x01");
        std::string q;
        for (int i = 0; i < 13; ++i) {
            int v = r.i16(req + 2 * i);
            if (v == -1) continue;  /* not checked: what an omitted field writes */
            const std::string name = std::string("evolution.requirements.") + REQ_FIELDS[i];
            if (i == 0) {
                if (ref(v).empty()) throw fail(t, name + ": " + std::to_string(v) + " is neither converted nor stock");
                q += std::string(REQ_FIELDS[i]) + " = " + ref(v) + "\n";
                continue;
            }
            /* A negative minimum battles count is always met (src/main/evolution.c calculateRequirementScore:
             * partner->battles >= reqs->battles, and a count is never negative), as 0 is. */
            if (i == 11 && v < 0 && !(flags & 0x01)) v = 0;
            if ((i == 1 || i == 2) && level != 3) v *= 10;  /* stored /10, except a Rookie's flags */
            q += std::string(REQ_FIELDS[i]) + " = " + std::to_string(in_range(t, name, v)) + "\n";
        }
        if (flags & 0x10) q += "care_mistakes_is_max = true\n";
        if (flags & 0x01) q += "battles_is_max = true\n";
        if (from.empty() && into.empty() && q.empty()) return;
        s += "\n[evolution]\n";
        if (!from.empty()) s += "from = " + list(from) + "\n";
        if (!into.empty()) s += "into = " + list(into) + "\n";
        if (!q.empty()) s += "\n[evolution.requirements]\n" + q;
    }
};

/* Both images read: 1.5's exe (SYSTEM.CNF's BOOT through the ISO directory) and file table, stock's names and exe. */
Inputs read_inputs(Image& stock, Image& dw15) {
    std::map<std::string, std::pair<uint32_t, uint32_t>> iso;
    std::string e;
    if (content_iso_files(user_sector, &dw15, &iso, &e) != 0) dw15.check(), throw Fail("the 1.5 image: " + e);
    dw15.check();
    const auto cnf = iso.find("SYSTEM.CNF");
    if (cnf == iso.end()) throw Fail("the 1.5 image has no SYSTEM.CNF");
    const std::vector<uint8_t> c = dw15.extent(cnf->second.first, std::min<uint32_t>(cnf->second.second, 2048));
    const std::string text(c.begin(), c.end());
    const size_t boot = text.find("BOOT"), slash = text.find('\\', boot), semi = text.find(';', slash);
    if (boot == std::string::npos || slash == std::string::npos || semi == std::string::npos)
        throw Fail("the 1.5 image's SYSTEM.CNF names no BOOT file");
    const auto exe = iso.find(upper(text.substr(slash + 1, semi - slash - 1)));
    if (exe == iso.end() || exe->second.first != EXE_LBA || exe->second.second != EXE_SIZE)
        throw Fail("the 1.5 image's BOOT file is not at LBA 170423 with 759,808 B");
    Ram r15(dw15.extent(EXE_LBA, EXE_SIZE));
    for (const auto& c3 : RELOCATED) std::memmove(&r15.m[c3[1] - RAM_BASE], &r15.m[c3[0] - RAM_BASE], c3[2]);

    std::map<std::string, std::pair<uint32_t, uint32_t>> table;
    for (uint32_t k = 0;; ++k) {
        if (k == FILE_TABLE_MAX) throw Fail("the 1.5 file table has no end");
        const uint32_t lba = r15.u32(FILE_TABLE + 12 * k), size = r15.u32(FILE_TABLE + 12 * k + 4);
        if (!lba && !size) break;
        std::string path = r15.cstr(r15.u32(FILE_TABLE + 12 * k + 8), 64);
        path = upper(path.substr(path.rfind('\\') + 1));
        table.emplace(path, std::make_pair(lba, size));  /* the first entry of a name wins */
    }

    StockCatalog st;
    if (content_stock_from_iso(user_sector, &stock, &st, &e) != 0) stock.check(), throw Fail("the stock image: " + e);
    stock.check();
    const auto se = st.files.find("SLUS_010.32");
    if (se == st.files.end()) throw Fail("the stock image has no SLUS_010.32");
    Ram rs(stock.extent(se->second.first, se->second.second));
    return {std::move(r15), std::move(rs), std::move(st), std::move(table)};
}

std::map<std::string, std::vector<uint8_t>> build(const Dw15Inputs& in, const std::function<bool(float)>& progress) {
    Image stock{in.stock, "stock", {}}, dw15{in.dw15, "1.5", {}};
    const Inputs data = read_inputs(stock, dw15);
    Converter c{data, dw15, {}};
    c.make_keys();
    c.read_sleep();
    c.read_eggs();
    if (!c.egg_tex.empty()) c.read_tama();
    std::map<std::string, std::vector<uint8_t>> files;
    const std::vector<uint32_t> ids = species();
    for (size_t i = 0; i < ids.size(); ++i) {
        if (progress && !progress((float)i / (float)ids.size())) throw Fail("cancelled");
        c.convert(ids[i], &files);
    }
    c.glimpup_gem(stock, &files);
    /* ids.toml, the 1.5 save converter's table (content/dw15_saves.h): per converted id its key, its level and its 16
     * DIGIMON_DATA move ids (255 none), the list a saved move slot (0x2E + index) points into. */
    std::string idt = "# Digimon World 1.5's species ids in this pack, for the 1.5 save converter (content/dw15_saves.h):\n"
                      "# \"<1.5 id> <key> <level 1-5> <its 16 move ids, 255 none>\". Written by dw15_convert.\n"
                      "format = 1\nspecies = [\n";
    for (uint32_t t : ids) {
        const uint32_t row = DIGIMON_DATA + t * DD_ROW;
        idt += "  \"" + std::to_string(t) + " " + c.keys.at(t) + " " + std::to_string(data.dw15.u8(row + 29));
        for (uint32_t i = 0; i < 16; ++i) idt += " " + std::to_string(data.dw15.u8(row + 35 + i));
        idt += "\",\n";
    }
    idt += "]\n";
    files["ids.toml"] = std::vector<uint8_t>(idt.begin(), idt.end());
    const auto own_voices = std::count_if(files.begin(), files.end(), [](const auto& f) {
        return f.first.size() > 16 && !f.first.compare(f.first.size() - 16, 16, "voice_battle.vhb");
    });
    if (own_voices != OWN_VOICES)
        throw Fail(std::to_string(own_voices) + " species have a voice of their own, not " + std::to_string(OWN_VOICES));
    const std::string pack = "format = 1\nid = \"dw15\"\nname = \"Digimon World 1.5 Digimon\"\nversion = \"1.0.0\"\n"
                             "author = \"Capablemite (Digimon World 1.5), converted on your machine\"\n"
                             "content_system = \"1.0\"\n\n[generated]\nby = \"dw15_convert\"\n"
                             "converter_version = " + std::to_string(DW15_CONVERTER_VERSION) + "\n"
                             "source_sha256 = \"" DW15_SOURCE_SHA256 "\"\ntarget_sha256 = \"" DW15_TARGET_SHA256 "\"\n";
    files["pack.toml"] = std::vector<uint8_t>(pack.begin(), pack.end());
    std::string sums;
    for (const auto& [rel, b] : files) sums += sha256_hex(b) + "  " + rel + "\n";  /* sorted by path */
    files["generated.sha256"] = std::vector<uint8_t>(sums.begin(), sums.end());
    if (progress && !progress(1.0f)) throw Fail("cancelled");
    return files;
}

fs::path sibling(const fs::path& dir, const char* suffix) { return fs::path(dir).concat(suffix); }
std::string utf8(const fs::path& p) {
    const auto u = p.u8string();
    return std::string(u.begin(), u.end());
}

/* Whether the converter may replace or clear p: nothing there, an empty folder, or a folder whose pack.toml says
   [generated] by = "dw15_convert"; with part_ok (the .tmp) also one holding only pack.toml.part, what a run interrupted
   while writing its first file leaves. Anything else is someone else's and is left alone. */
bool ours(const fs::path& p, bool part_ok) {
    std::error_code ec;
    if (!fs::exists(p, ec)) return !ec;
    if (!fs::is_directory(p, ec)) return false;
    if (fs::is_empty(p, ec)) return !ec;
    size_t n = 0;
    bool part = false;
    for (auto it = fs::directory_iterator(p, ec); !ec && it != fs::directory_iterator(); it.increment(ec))
        ++n, part = it->path().filename() == "pack.toml.part" && it->is_regular_file(ec);
    if (part_ok && !ec && n == 1 && part) return true;
    std::ifstream f(p / "pack.toml", std::ios::binary);
    const std::string text((std::istreambuf_iterator<char>(f)), std::istreambuf_iterator<char>());
    ContentValue root;
    std::string err;
    if (!f || !content_parse_toml(text, &root, &err, CONTENT_TOML_MAX_BYTES, CONTENT_TOML_FILE_ITEMS)) return false;
    try {
        return root.at("generated").at("by").as_string().str == "dw15_convert";
    } catch (const std::exception&) {
        return false;
    }
}
}  // namespace

std::string dw15_pack_state(const fs::path& out_dir) {
    std::error_code ec;
    if (!fs::exists(out_dir, ec)) return "missing";
    if (!fs::is_directory(out_dir, ec)) return "stale: not a folder";
    std::ifstream sums(out_dir / "generated.sha256", std::ios::binary);
    if (!sums) return "stale: no generated.sha256";
    std::map<std::string, std::string> want;
    std::string line;
    for (int n = 1; std::getline(sums, line); ++n) {
        if (line.size() < 67 || line.compare(64, 2, "  ") != 0)
            return "stale: generated.sha256 line " + std::to_string(n) + " is not \"<sha256>  <path>\"";
        want[line.substr(66)] = line.substr(0, 64);
    }
    std::vector<std::string> have;
    for (auto it = fs::recursive_directory_iterator(out_dir, ec); !ec && it != fs::recursive_directory_iterator();
         it.increment(ec)) {
        if (it->is_directory(ec)) continue;
        const auto u8 = it->path().lexically_relative(out_dir).generic_u8string();
        const std::string rel(u8.begin(), u8.end());
        if (rel != "generated.sha256") have.push_back(rel);
    }
    if (ec) return "stale: the folder cannot be listed";
    std::sort(have.begin(), have.end());
    for (const std::string& rel : have) {
        const auto w = want.find(rel);
        if (w == want.end()) return "stale: " + rel + " is not a generated file";
        std::string h;
        if (!file_sha256(out_dir / fs::u8path(rel), &h)) return "stale: " + rel + " cannot be read";
        if (h != w->second) return "stale: " + rel + " changed";
    }
    for (const auto& [rel, h] : want)
        if (!std::binary_search(have.begin(), have.end(), rel)) return "stale: " + rel + " is missing";
    std::ifstream p(out_dir / "pack.toml", std::ios::binary);
    const std::string text((std::istreambuf_iterator<char>(p)), std::istreambuf_iterator<char>());
    ContentValue root;
    std::string err;
    if (!content_parse_toml(text, &root, &err, CONTENT_TOML_MAX_BYTES, CONTENT_TOML_FILE_ITEMS))
        return "stale: pack.toml: " + err;
    try {
        const ContentValue& g = root.at("generated");
        if (g.at("by").as_string().str != "dw15_convert") return "stale: [generated] by is not dw15_convert";
        if (g.at("converter_version").as_integer() != DW15_CONVERTER_VERSION)
            return "stale: converter_version " + std::to_string(g.at("converter_version").as_integer()) + ", now " +
                   std::to_string(DW15_CONVERTER_VERSION);
        if (g.at("source_sha256").as_string().str != DW15_SOURCE_SHA256 ||
            g.at("target_sha256").as_string().str != DW15_TARGET_SHA256)
            return "stale: [generated] names other images";
    } catch (const std::exception&) {
        return "stale: pack.toml has no complete [generated] table";
    }
    return "fresh";
}

bool dw15_convert(const Dw15Inputs& in, const fs::path& out_dir, std::string* error,
                  const std::function<bool(float)>& progress) {
    if (in.source_sha256 != DW15_SOURCE_SHA256)
        return *error = "the stock image's SHA-256 is " + in.source_sha256 + ", want " DW15_SOURCE_SHA256
                        " (Digimon World (USA))", false;
    if (in.target_sha256 != DW15_TARGET_SHA256)
        return *error = "the 1.5 image's SHA-256 is " + in.target_sha256 + ", want " DW15_TARGET_SHA256
                        " (the Digimon World 1.5 image the shipped patch builds)", false;
    fs::path out = out_dir;
    if (!out.has_filename()) out = out.parent_path();  /* "dir/" names dir */
    if (dw15_pack_state(out) == "fresh") return true;
    const fs::path tmp = sibling(out, ".tmp"), old = sibling(out, ".old");
    for (const fs::path& p : {out, tmp, old})
        if (!ours(p, p == tmp))
            return *error = utf8(p) + " is neither an empty folder nor a dw15_convert pack; it is left as it is", false;
    std::map<std::string, std::vector<uint8_t>> files;
    try {
        files = build(in, progress);
    } catch (const std::exception& e) {
        return *error = e.what(), false;
    }
    std::error_code ec;
    const auto failed = [&](const std::string& why) {
        fs::remove_all(tmp, ec);
        *error = why;
        return false;
    };
    fs::remove_all(tmp, ec);
    fs::remove_all(old, ec);
    /* pack.toml first, written whole under a temporary name, so a .tmp an interrupted run leaves is still ours() */
    std::vector<std::string> order{"pack.toml"};
    for (const auto& kv : files)
        if (kv.first != "pack.toml") order.push_back(kv.first);
    for (const std::string& rel : order) {
        const std::vector<uint8_t>& b = files.at(rel);
        const fs::path p = tmp / fs::u8path(rel), w = rel == "pack.toml" ? sibling(p, ".part") : p;
        fs::create_directories(p.parent_path(), ec);
        std::ofstream f(w, std::ios::binary);
        if (!f.write((const char*)b.data(), (std::streamsize)b.size()) || (f.close(), !f))
            return failed("cannot write " + utf8(w));
        if (w != p && (fs::rename(w, p, ec), ec)) return failed("cannot rename " + utf8(w) + ": " + ec.message());
    }
    const bool had = fs::exists(out, ec);
    if (had && (fs::rename(out, old, ec), ec)) return failed("cannot move " + utf8(out) + " aside: " + ec.message());
    if (fs::rename(tmp, out, ec), ec) {
        const std::string why = "cannot move the new pack into " + utf8(out) + ": " + ec.message();
        if (had && (fs::rename(old, out, ec), ec)) return failed(why + "; the previous pack is left at " + utf8(old));
        return failed(why);
    }
    fs::remove_all(old, ec);
    return true;
}
