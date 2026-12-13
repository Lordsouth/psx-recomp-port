/* content_registry.h: the pack loader. */
#include "content_registry.h"

#include "content_chart.h"
#include "content_effects.h"
#include "content_flags.h"
#include "content_icons.h"
#include "content_mapscript.h"
#include "content_moves.h"
#include "content_saves.h"
#include "content_text.h"

#include <algorithm>
#include <cstdio>
#include <cstdlib>
#include <cstring>
#include <deque>
#include <filesystem>
#include <fstream>

namespace fs = std::filesystem;

namespace {
using Folders = std::map<std::pair<const ContentType*, std::string>, bool>;  /* (type, name) -> has its file */

struct Pack {
    std::string folder, id, version;
    std::string base;             /* the absolute folder `folder` is relative to (ContentPack::root) */
    std::set<std::string> files;  /* relative to the pack folder */
    std::string odd_name;         /* a file name that is not valid Unicode, escaped */
    bool unreadable = false;      /* a file that cannot be opened or a folder that cannot be listed, at: */
    std::string unreadable_at;    /* relative to the pack folder ("" for the pack folder itself) */
    Folders folders;
    uintmax_t pack_bytes = 0, content_bytes = 0;  /* TOML that would be parsed */
    ContentValue root;            /* pack.toml */
    bool ok = false;              /* pack.toml checked clean, with an id no other pack has */
};

/* A path as UTF-8 that never throws: generic_u8string() throws on Windows for a name holding a lone UTF-16
 * surrogate (NTFS allows it). Such a unit becomes the text \uXXXX and *odd is set. The framework's fingerprint walk
 * (path_u8_lossless, psxrecomp/runtime/src/mod_packages.cpp) names files the same way. */
std::string path_u8(const fs::path& p, bool* odd) {
#ifdef _WIN32
    const std::wstring w = p.generic_wstring();
    std::string o;
    for (size_t i = 0; i < w.size(); ++i) {
        uint32_t c = (uint32_t)w[i];
        if (c >= 0xD800 && c < 0xDC00 && i + 1 < w.size() && w[i + 1] >= 0xDC00 && w[i + 1] < 0xE000) {
            c = 0x10000 + ((c - 0xD800) << 10) + ((uint32_t)w[++i] - 0xDC00);
        } else if (c >= 0xD800 && c < 0xE000) {
            char unit[8];
            std::snprintf(unit, sizeof unit, "\\u%04X", (unsigned)c);
            o += unit;
            *odd = true;
            continue;
        }
        if (c < 0x80) {
            o += (char)c;
        } else if (c < 0x800) {
            o += (char)(0xC0 | (c >> 6)), o += (char)(0x80 | (c & 0x3F));
        } else if (c < 0x10000) {
            o += (char)(0xE0 | (c >> 12)), o += (char)(0x80 | ((c >> 6) & 0x3F)), o += (char)(0x80 | (c & 0x3F));
        } else {
            o += (char)(0xF0 | (c >> 18)), o += (char)(0x80 | ((c >> 12) & 0x3F));
            o += (char)(0x80 | ((c >> 6) & 0x3F)), o += (char)(0x80 | (c & 0x3F));
        }
    }
    return o;
#else
    (void)odd;
    return p.generic_string();
#endif
}
std::string quoted(const std::string& s) { return "'" + (s.size() > 48 ? s.substr(0, 45) + "..." : s) + "'"; }
/* at most 8 names, then how many more: every line stays short */
std::string join(const std::vector<std::string>& v) {
    std::string o;
    for (size_t i = 0; i < v.size() && i < 8; ++i) o += (o.empty() ? "" : ", ") + v[i];
    return v.size() > 8 ? o + " and " + std::to_string(v.size() - 8) + " more" : o;
}
const ContentValue* get(const ContentValue& table, const char* key) {
    const auto it = table.as_table().find(key);
    return it == table.as_table().end() ? nullptr : &it->second;
}
/* the problem's pack folder and path for an entry: its folder is "<pack folder>/<type dir>/<name>", and the pack
   folder may hold a '/' itself (a generated pack's "generated/dw15") */
ContentProblem entry_problem(const ContentEntry& e, const std::string& field, const std::string& message) {
    const size_t slash = e.folder.rfind('/', e.folder.rfind('/') - 1);
    return {e.folder.substr(0, slash), e.folder.substr(slash + 1) + "/" + e.type->file, field, message};
}
/* The keys an item's [[effect]] list names (an evolve's into and from, a teach's move), as (field, key) under where
 * ("effect"): the loader resolves them as it does a field's keys. A table its own check refuses names none (it is
 * refused already). */
void effect_refs(const ContentValue& list, const std::string& where,
                 std::vector<std::pair<std::string, std::string>>* out) {
    if (!list.is_array()) return;
    for (size_t i = 0; i < list.as_array().size(); ++i) {
        const ContentValue& t = list.as_array()[i];
        std::vector<std::string> bad;
        content_effect_check(t, i, &bad);
        if (!bad.empty()) continue;
        const std::string at = where + "[" + std::to_string(i) + "]", type = t.as_table().at("type").as_string().str;
        if (type == "teach") out->push_back({at + ".move", t.as_table().at("move").as_string().str});
        if (type != "evolve") continue;
        out->push_back({at + ".into", t.as_table().at("into").as_string().str});
        if (const ContentValue* from = get(t, "from"))
            for (size_t k = 0; k < from->as_array().size(); ++k)
                out->push_back({at + ".from[" + std::to_string(k) + "]", from->as_array()[k].as_string().str});
    }
}
std::vector<std::pair<std::string, std::string>> entry_refs(const ContentEntry& e) {
    std::vector<std::pair<std::string, std::string>> refs;
    for (size_t i = 0; i < e.type->n; ++i)
        if (const ContentValue* v = get(e.data, e.type->fields[i].name)) {
            content_field_refs(e.type->fields[i], *v, e.type->fields[i].name, &refs);
            if (!std::strcmp(e.type->type, "item") && !std::strcmp(e.type->fields[i].name, "effect"))
                effect_refs(*v, "effect", &refs);
        }
    return refs;
}
std::string kib(uintmax_t n) { return std::to_string(n / 1024) + " KiB"; }

struct Fnv {
    uint64_t h = 0xcbf29ce484222325ULL;
    void add(const std::string& s) {
        for (const unsigned char c : s) h = (h ^ c) * 0x100000001b3ULL;
        h = (h ^ 0xFF) * 0x100000001b3ULL;  /* ends each string: no two lists hash alike by joining */
    }
    void value(const ContentValue& v) {  /* checked values: tables, lists, text, whole numbers, true/false */
        if (v.is_table()) {
            add("{");
            for (const auto& kv : v.as_table()) add(kv.first), value(kv.second);
            add("}");
        } else if (v.is_array()) {
            add("[");
            for (const auto& x : v.as_array()) value(x);
            add("]");
        } else if (v.is_string()) {
            add("s" + v.as_string().str);
        } else if (v.is_integer()) {
            add("i" + std::to_string(v.as_integer()));
        } else {
            add(v.is_boolean() && v.as_boolean() ? "t" : "f");
        }
    }
};

/* Stage 1 for one pack, from the listing and its pack.toml. Throws only on a library failure. */
void read_pack(Pack& p, const std::map<std::string, uintmax_t>& sizes, uintmax_t* launch_bytes,
               std::vector<ContentProblem>& problems) {
    const std::string& folder = p.folder;
    if (!p.odd_name.empty())
        return problems.push_back({folder, "", "", "a file name is not valid Unicode (" + p.odd_name +
                                                       "); nothing in it is read"});
    if (p.unreadable)
        return problems.push_back({folder, p.unreadable_at, "", std::string("cannot be read (another program may "
                                                                 "hold it open); nothing in this pack is read")});
    size_t n_types = 0;
    const ContentType* types = content_types(&n_types);
    for (const std::string& f : p.files) {
        const size_t a = f.find('/'), b = a == std::string::npos ? a : f.find('/', a + 1);
        if (b == std::string::npos) continue;
        for (size_t i = 0; i < n_types; ++i) {
            const ContentType& t = types[i];
            if (!t.dir || f.compare(0, a, t.dir) != 0) continue;
            bool& has = p.folders[{&t, f.substr(a + 1, b - a - 1)}];
            has = has || f.substr(b + 1) == t.file;
        }
    }
    /* a file over CONTENT_TOML_MAX_BYTES costs nothing: it is refused unread */
    const auto parsed = [&](const std::string& rel) -> uintmax_t {
        const auto it = sizes.find(rel);
        return it == sizes.end() || it->second > CONTENT_TOML_MAX_BYTES ? 0 : it->second;
    };
    p.pack_bytes = parsed(folder + "/pack.toml");
    for (const auto& [key, has] : p.folders)
        if (has) p.content_bytes += parsed(folder + "/" + key.first->dir + "/" + key.second + "/" + key.first->file);
    if (p.folders.size() > CONTENT_PACK_MAX_FOLDERS)
        return problems.push_back({folder, "", "", "more than " + std::to_string(CONTENT_PACK_MAX_FOLDERS) +
                                                       " content folders (has " + std::to_string(p.folders.size()) +
                                                       "); nothing in it is read"});
    if (p.pack_bytes + p.content_bytes > CONTENT_PACK_MAX_TOML)
        return problems.push_back({folder, "", "", "its TOML files total more than " + kib(CONTENT_PACK_MAX_TOML) +
                                                       " (" + std::to_string((p.pack_bytes + p.content_bytes + 1023) / 1024) +
                                                       " KiB); nothing in it is read"});
    if (!p.files.count("pack.toml"))
        return problems.push_back({folder, "pack.toml", "", "missing: a pack folder needs a pack.toml"});
    if (*launch_bytes + p.pack_bytes > CONTENT_LAUNCH_MAX_TOML)
        return problems.push_back({folder, "", "", "past the launch budget of " + kib(CONTENT_LAUNCH_MAX_TOML) +
                                                       " of TOML in all packs; nothing in it is read"});
    *launch_bytes += p.pack_bytes;

    const ContentType& pack_type = *content_type("pack");
    const size_t before = problems.size();
    bool odd = false;
    if (!content_check_file(pack_type, path_u8(fs::u8path(p.base) / fs::u8path(folder + "/pack.toml"), &odd), folder, "pack.toml",
                            "", p.files, &p.root, &problems))
        return;
    p.id = content_checked_str(p.root, pack_type, "id");
    p.version = content_checked_str(p.root, pack_type, "version");
    if (p.id == "stock" || p.id == "dw")
        problems.push_back({folder, "pack.toml", "id", "'" + p.id + "' is reserved for the port"});
    const std::string cs = content_checked_str(p.root, pack_type, "content_system");
    const size_t dot = cs.find('.');
    if (dot != std::string::npos) {  /* checked: up to 4 digits a part */
        const int major = std::stoi(cs.substr(0, dot)), minor = std::stoi(cs.substr(dot + 1));
        if (major > CONTENT_SYSTEM_MAJOR || (major == CONTENT_SYSTEM_MAJOR && minor > CONTENT_SYSTEM_MINOR) || major < 1)
            problems.push_back({folder, "pack.toml", "content_system",
                                "needs content system " + std::to_string(major) + "." + std::to_string(minor) +
                                    ", this port has " + std::to_string(CONTENT_SYSTEM_MAJOR) + "." +
                                    std::to_string(CONTENT_SYSTEM_MINOR)});
    }
    p.ok = problems.size() == before;
}

/* A file that opens and reads to its size: what the framework's folder hash (mod_packages.cpp folder_content_sha256)
 * and folder_sha256 count as readable. A byte-range lock another program holds fails the read, not the open. */
bool reads_whole(const fs::path& file, uintmax_t size) {
    std::ifstream in(file, std::ios::binary);
    if (!in) return false;
    std::vector<char> buf(1 << 16);
    while (size && in.read(buf.data(), (std::streamsize)std::min<uintmax_t>(size, buf.size())))
        size -= (uintmax_t)in.gcount();
    return !size;
}

/* Why a Digimon's texture file is not one ALLTIM row, or "" (docs/CONTENT.md): loadDigimonTexture reads 9 sectors and
 * uploads them as a TIM into one model's VRAM area. Every stock row is a 4-bit TIM with a 16-colour CLUT of 1-16 rows
 * and an image of at most 64 x 128 halfwords (read from the disc), which is what that area holds. */
std::string texture_problem(const fs::path& file) {
    std::ifstream in(file, std::ios::binary);
    std::vector<uint8_t> b(CONTENT_TEXTURE_ROW + 1);
    in.read((char*)b.data(), (std::streamsize)b.size());
    return content_texture_problem(b.data(), (size_t)in.gcount());
}

/* A Digimon's voice v (docs/CONTENT.md, "[voice]"): each file of its table one chunk of its bank (content_voice_problem);
 * a bare file is accepted and not applied, which is warned. `field` is where a message points ("voice", or
 * override."<key>".voice); dir is the folder its paths are relative to. */
void check_voice(const ContentValue& v, const fs::path& dir, const std::string& pack, const std::string& path,
                 const std::string& field, std::vector<ContentProblem>& problems,
                 std::vector<ContentProblem>& warnings) {
    if (v.is_string() && v.as_string().str.compare(0, 6, "stock:"))
        warnings.push_back({pack, path, field, quoted(v.as_string().str) + " is not applied: a voice of its own is a "
                                                                           "[voice] table (battle = <file>, field = "
                                                                           "<file>)"});
    if (!v.is_table()) return;
    for (const bool bank_field : {false, true}) {
        const char* bank = bank_field ? "field" : "battle";
        const auto it = v.as_table().find(bank);
        if (it == v.as_table().end() || !it->second.is_string()) continue;
        const std::string& rel = it->second.as_string().str;
        if (!rel.compare(0, 6, "stock:")) {  /* the schema's asset form takes a stock key; a bank never does */
            problems.push_back({pack, path, field + "." + bank, "a [voice] bank is a file of its own; a stock voice is "
                                                                "voice = \"stock:voice/<name>\""});
            continue;
        }
        std::ifstream in(dir / fs::u8path(rel), std::ios::binary);
        std::vector<uint8_t> b(CONTENT_VOICE_FIELD_MAX + 1);
        in.read((char*)b.data(), (std::streamsize)b.size());
        const std::string why = content_voice_problem(b.data(), (size_t)in.gcount(), bank_field);
        if (!why.empty())
            problems.push_back({pack, path, field + "." + bank, quoted(rel) + " is not a " + bank +
                                                                    " voice chunk: " + why});
    }
}
}  // namespace

std::string content_texture_problem(const uint8_t* b, size_t n) {
    if (n > CONTENT_TEXTURE_ROW) return "more than one ALLTIM row (18,432 B)";
    const auto u16 = [&](size_t at) { return at + 2 <= n ? (uint32_t)(b[at] | b[at + 1] << 8) : 0u; };
    const auto u32 = [&](size_t at) { return u16(at) | u16(at + 2) << 16; };
    if (u32(0) != 0x10) return "not a TIM file";
    if (u32(4) != 8) return "not a 4-bit TIM with a CLUT, as every ALLTIM row is";
    const uint32_t clut = u32(8);
    if (u16(16) != 16 || u16(18) < 1 || u16(18) > 16 || clut != 12 + u16(16) * u16(18) * 2u)
        return "its CLUT is not 16 colours by 1 to 16 rows";
    const size_t px = 8 + clut;
    if (u16(px + 8) < 1 || u16(px + 8) > 64 || u16(px + 10) < 1 || u16(px + 10) > 128 ||
        u32(px) != 12 + u16(px + 8) * u16(px + 10) * 2u || px + u32(px) > n)
        return "its image is not at most 256 x 128 pixels, or the file ends inside it";
    return "";
}

namespace {

/* The bones of a Digimon whose model is the file `rel`, against that file: each skeleton object must be one of its
 * TMD's objects (content_mmd_object_count). A problem points at at + "skeleton[i]", or at model_field when it is set
 * (the model is what changed, the skeleton was already there). */
void check_bones(const fs::path& file, const std::string& rel, const ContentValue& sk, const std::string& pack,
                 const std::string& path, const std::string& at, const std::string& model_field,
                 std::vector<ContentProblem>& problems) {
    if (!sk.is_array()) return;
    std::ifstream in(file, std::ios::binary);
    const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
    const int count = content_mmd_object_count(b.data(), b.size());
    const std::string has = count < 0 ? "whose TMD header cannot be read"
                                      : "which has " + std::to_string(count) + " objects" +
                                            (count ? " (0 to " + std::to_string(count - 1) + ")" : "");
    const auto& a = sk.as_array();
    for (size_t i = 0; i < a.size(); ++i) {
        if (!a[i].is_array() || a[i].as_array().size() != 2 || !a[i].as_array()[0].is_integer()) continue;
        const long long o = a[i].as_array()[0].as_integer();
        if (o < 0 || o >= 128 || o < count) continue;  /* -1, or out of range: already said */
        const std::string bone = "skeleton[" + std::to_string(i) + "]";
        if (model_field.empty())
            problems.push_back({pack, path, at + bone, "object " + std::to_string(o) + " is not in " + quoted(rel) +
                                                           ", " + has});
        else
            problems.push_back({pack, path, model_field, quoted(rel) + ", " + has + ", lacks object " +
                                                             std::to_string(o) + " that " + bone + " names"});
    }
}

/* A model file with no skeleton, or no effect_type, among the Digimon's fields: warned at field. */
void model_warnings(const std::string& rel, bool skeleton, bool effect_type, const std::string& pack,
                    const std::string& path, const std::string& field, std::vector<ContentProblem>& warnings) {
    if (!skeleton)
        warnings.push_back({pack, path, field, quoted(rel) + " has no skeleton: it is served but not drawn (add "
                                                             "skeleton = [[object, parent], ...])"});
    if (!effect_type)
        warnings.push_back({pack, path, field, quoted(rel) + " has no effect_type: its moves animate but never hit "
                                                             "(add effect_type = \"stock:digimon/<name>\")"});
}

/* A Digimon's asset file against the game's limits (Task 8): a model must fit the partner buffer, a texture must be
 * one ALLTIM row. A stock key is the game's own and always fits. For a digimon.toml (data set), a model file's
 * skeleton is checked against it and a missing skeleton or effect_type is warned about; an override's model is
 * checked that way on the merged fields (check_merged). `field` is where a message points ("model", or
 * override."<key>".model in pack.toml); dir is the folder its path is relative to. */
void check_asset(const char* name, const ContentValue& v, const ContentValue* data, const fs::path& dir,
                 const std::string& pack, const std::string& path, const std::string& field,
                 std::vector<ContentProblem>& problems, std::vector<ContentProblem>& warnings) {
    if (!v.is_string() || !v.as_string().str.compare(0, 6, "stock:")) return;
    const std::string& rel = v.as_string().str;
    std::error_code ec;
    if (!std::strcmp(name, "model")) {
        const fs::path file = dir / fs::u8path(rel);
        const uintmax_t size = fs::file_size(file, ec);
        if (ec || size > CONTENT_MODEL_MAX || size < 8)
            return problems.push_back({pack, path, field, quoted(rel) + " is " + std::to_string(ec ? 0 : size) +
                                                              " B; a model is 8 B to 100,352 B (0x18800), the "
                                                              "partner buffer"});
        if (!data) return;
        const ContentValue* sk = get(*data, "skeleton");
        if (sk) check_bones(file, rel, *sk, pack, path, "", "", problems);
        model_warnings(rel, sk, get(*data, "effect_type"), pack, path, field, warnings);
    } else if (!std::strcmp(name, "texture")) {
        const std::string why = texture_problem(dir / fs::u8path(rel));
        if (!why.empty()) problems.push_back({pack, path, field, quoted(rel) + " is not one ALLTIM row: " + why});
    } else if (!std::strcmp(name, "chart.icon")) {  /* content_icons.h: what the chart uploads and draws */
        const std::vector<uint8_t> b = content_icon_file_head(dir / fs::u8path(rel));
        const std::string why = content_icon_problem(b.data(), b.size());
        if (!why.empty())
            problems.push_back({pack, path, field, quoted(rel) + " is not a chart icon (a 16 x 16 4-bit TIM with one "
                                                                 "16-colour CLUT row): " + why});
    } else if (!std::strcmp(name, "egg.texture") || !std::strcmp(name, "egg.icon")) {  /* content_egg.h */
        const bool tex = name[4] == 't';
        const std::vector<uint8_t> b =
            content_file_head(dir / fs::u8path(rel), tex ? CONTENT_EGG_TEXTURE_TIM : CONTENT_EGG_ICON_TIM);
        const std::string why = content_tim4_problem(b.data(), b.size(), tex ? 96 : 32, tex ? 80 : 32);
        if (!why.empty())
            problems.push_back({pack, path, field, quoted(rel) + (tex ? " is not an egg texture (a 96 x 80"
                                                                      : " is not an egg icon (a 32 x 32") +
                                                       " 4-bit TIM with one 16-colour CLUT row): " + why});
    }
}

/* The folder pack Digimon e's merged model file is read from: this pack's (self_dir) when this table set it, else the
 * pack that last set it, else the entry's own. */
std::string model_dir(const ContentEntry& e, bool model_here, const std::string& self_dir,
                      const std::map<std::string, std::string>& dir_of, const char* field = "model") {
    const auto o = e.overrides.find(field);
    if (model_here) return self_dir;
    if (o != e.overrides.end() && dir_of.count(o->second.pack)) return dir_of.at(o->second.pack);
    return e.root + "/" + e.folder;
}

/* An override of pack Digimon e, checked against its fields as they will be bound: the entry's own, the overrides
 * already applied, then this table's leaves (the fill reads the merged fields). Each accepted override leaves the
 * merged fields valid, so a later one is checked against what an earlier one set:
 * - a skeleton beside a stock model is refused (the fill would drop it);
 * - a skeleton against a model file: each object must be one of its TMD's objects, whichever of the two this table
 *   set (a model set here is read from this pack's folder, else from the pack that last set it, else the entry's);
 * - a model file set here is warned about only when the merged fields lack a skeleton or an effect_type.
 * Problems point into this pack's pack.toml at prefix (override."<key>".). */
void check_merged(const ContentEntry& e, const std::vector<ContentLeaf>& leaves, const std::string& self_dir,
                  const std::string& pack, const std::map<std::string, std::string>& dir_of,
                  const std::string& prefix, std::vector<ContentProblem>& problems,
                  std::vector<ContentProblem>& warnings) {
    ContentFields f = content_fields(e);
    std::set<std::string> here;
    for (const ContentLeaf& l : leaves) f[l.field] = l.value, here.insert(l.field);
    const ContentValue* model = content_field(f, "model");
    const ContentValue* sk = content_field(f, "skeleton");
    const bool model_here = here.count("model") > 0, sk_here = here.count("skeleton") > 0;
    if (!model || !model->is_string() || !(model_here || sk_here)) return;
    const std::string& rel = model->as_string().str;
    if (!rel.compare(0, 6, "stock:")) {
        if (sk && !(model_here && sk_here))  /* both in this table: content_check_override said so */
            problems.push_back({pack, "pack.toml", prefix + (sk_here ? "skeleton" : "model"),
                                "skeleton is for a model file; a stock model lends its own"});
        return;
    }
    const std::string dir = model_dir(e, model_here, self_dir, dir_of);
    if (sk) check_bones(fs::u8path(dir) / fs::u8path(rel), rel, *sk, pack, "pack.toml", prefix,
                        sk_here ? "" : prefix + "model", problems);
    if (model_here)
        model_warnings(rel, sk, content_field(f, "effect_type"), pack, "pack.toml", prefix + "model", warnings);
}

void check_assets(const ContentValue& data, const fs::path& dir, const std::string& pack, const std::string& path,
                  std::vector<ContentProblem>& problems, std::vector<ContentProblem>& warnings) {
    if (!data.is_table()) return;
    for (const char* name : {"model", "texture"})
        if (data.as_table().count(name))
            check_asset(name, data.as_table().at(name), &data, dir, pack, path, name, problems, warnings);
    if (data.as_table().count("voice")) check_voice(data.as_table().at("voice"), dir, pack, path, "voice", problems,
                                                    warnings);
    const auto chart = data.as_table().find("chart");
    if (chart != data.as_table().end() && chart->second.is_table() && chart->second.as_table().count("icon"))
        check_asset("chart.icon", chart->second.as_table().at("icon"), &data, dir, pack, path, "chart.icon", problems,
                    warnings);
    const auto egg = data.as_table().find("egg");
    if (egg != data.as_table().end() && egg->second.is_table())
        for (const char* f : {"texture", "icon"})
            if (egg->second.as_table().count(f)) {
                const std::string name = std::string("egg.") + f;
                check_asset(name.c_str(), egg->second.as_table().at(f), &data, dir, pack, path, name, problems,
                            warnings);
            }
}

/* Why the effect file dir/rel is no effect the loader can take, or "": its size within one EFEDAT entry, then its header
 * (content_effect_header_problem). A [finisher]'s effect and a move's are checked by this alone. */
std::string effect_file_problem(const fs::path& dir, const std::string& rel) {
    std::error_code ec;
    const uintmax_t size = fs::file_size(dir / fs::u8path(rel), ec);
    if (ec || size < CONTENT_EFFECT_MIN || size > CONTENT_EFFECT_MAX)
        return "'" + rel + "' is " + std::to_string(ec ? 0 : size) + " B; an effect is 52 B to 20,480 B (0x5000), one "
               "EFEDAT entry";
    std::vector<uint8_t> b((size_t)size);
    std::ifstream in(dir / fs::u8path(rel), std::ios::binary);
    const std::string bad = in.read((char*)b.data(), (std::streamsize)size)
                                ? content_effect_header_problem(b.data(), b.size()) : "it cannot be read";
    return bad.empty() ? "" : "'" + rel + "': " + bad + "; the game's effect loader would read past it";
}

/* A move folder's fields f, resolved against the catalog (content_move_resolve), its effect file within one EFEDAT entry.
 * Problems point at the field of move.toml. */
void check_move(const ContentFields& f, const StockCatalog* stock, const fs::path& dir, const std::string& pack,
                const std::string& path, const std::string& key, std::vector<ContentProblem>& problems) {
    static const StockCatalog none;
    ContentMove mv;
    std::string field, why;
    if (content_move_resolve(f, stock ? *stock : none, &mv, &field, &why, key) < 0)
        return problems.push_back({pack, path, field, why});
    if (!mv.effect_file.empty()) {
        const std::string bad = effect_file_problem(dir, mv.effect_file);
        if (!bad.empty()) return problems.push_back({pack, path, "effect", bad});
    }
}

/* A [finisher] table on a Digimon's fields f (entry key: a stock Digimon's own finisher is its default): resolved
 * against the catalog (content_finisher_resolve), its effect file (relative to dir) within one EFEDAT entry. Problems
 * point at prefix + "finisher...". */
void check_finisher(const ContentFields& f, const StockCatalog* stock, const fs::path& dir, const std::string& pack,
                    const std::string& path, const std::string& prefix, std::vector<ContentProblem>& problems,
                    const std::string& key = "") {
    static const StockCatalog none;
    ContentFinisher fin;
    std::string field, why;
    const ContentValue* fkey = content_field(f, "finisher");
    if (fkey && fkey->is_string() && fkey->as_string().str.compare(0, 6, "stock:"))  /* a pack move is a regular one */
        return problems.push_back({pack, path, prefix + "finisher", quoted(fkey->as_string().str) +
                                   " is a pack move: a finisher is a stock finisher (stock:move/<name>, 58-112)"});
    const int r = content_finisher_resolve(f, stock ? *stock : none, &fin, &field, &why, key);
    if (r < 0) return problems.push_back({pack, path, prefix + field, why});
    if (r == 0 || !fin.effect.compare(0, 6, "stock:")) return;  /* a stock: effect key: an unknown key, said already */
    const std::string bad = effect_file_problem(dir, fin.effect);
    if (!bad.empty()) problems.push_back({pack, path, prefix + "finisher.effect", bad});
}

/* sleep_anim on a Digimon's fields f (entry key) against the animation table it is drawn with: a stock Digimon's own
 * model, whatever an override names (fill_slot keeps it); else a stock:model key's (its lender's bones) or a model
 * file's (relative to dir; its skeleton's bones). The entry must exist, start an animation and end
 * (content_anim_ends): partnerTickSleep waits for its end with the clock stopped. Called only once the model's own
 * asset check passed (a listed, relative path within CONTENT_MODEL_MAX); the file is still read no further than that
 * cap. A stock model with no disc to read it from is unknown, never refused. A problem points at field, said with
 * suffix. */
/* A starter's move (content_starter_move) must be one of its moves; a problem points at prefix + "starter.move". */
void check_starter(const ContentFields& f, const StockCatalog* stock, const std::string& pack, const std::string& path,
                   const std::string& prefix, std::vector<ContentProblem>& problems) {
    const ContentValue* s = content_field(f, "starter");
    if (s && (s->is_table() || (s->is_boolean() && s->as_boolean()))) {  /* its move is a stock move for now */
        const ContentValue* moves = content_field(f, "moves");
        const bool given = s->is_table() && s->as_table().count("move");
        const ContentValue* want = given ? &s->as_table().at("move")
                                   : moves && moves->is_array() && !moves->as_array().empty() ? &moves->as_array()[0]
                                                                                              : nullptr;
        if (want && want->is_string() && want->as_string().str.compare(0, 6, "stock:"))
            return problems.push_back({pack, path, prefix + (given ? "starter.move" : "starter"),
                                       quoted(want->as_string().str) + " is a pack move: a starter's move is a stock "
                                       "move until a later phase"});
    }
    if (!s || !s->is_table() || !s->as_table().count("move")) return;
    int index = -1;
    content_starter_move(f, stock, &index);
    if (index >= 0) return;
    const ContentValue& m = s->as_table().at("move");
    problems.push_back({pack, path, prefix + "starter.move",
                        (m.is_integer() ? std::to_string(m.as_integer()) : quoted(m.is_string() ? m.as_string().str : ""))
                            + " is not one of its moves"});
}

void check_sleep_anim(const ContentFields& f, const StockCatalog* stock, const fs::path& dir, const std::string& key,
                      const std::string& pack, const std::string& path, const std::string& field,
                      const std::string& suffix, std::vector<ContentProblem>& problems) {
    const ContentValue* s = content_field(f, "sleep_anim");
    const ContentValue* m = content_field(f, "model");
    if (!s || !s->is_integer()) return;
    const std::string DIGI = "stock:digimon/", MODEL = "stock:model/";
    const bool stock_key = !key.compare(0, DIGI.size(), DIGI);
    const bool stock_model = m && m->is_string() && !m->as_string().str.compare(0, MODEL.size(), MODEL);
    std::vector<uint8_t> b;
    std::string rel;
    int bones = 0;
    if (stock_key || stock_model) {
        if (!stock || !stock->model_bytes) return;  /* no disc: unknown */
        const auto& d = stock->digimon;
        int di = -1, mi = -1;
        if (stock_key) {
            const auto it = std::find(d.begin(), d.end(), key.substr(DIGI.size()));
            di = it == d.end() ? -1 : (int)(it - d.begin());
            mi = di >= 0 && (size_t)di < stock->digimon_model.size() ? stock->digimon_model[di] : -1;
        } else {
            const auto& names = stock->models;
            const auto it = std::find(names.begin(), names.end(), m->as_string().str.substr(MODEL.size()));
            mi = it == names.end() ? -1 : (int)(it - names.begin());
            for (size_t i = 0; mi >= 0 && i < stock->digimon_model.size() && di < 0; ++i)  /* its lender: model_donor */
                if (stock->digimon_model[i] == mi) di = (int)i;
        }
        if (mi < 0 || di < 0 || (size_t)di >= stock->digimon_bones.size() || !stock->model_bytes(mi, &b)) return;
        rel = MODEL + stock->models[mi];
        bones = stock->digimon_bones[di];
    } else if (m && m->is_string()) {  /* the path the model's asset check resolved and passed */
        rel = m->as_string().str;
        const fs::path file = dir / fs::u8path(rel);
        std::error_code ec;
        const uintmax_t size = fs::file_size(file, ec);
        b.assign(ec || size > CONTENT_MODEL_MAX ? 0 : (size_t)size, 0);
        std::ifstream in(file, std::ios::binary);
        if (!b.empty() && !in.read(reinterpret_cast<char*>(b.data()), (std::streamsize)b.size())) b.clear();
        const ContentValue* sk = content_field(f, "skeleton");
        bones = sk && sk->is_array() ? (int)std::min<size_t>(sk->as_array().size(), 34) : 0;  /* fill_slot's count */
    } else {
        return;
    }
    const std::string name = quoted(std::as_const(rel));  /* the file's name, not std::quoted */
    const long long id = s->as_integer();
    const int slots = content_mmd_move_slots(b.data(), b.size());
    if (slots < 0)
        return problems.push_back({pack, path, field, "the animation table of " + name + " cannot be read" + suffix});
    const int n = slots + 0x2E;
    std::string why;
    if (id >= n) {
        why = name + " has " + std::to_string(n) + " animations (0 to " + std::to_string(n - 1) + "): no entry " +
              std::to_string(id);
    } else {
        const uint32_t table = b[4] | b[5] << 8 | b[6] << 16 | (uint32_t)b[7] << 24;
        const int ends = content_anim_ends(b.data() + table, b.size() - table, (uint32_t)id, bones);
        if (ends == 0)
            why = name + "'s animation " + std::to_string(id) + " loops forever (an idle or a walk): sleep_anim must "
                  "name a one-shot animation, as bedtime waits for its end";
        else if (ends < 0)
            why = name + "'s animation " + std::to_string(id) + " is empty or cannot be read";
    }
    if (!why.empty()) problems.push_back({pack, path, field, why + suffix});
}

/* An item's checks beyond each field alone (docs/CONTENT.md, "Items"), on its fields f: an item.toml's, or an item's
 * merged with an [override]'s leaves. `here`: the fields this file or table sets (nullptr: all), and only those are
 * checked alone: the name and the description fit their boxes in pixels (content_text_width), the icon file (relative
 * to dir) is a 16 x 16 4-bit TIM (content_icon_problem), each [[effect]] passes content_effect_check. With `rules` (a
 * pack item), the merged fields are then checked as one item: one evolve at most, and only with use = "field" (an
 * evolution started in battle corrupts the fight, recon 5), a teach only with use = "field" too; then what loads but is
 * likely a mistake is warned, when this table set it. Problems and warnings point at prefix + field. */
void check_item(const ContentFields& f, const std::set<std::string>* here, bool rules, const fs::path& dir,
                const std::string& pack, const std::string& path, const std::string& prefix,
                std::vector<ContentProblem>& problems, std::vector<ContentProblem>& warnings) {
    const auto set_here = [&](const char* k) { return !here || here->count(k) > 0; };
    const auto text = [&](const char* k) {
        const ContentValue* v = content_field(f, k);
        return v && v->is_string() ? v->as_string().str : std::string();
    };
    const size_t before = problems.size();
    for (const auto& [field, cap] : {std::pair<const char*, int>{"name", 96}, {"description", 244}}) {
        uint8_t game[64];
        ContentError err;
        if (!set_here(field) || content_text_to_game(text(field).c_str(), game, sizeof game, &err) < 0) continue;
        const int px = content_text_width(game, sizeof game);
        if (px > cap)
            problems.push_back({pack, path, prefix + field, std::to_string(px) + " px wide in the game's font; at most " +
                                                                std::to_string(cap)});
    }
    if (set_here("icon") && !text("icon").empty()) {
        const std::string icon = text("icon");
        const std::vector<uint8_t> b = content_icon_file_head(dir / fs::u8path(icon));
        const std::string why = content_icon_problem(b.data(), b.size());
        if (!why.empty())
            problems.push_back({pack, path, prefix + "icon", quoted(icon) + " is not an item icon (a 16 x 16 4-bit TIM "
                                                                            "with one 16-colour CLUT row): " + why});
    }
    const ContentValue* effect = content_field(f, "effect");
    const ContentValue::array_type none;
    const auto& list = effect && effect->is_array() ? effect->as_array() : none;
    if (set_here("effect"))
        for (size_t i = 0; i < list.size(); ++i) {
            std::vector<std::string> why;
            content_effect_check(list[i], i, &why);
            for (const std::string& s : why) {
                const size_t colon = s.find(": ");
                problems.push_back({pack, path, prefix + s.substr(0, colon), s.substr(colon + 2)});
            }
        }
    const ContentValue* sold_at = content_field(f, "sold_at");
    const bool sold = sold_at && sold_at->is_array() && !sold_at->as_array().empty();
    if (rules && sold && set_here("sold_at")) {
        const std::vector<std::string>& shops = content_stock_shops();
        for (size_t i = 0; i < sold_at->as_array().size(); ++i) {
            const std::string& k = sold_at->as_array()[i].as_string().str;
            if (k.compare(0, 11, "stock:shop/") || std::find(shops.begin(), shops.end(), k.substr(11)) == shops.end())
                problems.push_back({pack, path, prefix + "sold_at[" + std::to_string(i) + "]",
                                    "unknown shop key " + quoted(k)});
        }
    }
    if (!rules || problems.size() != before) return;
    const std::string use = text("use");
    const auto type = [&](size_t i) { return list[i].as_table().at("type").as_string().str; };
    bool food = false;
    for (size_t i = 0; i < list.size(); ++i) food |= type(i) == "food";
    for (size_t i = 0, evolves = 0; i < list.size(); ++i) {
        const std::string at = prefix + "effect[" + std::to_string(i) + "]";
        if (type(i) == "teach" && use != "field")
            problems.push_back({pack, path, at, "a teach effect needs use = \"field\" (this item's use is \"" + use +
                                                    "\")"});
        if (type(i) != "evolve") continue;
        if (use != "field")
            problems.push_back({pack, path, at, "an evolve effect needs use = \"field\" (this item's use is \"" + use +
                                                    "\")"});
        if (++evolves > 1) problems.push_back({pack, path, at, "one evolve effect at most"});
        /* food's hunger work (partnerHandleFoodFeed's) would run on a partner already set to evolve */
        if (food) problems.push_back({pack, path, at, "evolve: an item cannot also have a food effect"});
    }
    if (problems.size() != before) return;
    if (set_here("use") || set_here("effect")) {
        if (use == "none" && !list.empty())
            warnings.push_back({pack, path, prefix + "use", "\"none\" with effects: they are never used"});
        if (use != "none" && list.empty())
            warnings.push_back({pack, path, prefix + "use", "\"" + use + "\" with no effects: using it does nothing"});
        for (size_t i = 0; i < list.size(); ++i) {
            const std::string at = prefix + "effect[" + std::to_string(i) + "]";
            if ((use == "battle" || use == "both") && (type(i) == "stat" || type(i) == "food"))
                warnings.push_back({pack, path, at, "a " + type(i) + " effect does nothing in battle"});
            const ContentValue* status = get(list[i], "status");
            if (use == "field" && type(i) == "cure" && status && status->as_boolean())
                warnings.push_back({pack, path, at + ".status", "only cured in battle, and this item is used only in "
                                                                "the field"});
        }
    }
    if (set_here("sort") && text("sort") == "food")
        warnings.push_back({pack, path, prefix + "sort", "sorted as misc: a pack item cannot be fishing bait"});
    const auto number = [&](const char* k) {
        const ContentValue* v = content_field(f, k);
        return v && v->is_integer() ? v->as_integer() : 0;
    };
    if (sold && (set_here("price") || set_here("sold_at"))) {
        if (number("price") == 0) warnings.push_back({pack, path, prefix + "price", "free in the shop"});
        if (number("price") > 9999) warnings.push_back({pack, path, prefix + "price", "the shop prints 4 digits"});
    }
    if (set_here("merit_price") && number("merit_price") > 9999)
        warnings.push_back({pack, path, prefix + "merit_price", "the shop prints 4 digits"});
}

/* An [override."stock:item/<name>"]'s rules beyond check_item (stock is the catalog, may be nullptr): `use` may only
 * narrow the stock gate, read from the disc (StockCatalog::item_gates; a stock handler run where its gate never lets
 * it corrupts the fight or reads an overlay that is not loaded: an evolution item in battle, Various in the field;
 * recon 5, 10.2), and with no disc any value but "none" (which narrows every gate) is refused; when the table is
 * accepted, an icon or [[effect]] is warned as not applied (a stock item keeps its icon and its handler). */
void check_stock_item(const std::string& key, const std::vector<ContentLeaf>& leaves, const StockCatalog* stock,
                      const std::string& pack, const std::string& where, std::vector<ContentProblem>& problems,
                      std::vector<ContentProblem>& warnings) {
    const size_t before = problems.size();
    for (const ContentLeaf& l : leaves)
        if (l.field == "sold_at") problems.push_back({pack, "pack.toml", where + ".sold_at", "pack items only"});
    if (problems.size() != before) return;
    for (const ContentLeaf& l : leaves) {
        if (l.field != "use") continue;
        const std::string& use = l.value->as_string().str;
        if (use == "none") continue;  /* narrows every gate: no disc needed */
        int id = -1;
        if (stock) {
            const auto it = std::find(stock->items.begin(), stock->items.end(), key.substr(11));  /* "stock:item/" */
            id = it == stock->items.end() ? -1 : (int)(it - stock->items.begin());
        }
        if (id < 0 || (size_t)id >= stock->item_gates.size()) {
            problems.push_back({pack, "pack.toml", where + ".use", "its stock gate is read from the disc, and there is "
                                                                   "none, so use cannot be checked"});
            continue;
        }
        const int gate = stock->item_gates[id];
        const std::string g = gate == 0 ? "field" : gate == 1 ? "battle" : gate == 2 ? "both" : "none";
        if (gate != 2 && use != g && use != "none")
            problems.push_back({pack, "pack.toml", where + ".use",
                                "\"" + use + "\" widens the stock gate \"" + g + "\": a stock item's use may only "
                                "narrow it (here " + (g == "none" ? "none" : g + " or none") + ")"});
    }
    if (problems.size() != before) return;
    for (const ContentLeaf& l : leaves)
        if (l.field == "icon" || l.field == "effect")
            warnings.push_back({pack, "pack.toml", where + "." + l.field,
                                std::string("not applied: a stock item keeps its own ") +
                                    (l.field == "icon" ? "icon" : "handler")});
}

/* A map.toml's [[chest]] tables (key: its map key, whose folder name makes a chest's default flag). */
std::vector<MapChest> map_chests(const ContentValue& data, const std::string& key) {
    std::vector<MapChest> out;
    const ContentValue* list = get(data, "chest");
    const std::string folder = key.substr(key.find(":map/") + 5);
    for (size_t i = 0; list && i < list->as_array().size(); ++i) {
        const ContentValue& t = list->as_array()[i];
        const ContentValue* flag = get(t, "flag");
        const std::string name = get(t, "name")->as_string().str;
        out.push_back({name, get(t, "item")->as_string().str, flag ? flag->as_string().str : folder + "_" + name,
                       (int)get(t, "x")->as_integer(), (int)get(t, "z")->as_integer(), (int)get(t, "facing")->as_integer()});
    }
    return out;
}

/* A map.toml's [[pickup]] tables: once (the default) gets its flag, `<folder>_<name>` when none is named. */
std::vector<MapPickup> map_pickups(const ContentValue& data, const std::string& key) {
    std::vector<MapPickup> out;
    const ContentValue* list = get(data, "pickup");
    const std::string folder = key.substr(key.find(":map/") + 5);
    for (size_t i = 0; list && i < list->as_array().size(); ++i) {
        const ContentValue& t = list->as_array()[i];
        const ContentValue *flag = get(t, "flag"), *once = get(t, "once"), *chance = get(t, "chance");
        const std::string name = get(t, "name")->as_string().str;
        const bool o = !once || once->as_boolean();
        out.push_back({name, get(t, "item")->as_string().str, !o ? "" : flag ? flag->as_string().str : folder + "_" + name,
                       (int)get(t, "x")->as_integer(), (int)get(t, "z")->as_integer(), o,
                       chance ? (int)chance->as_integer() : 100});
    }
    return out;
}

/* A map.toml's [[shop]] tables: each good's price 0 when none is named (the item's own). */
std::vector<MapShop> map_shops(const ContentValue& data) {
    std::vector<MapShop> out;
    const ContentValue* list = get(data, "shop");
    for (size_t i = 0; list && i < list->as_array().size(); ++i) {
        const ContentValue& t = list->as_array()[i];
        MapShop s{get(t, "name")->as_string().str, {}};
        for (const ContentValue& g : get(t, "goods")->as_array()) {
            const ContentValue* price = get(g, "price");
            s.goods.push_back({get(g, "item")->as_string().str, price ? (int)price->as_integer() : 0});
        }
        out.push_back(s);
    }
    return out;
}

/* A map folder (docs/CONTENT.md, "Maps"): its three files beside map.toml, the built MAP and TFS within what loadMap
 * reads them into (GENERAL_BUFFER, 0x78800 B), and the rules across map.toml's fields. map.toml itself is checked. */
constexpr uintmax_t MAP_FILE_MAX = 0x78800;
void check_map(const ContentValue& data, const Pack& p, const std::string& dir, const std::string& key,
               std::vector<ContentProblem>& problems, std::vector<ContentProblem>& warnings) {
    const std::string path = dir + "map.toml";
    const auto bad = [&](const std::string& field, const std::string& m) { problems.push_back({p.folder, path, field, m}); };
    std::vector<uint8_t> built[2];  /* screen.map, screen.tfs */
    bool have[2] = {false, false};  /* each read: present and in size */
    for (const char* f : {"screen.map", "screen.tfs", "script.txt"}) {
        if (!p.files.count(dir + f)) {
            problems.push_back({p.folder, dir + f, "", std::string("missing: a map folder needs a ") + f});
            continue;
        }
        std::error_code ec;
        const fs::path at = fs::u8path(p.base) / fs::u8path(p.folder + "/" + dir + f);
        const uintmax_t size = fs::file_size(at, ec);
        if (ec || !std::strcmp(f, "script.txt")) continue;
        if (size > MAP_FILE_MAX) {
            problems.push_back({p.folder, dir + f, "", std::to_string(size) + " bytes: the game reads it into a " +
                                                           std::to_string(MAP_FILE_MAX) + " byte buffer (0x78800)"});
            continue;
        }
        std::ifstream in(at, std::ios::binary);
        built[f[7] == 't'].assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
        have[f[7] == 't'] = true;
    }
    /* What the game reads of them (content_map_shape): a file that is not a built MAP or TFS is never served. */
    MapShape shape;
    std::string why;
    const bool shaped = have[0] && content_map_shape(built[0].data(), built[0].size(), &shape).empty();
    if (have[0] && !(why = content_map_shape(built[0].data(), built[0].size(), &shape)).empty())
        problems.push_back({p.folder, dir + "screen.map", "", "not a built MAP: " + why});
    else if (have[0] && have[1] &&
             !(why = content_tfs_problem(built[1].data(), built[1].size(), shape.tiles)).empty())
        problems.push_back({p.folder, dir + "screen.tfs", "", "not this MAP's built TFS: " + why});
    const auto list = [&](const char* k) -> const ContentValue::array_type& {
        static const ContentValue::array_type none;
        const ContentValue* v = get(data, k);
        return v ? v->as_array() : none;
    };
    const auto text = [&](const ContentValue& t, const char* k) { return get(t, k)->as_string().str; };
    const auto stock = [](const std::string& k) { return !k.compare(0, 6, "stock:"); };
    std::map<std::string, size_t> arrivals;
    for (size_t i = 0; i < list("arrival").size(); ++i) {
        const auto [at, fresh] = arrivals.emplace(text(list("arrival")[i], "name"), i);
        if (!fresh)
            bad("arrival[" + std::to_string(i) + "].name", quoted(at->first) + " is also arrival[" +
                                                              std::to_string(at->second) + "]'s name");
    }
    std::map<long long, size_t> slots;
    for (size_t i = 0; i < list("exit").size(); ++i) {
        const ContentValue& x = list("exit")[i];
        const std::string at = "exit[" + std::to_string(i) + "]", to = text(x, "to"), arrival = text(x, "arrival");
        const auto [s, fresh] = slots.emplace(get(x, "slot")->as_integer(), i);
        if (!fresh) bad(at + ".slot", "warp slot " + std::to_string(s->first) + " is also exit[" + std::to_string(s->second) + "]'s");
        if (stock(to) && !(arrival.size() == 1 && arrival[0] >= '0' && arrival[0] <= '9'))
            bad(at + ".arrival", quoted(arrival) + " is not a stock exit number 0-9 (a stock screen has no named arrivals)");
        if (to == key && !arrivals.count(arrival))
            bad(at + ".arrival", quoted(arrival) + " is not an arrival of this screen");
    }
    for (size_t i = 0; i < list("entrance").size(); ++i) {
        const ContentValue& e = list("entrance")[i];
        const std::string at = "entrance[" + std::to_string(i) + "]";
        if (!stock(text(e, "host"))) bad(at + ".host", quoted(text(e, "host")) + " is not a stock screen (stock:map/<FILE>)");
        if (!arrivals.count(text(e, "to")))
            bad(at + ".to", quoted(text(e, "to")) + " is not an arrival of this screen");
    }
    if (const ContentValue* s = get(data, "save"); s && !stock(text(*s, "host")))
        bad("save.host", quoted(text(*s, "host")) + " is not a stock screen (stock:map/<FILE>)");
    /* A memory card never names a pack row (content_saves.cpp): a card made here names [save], else the first
     * entrance's host. */
    if (!get(data, "save") && list("entrance").empty())
        bad("save", "missing: a screen with no [[entrance]] needs a [save], the stock screen a memory card made on it "
                    "names");
    /* Chests (docs/CONTENT.md, "Chests and pickups"; docs/GAME.md 4.6): spawnChest walls the 4 x 4 cells x-2..x+1,
     * z-2..z+1 round its cell and opens from the cell 4 away on its facing, so those cells must be floor and the walls
     * must not cover an arrival's spawn, a warp cell, a record's place, a pickup's cell or another chest's walls or
     * opening cell. */
    const size_t before = problems.size();
    const std::vector<MapChest> chests = map_chests(data, key);
    struct Box { int tx, tz, ox, oz; };
    std::vector<Box> boxes;
    for (size_t i = 0; i < chests.size(); ++i) {
        const MapChest& c = chests[i];
        const std::string at = "chest[" + std::to_string(i) + "]";
        for (size_t j = 0; j < i; ++j) {
            if (chests[j].name == c.name) bad(at + ".name", quoted(c.name) + " is also chest[" + std::to_string(j) + "]'s name");
            else if (chests[j].flag == c.flag)
                bad(at + ".flag", "flag " + quoted(c.flag) + " is also chest[" + std::to_string(j) + "]'s");
        }
        if (c.flag.size() > 24 || !content_name_valid(c.flag))
            bad(at + ".flag", quoted(c.flag) + (get(list("chest")[i], "flag") ? "" : " (<folder>_<name>: map.toml names no flag)") +
                                  " is not a flag name: 1 to 24 of a-z, 0-9 and _");
        if (c.facing % 1024)
            bad(at + ".facing", std::to_string(c.facing) + " is not 0, 1024, 2048 or 3072: the side it opens from would be "
                                                           "inside its own walls");
        const int tx = c.x / 100 + 50 - (c.x < 0), tz = 50 - c.z / 100 - (c.z > 0);  /* getModelTile (GAME.md 3.10) */
        boxes.push_back({tx, tz, tx + (c.facing == 1024 ? -4 : c.facing == 3072 ? 4 : 0),
                         tz + (c.facing == 0 ? 4 : c.facing == 2048 ? -4 : 0)});
    }
    /* Pickups: each on its own cell (the wrap that sets a flag knows a taken pickup by its cell), a flag no chest or
     * other pickup has, `chance` only on a pickup that comes back and `flag` only on a once one. */
    const std::vector<MapPickup> pickups = map_pickups(data, key);
    for (size_t i = 0; i < pickups.size(); ++i) {
        const MapPickup& q = pickups[i];
        const ContentValue& t = list("pickup")[i];
        const std::string at = "pickup[" + std::to_string(i) + "]";
        if (q.once && get(t, "chance"))
            bad(at + ".chance", "only with once = false: a once pickup stands until it is picked up");
        if (!q.once && get(t, "flag")) bad(at + ".flag", "only with once = true: a pickup with once = false sets no flag");
        const auto cell = content_pickup_cell(q.x, q.z);
        std::string twin;  /* a clash already said: no flag message on top */
        for (size_t j = 0; j < i && twin.empty(); ++j)
            if (pickups[j].name == q.name)
                bad(at + ".name", twin = quoted(q.name) + " is also pickup[" + std::to_string(j) + "]'s name");
            else if (content_pickup_cell(pickups[j].x, pickups[j].z) == cell)
                bad(at, twin = "its cell [" + std::to_string(cell.first) + ", " + std::to_string(cell.second) +
                               "] is also pickup[" + std::to_string(j) + "]'s");
        if (!q.once || !twin.empty()) continue;
        for (size_t j = 0; j < chests.size() && twin.empty(); ++j)
            if (chests[j].flag == q.flag) twin = "chest[" + std::to_string(j) + "]'s";
        for (size_t j = 0; j < i && twin.empty(); ++j)
            if (pickups[j].flag == q.flag) twin = "pickup[" + std::to_string(j) + "]'s";
        if (!twin.empty()) bad(at + ".flag", "flag " + quoted(q.flag) + " is also " + twin);
        else if (q.flag.size() > 24 || !content_name_valid(q.flag))
            bad(at + ".flag", quoted(q.flag) + (get(t, "flag") ? "" : " (<folder>_<name>: map.toml names no flag)") +
                                  " is not a flag name: 1 to 24 of a-z, 0-9 and _");
    }
    /* Shops: one name each, and an item once a shop (its arena price word holds one price while the list is open). */
    const std::vector<MapShop> shops = map_shops(data);
    for (size_t i = 0; i < shops.size(); ++i) {
        const std::string at = "shop[" + std::to_string(i) + "]";
        for (size_t j = 0; j < i; ++j)
            if (shops[j].name == shops[i].name)
                bad(at + ".name", quoted(shops[i].name) + " is also shop[" + std::to_string(j) + "]'s name");
        const auto& g = shops[i].goods;
        for (size_t k = 0; k < g.size(); ++k) {
            if (g[k].second > 9999)  /* as an item's sold_at price */
                warnings.push_back({p.folder, path, at + ".goods[" + std::to_string(k) + "].price",
                                    "the shop prints 4 digits"});
            for (size_t j = 0; j < k; ++j)
                if (g[j].first == g[k].first) {
                    bad(at + ".goods[" + std::to_string(k) + "].item", quoted(g[k].first) + " is also goods[" +
                                                                         std::to_string(j) + "]'s: one item has one price a shop");
                    break;
                }
        }
    }
    if (!shaped || problems.size() != before) return;
    const uint8_t* col = built[0].data() + shape.collision;
    const auto cell_of = [](long long x, long long z) { return std::make_pair((int)(x / 100 + 50 - (x < 0)), (int)(50 - z / 100 - (z > 0))); };
    const auto cell_text = [](int x, int z) { return "[" + std::to_string(x) + ", " + std::to_string(z) + "]"; };
    std::map<std::pair<int, int>, std::string> keep;  /* cells the walls must not cover, and whose */
    for (size_t i = 0; i < list("arrival").size(); ++i)
        keep.emplace(cell_of(get(list("arrival")[i], "x")->as_integer(), get(list("arrival")[i], "z")->as_integer()),
                     "arrival[" + std::to_string(i) + "]'s spawn");
    for (size_t i = 0; i < shape.record_at.size(); ++i) {
        const uint32_t r = shape.record_at[i];
        keep.emplace(cell_of((int16_t)(built[0][r + 4] | built[0][r + 5] << 8), (int16_t)(built[0][r + 8] | built[0][r + 9] << 8)),
                     "record " + std::to_string(i) + "'s place");
    }
    for (size_t i = 0; i < pickups.size(); ++i)
        keep.emplace(content_pickup_cell(pickups[i].x, pickups[i].z), "pickup[" + std::to_string(i) + "]'s place");
    for (size_t i = 0; i < boxes.size(); ++i) {
        const Box& b = boxes[i];
        const std::string at = "chest[" + std::to_string(i) + "]";
        if (b.tx < 2 || b.tx > 98 || b.tz < 2 || b.tz > 98 || b.ox < 0 || b.ox > 99 || b.oz < 0 || b.oz > 99) {
            bad(at, "its cells run off the 100 x 100 grid (cell " + cell_text(b.tx, b.tz) + ")");
            continue;
        }
        std::string why;
        for (int pass = 0; pass < 2; ++pass)  /* what the walls would cover first, then floor */
            for (int z = b.tz - 2; z <= b.tz + 1 && why.empty(); ++z)
                for (int x = b.tx - 2; x <= b.tx + 1 && why.empty(); ++x) {
                    const int v = col[x + z * 100];
                    const auto k = keep.find({x, z});
                    if (pass && v)
                        why = "its walls would cover cell " + cell_text(x, z) + ", which is not floor (collision " +
                              std::to_string(v) + ")";
                    else if (pass) continue;
                    else if (k != keep.end()) why = "its walls cover " + k->second + " (cell " + cell_text(x, z) + ")";
                    else if (v >= 110 && v <= 119) why = "its walls cover warp cell " + cell_text(x, z);
                    for (size_t j = 0; j < boxes.size() && why.empty(); ++j)
                        if (j != i && boxes[j].ox == x && boxes[j].oz == z)
                            why = "its walls cover chest[" + std::to_string(j) + "]'s opening cell " + cell_text(x, z);
                    for (size_t j = 0; j < i && why.empty(); ++j)  /* reported once, on the later chest */
                        if (x >= boxes[j].tx - 2 && x <= boxes[j].tx + 1 && z >= boxes[j].tz - 2 && z <= boxes[j].tz + 1)
                            why = "its walls cover chest[" + std::to_string(j) + "]'s walls (cell " + cell_text(x, z) + ")";
                }
        if (why.empty() && col[b.ox + b.oz * 100])
            why = "the cell it opens from, " + cell_text(b.ox, b.oz) + ", is not floor (collision " +
                  std::to_string(col[b.ox + b.oz * 100]) + ")";
        if (!why.empty()) bad(at, why);
    }
    for (size_t i = 0; i < pickups.size(); ++i) {  /* x and z keep the cell on the grid (the schema's range) */
        const auto [cx, cz] = content_pickup_cell(pickups[i].x, pickups[i].z);
        if (const int v = col[cx + cz * 100])
            bad("pickup[" + std::to_string(i) + "]", "its cell " + cell_text(cx, cz) + " is not floor (collision " +
                                                       std::to_string(v) + ")");
    }
}

/* Conflicts between folders' entrances (both named): the same host and slot, cells on the same host. Refuses every
 * folder holding one, whole, before keys are checked (its referrers then fall with it). Linear in the cells: a map of
 * the first owner of each slot and cell. */
void refuse_entrance_conflicts(std::vector<ContentEntry>& found, std::vector<ContentProblem>& problems) {
    using Spot = std::pair<size_t, size_t>;  /* entry, entrance */
    std::map<std::pair<std::string, long long>, Spot> slot_owner, cell_owner;  /* (host, slot), (host, cell) */
    std::set<std::pair<Spot, Spot>> said;
    std::map<Spot, std::vector<std::string>> why;
    const auto name = [&](const Spot& s) { return found[s.first].key + " entrance[" + std::to_string(s.second) + "]"; };
    const auto clash = [&](const Spot& a, const Spot& b, const std::string& what) {  /* a came first */
        if (!said.insert({a, b}).second) return;
        why[a].push_back(what + " " + name(b));
        why[b].push_back(what + " " + name(a));
    };
    for (size_t n = 0; n < found.size(); ++n) {
        if (std::strcmp(found[n].type->type, "map")) continue;
        const ContentValue* list = get(found[n].data, "entrance");
        for (size_t i = 0; list && i < list->as_array().size(); ++i) {
            const ContentValue& e = list->as_array()[i];
            const Spot me{n, i};
            const std::string host = get(e, "host")->as_string().str;
            const long long slot = get(e, "slot")->as_integer();
            const auto owner = slot_owner.emplace(std::make_pair(host, slot), me);
            if (!owner.second) clash(owner.first->second, me, "slot " + std::to_string(slot) + " of " + host + " is also taken by");
            for (const ContentValue& c : get(e, "cells")->as_array()) {
                const long long cell = c.as_array()[0].as_integer() * 100 + c.as_array()[1].as_integer();
                const auto at = cell_owner.emplace(std::make_pair(host, cell), me);
                if (!at.second && at.first->second != me)
                    clash(at.first->second, me, "cell [" + std::to_string(cell / 100) + ", " + std::to_string(cell % 100) +
                                                    "] of " + host + " is also a door cell of");
            }
        }
    }
    std::set<size_t> refused;
    for (const auto& [spot, lines] : why) {
        for (const std::string& m : lines)
            problems.push_back(entry_problem(found[spot.first], "entrance[" + std::to_string(spot.second) + "]", m));
        refused.insert(spot.first);
    }
    size_t at = 0;
    found.erase(std::remove_if(found.begin(), found.end(), [&](const ContentEntry&) { return refused.count(at++) > 0; }),
                found.end());
}

/* A Digimon's model file size and bone count, as the heap estimate weighs them (tools/gen_factory.py heap_estimate),
 * the way check_sleep_anim resolves a model: false when unknown (no disc, or a key not found). */
/* The rung run in game: row 250's MetalEtemon and two Fugamon, 38,296 B of the heap left free (docs/GAME.md 3.11). Not
 * Vice's 152,000, gen_factory.py's HEAP_BUDGET for the factory's own art. */
constexpr uint32_t CAST_HEAP_MAX = 177574;
bool model_weight(const std::string& key, const std::vector<ContentEntry>& found, const StockCatalog* st,
                  uint64_t* bytes, int* bones) {
    if (!st || st->model_extents.size() != st->models.size() || st->digimon_bones.empty()) return false;
    const std::string DIGI = "stock:digimon/", MODEL = "stock:model/";
    int di = -1, mi = -1;
    if (!key.compare(0, DIGI.size(), DIGI)) {
        const auto it = std::find(st->digimon.begin(), st->digimon.end(), key.substr(DIGI.size()));
        di = it == st->digimon.end() ? -1 : (int)(it - st->digimon.begin());
        mi = di >= 0 && (size_t)di < st->digimon_model.size() ? st->digimon_model[di] : -1;
    } else {
        const auto e = std::find_if(found.begin(), found.end(), [&](const ContentEntry& x) { return x.key == key; });
        if (e == found.end()) return false;
        const ContentFields f = content_fields(*e);
        const ContentValue* m = content_field(f, "model");
        if (!m || !m->is_string()) return false;
        const std::string rel = m->as_string().str;
        if (rel.compare(0, MODEL.size(), MODEL)) {  /* its own file: fill_slot's bone count */
            std::error_code ec;
            *bytes = fs::file_size(fs::u8path(e->root + "/" + e->folder) / fs::u8path(rel), ec);
            const ContentValue* sk = content_field(f, "skeleton");
            *bones = sk && sk->is_array() ? (int)std::min<size_t>(sk->as_array().size(), 34) : 0;
            return !ec;
        }
        const auto it = std::find(st->models.begin(), st->models.end(), rel.substr(MODEL.size()));
        mi = it == st->models.end() ? -1 : (int)(it - st->models.begin());
        for (size_t i = 0; mi >= 0 && i < st->digimon_model.size() && di < 0; ++i)  /* its lender */
            if (st->digimon_model[i] == mi) di = (int)i;
    }
    if (mi < 0 || di < 0 || (size_t)di >= st->digimon_bones.size()) return false;
    *bytes = st->model_extents[(size_t)mi].second;
    *bones = st->digimon_bones[(size_t)di];
    return true;
}

/* A [[character]]'s `moves` against its species (Part 9 Phase B), with a disc: each stock move in its move list (a pack
 * Digimon's own `moves`, else the disc's row), and for a stock-model species each pack move one it can learn
 * (content_move_learnable). A key nothing resolves is stage 4's. A species whose `moves`, `model` or `effect_type` an
 * admitted pack's [override] sets (`overridden`) is not checked: overrides merge at stage 5, after a map can still be
 * refused (stage 4 resolves its referrers and the script call table already holds it), so the row and type checked here
 * would not be the ones served; the serve then reads the live row and the fight's lend checks each move again, the
 * floor. */
void check_character_moves(const MapCharacter& c, const std::string& at, const std::vector<ContentEntry>& found,
                           const StockCatalog& st, const std::set<std::string>& overridden,
                           const std::function<void(const std::string&, const std::string&)>& bad) {
    if (overridden.count(c.digimon)) return;
    const auto entry = [&](const std::string& key) -> const ContentEntry* {
        for (const ContentEntry& e : found)
            if (e.key == key) return &e;
        return nullptr;
    };
    const auto stock_id = [](const std::vector<std::string>& names, const std::string& key, size_t pre) {
        const auto it = std::find(names.begin(), names.end(), key.substr(std::min(pre, key.size())));
        return it == names.end() ? -1 : (int)(it - names.begin());
    };
    const ContentEntry* d = entry(c.digimon);
    const ContentFields f = d ? content_fields(*d) : ContentFields{};
    const int sid = c.digimon.compare(0, 14, "stock:digimon/") ? -1 : stock_id(st.digimon, c.digimon, 14);
    std::vector<int> row;
    if (const ContentValue* m = content_field(f, "moves")) {
        for (const ContentValue& v : m->as_array())
            if (v.is_integer()) row.push_back((int)v.as_integer());
            else if (!v.as_string().str.compare(0, 11, "stock:move/")) row.push_back(stock_id(st.moves, v.as_string().str, 11));
    } else if (sid >= 0 && (size_t)sid < st.digimon_moves.size()) {
        for (const uint8_t b : st.digimon_moves[(size_t)sid])
            if (b != 0xFF) row.push_back(b);
    } else {
        return;
    }
    const ContentValue* model = content_field(f, "model");
    const bool stock_model = !d || (model && model->is_string() && !model->as_string().str.compare(0, 12, "stock:model/"));
    uint8_t live[16];
    std::fill(live, live + 16, 0xFF);
    std::copy_n(row.begin(), std::min<size_t>(row.size(), 16), live);
    for (size_t j = 0; j < c.moves.size(); ++j) {
        const std::string& k = c.moves[j], field = at + ".moves[" + std::to_string(j) + "]";
        if (!k.compare(0, 6, "stock:")) {
            const int id = stock_id(st.moves, k, 11);
            if (k.compare(0, 11, "stock:move/") || id < 0 || std::find(row.begin(), row.end(), id) == row.end())
                bad(field, quoted(k) + " is not in " + c.digimon + "'s move list");
            continue;
        }
        const ContentEntry* me = entry(k);
        ContentMove mv;
        std::string mfield, why;
        if (!me || !stock_model || content_move_resolve(content_fields(*me), st, &mv, &mfield, &why, k) < 0) continue;
        ContentRegistry one;  /* the rule reads the move's folder and the Digimon's own fields: nothing else is loaded yet */
        one.entries.emplace(k, *me);
        if (d) one.entries.emplace(d->key, *d);
        if (!content_move_learnable(one, st, mv, sid, live, INT_MIN, c.digimon.c_str()))
            bad(field, quoted(k) + " is a move " + c.digimon + " cannot learn (the learner rule)");
    }
}

/* Casts (docs/CONTENT.md, "Characters and fights"), once every pack's entries are read so a character may name any
 * pack's Digimon: each [[character]]'s name and record once, its record in screen.map, at most 4 species among the
 * records, the row's MAPHEAD section within CONTENT_MAP_SECTION_MAX, and the model heap estimate of what can stand
 * together within CAST_HEAP_MAX (needs the disc: without it a screen with characters is warned about, not refused). A
 * key that resolves nowhere is stage 4's (its `digimon` is a reference). Refuses the folder whole, before its script's
 * uses reach the call table. */
void refuse_casts(std::vector<ContentEntry>& found, const StockCatalog* st, const std::set<std::string>& overridden,
                  std::vector<ContentProblem>& problems, std::vector<ContentProblem>& warnings) {
    std::set<std::string> refused;
    for (const ContentEntry& e : found) {
        if (std::strcmp(e.type->type, "map")) continue;
        const std::vector<MapCharacter> chars = content_map_characters(e);
        std::ifstream in(fs::u8path(content_map_files(e).map_path), std::ios::binary);
        const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        MapShape shape;
        if (!content_map_shape(b.data(), b.size(), &shape).empty()) continue;  /* check_map refused it */
        const size_t before = problems.size();
        const auto bad = [&](const std::string& field, const std::string& m) {
            problems.push_back(entry_problem(e, field, m));
        };
        std::vector<std::string> keys;  /* each record's Digimon */
        for (int16_t t : shape.record_types)
            keys.push_back(t >= 0 && (size_t)t < (st ? st->digimon.size() : 0) ? "stock:digimon/" + st->digimon[(size_t)t]
                                                                                 : "stock type " + std::to_string(t));
        for (size_t i = 0; i < chars.size(); ++i) {
            const std::string at = "character[" + std::to_string(i) + "]";
            for (size_t j = 0; j < i; ++j) {
                if (chars[j].name == chars[i].name)
                    bad(at + ".name", quoted(chars[i].name) + " is also character[" + std::to_string(j) + "]'s name");
                if (chars[j].record == chars[i].record)
                    bad(at + ".record", "record " + std::to_string(chars[i].record) + " is also character[" +
                                            std::to_string(j) + "]'s");
            }
            if ((size_t)chars[i].record >= keys.size())
                bad(at + ".record", "screen.map has no record " + std::to_string(chars[i].record) + " (it has " +
                                        std::to_string(keys.size()) +
                                        (keys.empty() ? ")" : ", 0-" + std::to_string(keys.size() - 1) + ")"));
            else
                keys[(size_t)chars[i].record] = chars[i].digimon;
            if (st && !st->digimon_moves.empty()) check_character_moves(chars[i], at, found, *st, overridden, bad);
        }
        if (problems.size() == before) {
            std::vector<std::string> species;
            for (const std::string& k : keys)
                if (std::find(species.begin(), species.end(), k) == species.end()) species.push_back(k);
            std::string why;
            std::vector<uint8_t> sec;
            const auto value = [&](const MapCharacter& c) {  /* one number per key: only the sizes matter here */
                return (int)(std::find(species.begin(), species.end(), c.digimon) - species.begin()) + 1000;
            };
            std::vector<std::string> flags;  /* one id per flag name: the IFs group by condition, so sizes depend on it */
            const auto flag_id = [&](const std::string& n) {
                if (std::find(flags.begin(), flags.end(), n) == flags.end()) flags.push_back(n);
                return CALL_BAND + (int)(std::find(flags.begin(), flags.end(), n) - flags.begin());
            };
            const std::vector<MapPlace> recs = content_map_places(e, shape, value, flag_id, &why);
            if (species.size() > 4)
                bad("character", "the cast has " + std::to_string(species.size()) +
                                     " species: at most 4 share a screen (docs/GAME.md 5.5)");
            else if (!why.empty() || !(why = content_map_section(239, 241, 0x65A8, 0, 0, recs, &sec)).empty())
                bad("character", why);
            /* What can stand together: each distinct `when` condition (flag <name>, trigger <n>) is one boolean and
             * `not` its negation; the estimate is the heaviest over every assignment (at most 2^8: 8 records). */
            std::vector<std::string> conds(keys.size());  /* per record: "" always, else its `when` */
            for (const MapCharacter& c : chars)
                if ((size_t)c.record < keys.size()) conds[(size_t)c.record] = c.when;
            const auto base = [](const std::string& w) { return w.compare(0, 4, "not ") ? w : w.substr(4); };
            std::vector<std::string> vars;
            for (const std::string& w : conds)
                if (!w.empty() && std::find(vars.begin(), vars.end(), base(w)) == vars.end()) vars.push_back(base(w));
            std::vector<uint64_t> sizes(keys.size());
            std::vector<int> boneses(keys.size());
            bool known = true;       /* false: a key stage 4 refuses */
            for (size_t i = 0; i < keys.size() && known; ++i)
                known = model_weight(keys[i], found, st, &sizes[i], &boneses[i]);
            uint64_t heap = 0;
            for (uint32_t mask = 0; known && mask < (1u << vars.size()); ++mask) {
                uint64_t h = 0x4800;  /* the texture buffer loading takes (model.c:3299) */
                std::vector<std::string> loaded;
                for (size_t i = 0; i < keys.size(); ++i) {
                    if (!conds[i].empty()) {
                        const size_t v = (size_t)(std::find(vars.begin(), vars.end(), base(conds[i])) - vars.begin());
                        if ((((mask >> v) & 1) != 0) == (conds[i] != base(conds[i]))) continue;  /* not standing */
                    }
                    h += (uint64_t)boneses[i] * (0x88 + 0x52);  /* per placed Digimon (model.c:2815, 2829-2830) */
                    if (std::find(loaded.begin(), loaded.end(), keys[i]) == loaded.end()) {
                        loaded.push_back(keys[i]);
                        h += (sizes[i] + 2047) / 2048 * 2048;  /* each species' model in whole sectors (model.c:3409) */
                    }
                }
                heap = std::max(heap, h);
            }
            const bool disc = st && !st->digimon_bones.empty() && st->model_extents.size() == st->models.size();
            if (problems.size() == before && disc && known && heap > CAST_HEAP_MAX)
                bad("character", "the cast's model heap estimate is " + std::to_string(heap) + " B: at most " +
                                     std::to_string(CAST_HEAP_MAX) + " (docs/GAME.md 3.11)");
            if (problems.size() == before && !disc && !chars.empty())
                warnings.push_back(entry_problem(e, "character", "the model heap estimate needs the disc: not checked"));
        }
        if (problems.size() != before) refused.insert(e.key);
    }
    found.erase(std::remove_if(found.begin(), found.end(), [&](const ContentEntry& e) { return refused.count(e.key) > 0; }),
                found.end());
}

/* A problem of a map folder's script.txt. */
ContentProblem script_problem(const ContentEntry& e, const std::string& message) {
    ContentProblem p = entry_problem(e, "", message);
    p.path = p.path.substr(0, p.path.rfind('/') + 1) + "script.txt";
    return p;
}

/* The names an [[effect]] list's set_var effects set, each with where it is ("<where> effect[<n>]"); a table its own
 * check refuses names none. */
void set_var_names(const ContentValue* list, const std::string& where,
                   std::vector<std::pair<std::string, std::string>>* out) {
    if (!list || !list->is_array()) return;
    for (size_t i = 0; i < list->as_array().size(); ++i) {
        const ContentValue& t = list->as_array()[i];
        std::vector<std::string> bad;
        if (!t.is_table()) continue;
        content_effect_check(t, i, &bad);
        if (bad.empty() && t.as_table().at("type").as_string().str == "set_var")
            out->push_back({t.as_table().at("name").as_string().str, where + " effect[" + std::to_string(i) + "]"});
    }
}

/* Pack flags and variables (docs/CONTENT.md, "Pack flags and variables"), checked here so a script's `set var` always
 * finds a row and its `set flag` a bit. Rows are taken first come in play, so every pack's item set_var names (its own
 * and its overrides', at most CONTENT_VAR_PER_PACK a pack) are counted first, whatever the load order; then, per pack
 * in load order, the variable names its scripts add. A name used as a flag and as a variable refuses the folder whose
 * script names it second, both places named. A pack whose scripts and items use more than CONTENT_VAR_PER_PACK
 * variable names, or whose scripts' variables would take the count past CONTENT_VAR_ROWS, or whose scripts' flags
 * would take the flags past CONTENT_FLAG_MAX (FLAG_BITS: flags take no row), has its maps refused (its items stay).
 * Then the call table, from the scripts left in load order (a map that would take it past CALL_MAX entries is
 * refused); it numbers the flags' bits. uses: each compiled map's. */
void refuse_storage(std::vector<ContentEntry>& found, const std::vector<Pack*>& admitted,
                    const std::map<std::string, std::vector<CallUse>>& uses, std::vector<ContentProblem>& problems,
                    std::vector<CallEntry>* calls) {
    std::set<std::string> refused;  /* map keys */
    std::vector<std::vector<std::pair<std::string, std::string>>> vars(admitted.size());  /* items': (name, where) */
    size_t total = 0, flags = 0;  /* variable rows, flag bits */
    for (size_t pi = 0; pi < admitted.size(); ++pi) {
        const Pack& p = *admitted[pi];
        for (const ContentEntry& e : found)
            if (e.pack == p.id && !std::strcmp(e.type->type, "item"))
                set_var_names(get(e.data, "effect"), entry_problem(e, "", "").path, &vars[pi]);
        if (const ContentValue* ov = get(p.root, "override"); ov && ov->is_table())
            for (const auto& [key, t] : ov->as_table())
                if (t.is_table()) set_var_names(get(t, "effect"), "pack.toml override.\"" + key + "\"", &vars[pi]);
        std::set<std::string> distinct;
        for (const auto& v : vars[pi]) distinct.insert(v.first);
        total += std::min<size_t>(distinct.size(), CONTENT_VAR_PER_PACK);
    }
    for (size_t pi = 0; pi < admitted.size(); ++pi) {
        const Pack& p = *admitted[pi];
        std::map<std::string, std::pair<bool, std::string>> names;  /* name -> (a flag, where it is first named) */
        for (const auto& [name, where] : vars[pi]) names.emplace(name, std::make_pair(false, where));
        const size_t item_names = names.size();
        bool scripted = false;
        for (const ContentEntry& e : found) {
            if (e.pack != p.id || std::strcmp(e.type->type, "map")) continue;
            auto mine = names;
            const std::string file = script_problem(e, "").path;
            for (const CallUse& u : uses.at(e.key)) {  /* line 0: map.toml's (a [[character]]'s `when`, a chest's flag) */
                if (u.kind == CallKind::Teach || u.kind == CallKind::Knows) continue;  /* a move key, no name */
                const bool flag = u.kind == CallKind::Flag;
                const std::string where = u.line ? file + " line " + std::to_string(u.line)
                                                 : entry_problem(e, "", "").path + " " + u.field;
                const auto [it, fresh] = mine.emplace(u.var, std::make_pair(flag, where));
                if (fresh || it->second.first == flag) continue;
                const std::string m = "\"" + u.var + "\" is a " + (flag ? "flag" : "variable") + " here and a " +
                                      (flag ? "variable" : "flag") + " at " + it->second.second;
                problems.push_back(u.line ? script_problem(e, "line " + std::to_string(u.line) + ": " + m)
                                          : entry_problem(e, u.field, m));
                refused.insert(e.key);
                break;
            }
            if (refused.count(e.key)) continue;
            names = std::move(mine);
            scripted = scripted || !uses.at(e.key).empty();
        }
        const size_t f = (size_t)std::count_if(names.begin(), names.end(), [](const auto& kv) { return kv.second.first; });
        const size_t n = names.size() - f, more = n - item_names;  /* variables; more: the scripts' own */
        std::string why;
        if (scripted && n > CONTENT_VAR_PER_PACK)
            why = "the pack's scripts and items use " + std::to_string(n) + " variable names: a pack has at most " +
                  std::to_string(CONTENT_VAR_PER_PACK) + ", so its maps are refused";
        else if (scripted && total + more > CONTENT_VAR_ROWS)
            why = "every pack's items and the scripts loaded before it use " + std::to_string(total) +
                  " variable names, and its scripts' " + std::to_string(more) + " more would make " +
                  std::to_string(total + more) + ": at most " + std::to_string(CONTENT_VAR_ROWS) +
                  " in all, so its maps are refused";
        else if (flags + f > CONTENT_FLAG_MAX)
            why = "the scripts loaded before it use " + std::to_string(flags) + " flag names, and its scripts' " +
                  std::to_string(f) + " more would make " + std::to_string(flags + f) + ": at most " +
                  std::to_string(CONTENT_FLAG_MAX) + " in all, so its maps are refused";
        if (why.empty()) {
            total += more;
            flags += f;
            continue;
        }
        problems.push_back({p.folder, "maps", "", why});
        for (const ContentEntry& e : found)
            if (e.pack == p.id && !std::strcmp(e.type->type, "map")) refused.insert(e.key);
    }
    std::map<std::string, int> index;  /* pack id -> 1-based load order, as the variable rows hold it */
    for (size_t i = 0; i < admitted.size(); ++i) index[admitted[i]->id] = (int)i + 1;
    for (const ContentEntry& e : found) {
        if (std::strcmp(e.type->type, "map") || refused.count(e.key)) continue;
        const size_t before = calls->size();
        for (const CallUse& u : uses.at(e.key)) {
            if (content_call_intern(calls, index[e.pack], u) >= 0) continue;
            calls->resize(before);
            const std::string m = "the packs' scripts name more than " + std::to_string(CALL_MAX) +
                                  " flags, variable tests and variable actions, so this map is refused";
            problems.push_back(u.line ? script_problem(e, "line " + std::to_string(u.line) + ": " + m)
                                      : entry_problem(e, u.field, m));
            refused.insert(e.key);
            break;
        }
    }
    found.erase(std::remove_if(found.begin(), found.end(), [&](const ContentEntry& e) { return refused.count(e.key) > 0; }),
                found.end());
}

/* Every map's script.txt compiled (content_mapscript.h), now that every folder's arrivals are known: a script that does not
 * compile refuses its folder, with the line. A pack screen's `warp` names an arrival of that screen, from any pack, and
 * so must an [[exit]] to another pack's screen. The pack keys a script names (its items and warps), compiled here with
 * placeholder values, go to stage 4 in *script_refs as references of their folder ("script.txt", key): a key that does
 * not resolve, or names a folder refused, refuses the folder there, so the game never serves a script naming one. The
 * game compiles the script again to serve it, with the values bound then. The flag and variable uses each script
 * names go to refuse_storage, which builds *calls. */
void refuse_bad_scripts(std::vector<ContentEntry>& found, const StockCatalog* stock, std::vector<ContentProblem>& problems,
                        std::map<std::string, std::vector<std::pair<std::string, std::string>>>* script_refs,
                        const std::vector<Pack*>& admitted, std::vector<CallEntry>* calls) {
    std::map<std::string, std::vector<std::string>> arrivals;
    for (const ContentEntry& e : found)
        if (!std::strcmp(e.type->type, "map")) arrivals[e.key] = content_map_arrivals(e);
    const MapKeyResolver offline = content_mapscript_offline(stock, &arrivals);
    std::vector<std::pair<std::string, std::string>>* named = nullptr;  /* the folder being compiled's pack keys */
    MapKeyResolver keys = offline;
    const auto pack = [](const std::string& key) { return key.compare(0, 6, "stock:") != 0; };
    keys.item = [&](const std::string& key) {
        if (pack(key) && named) named->push_back({"script.txt", key});
        return offline.item(key);
    };
    keys.map_row = [&](const std::string& key) {
        if (pack(key) && named) named->push_back({"script.txt", key});
        return offline.map_row(key);
    };
    std::map<std::string, std::vector<CallUse>> uses;  /* map key -> its script's flag and variable uses */
    std::vector<CallUse>* used = nullptr;
    keys.call = [&](const CallUse& u) {  /* recorded for refuse_storage; the ids come from the table it builds */
        if ((u.kind == CallKind::Teach || u.kind == CallKind::Knows) && pack(u.var)) named->push_back({"script.txt", u.var});
        used->push_back(u);
        return CALL_BAND;
    };
    const ContentEntry* compiling = nullptr;  /* a `fight` names its own screen's characters */
    keys.character = [&](const std::string& name) { return content_map_character_sid(*compiling, name); };
    /* The worst case, the largest script the game can serve: every once pickup placed (its flag may be clear). A
     * chest compiles as opened, the same size: its item is a map.toml reference stage 4 resolves, never a script.txt
     * one. (A pickup's flag is never a chest's: check_map.) */
    const std::vector<MapChest>* chest_flags = nullptr;
    keys.flag_set = [&](const std::string& n) {
        return std::any_of(chest_flags->begin(), chest_flags->end(), [&](const MapChest& c) { return c.flag == n; });
    };
    found.erase(std::remove_if(found.begin(), found.end(),
                               [&](const ContentEntry& e) {
                                   if (std::strcmp(e.type->type, "map")) return false;
                                   ContentProblem p = script_problem(e, "");
                                   const ContentValue* exits = get(e.data, "exit");
                                   for (size_t i = 0; exits && i < exits->as_array().size(); ++i) {
                                       const ContentValue& x = exits->as_array()[i];
                                       const std::string to = get(x, "to")->as_string().str,
                                                         name = get(x, "arrival")->as_string().str;
                                       const auto it = arrivals.find(to);
                                       if (to == e.key || it == arrivals.end() ||
                                           std::count(it->second.begin(), it->second.end(), name))
                                           continue;  /* its own screen: check_map; an unknown key: stage 4 */
                                       problems.push_back(entry_problem(e, "exit[" + std::to_string(i) + "].arrival",
                                                                        quoted(name) + " is not an arrival of " + to));
                                       return true;
                                   }
                                   std::ifstream in(fs::u8path(content_map_files(e).script_path), std::ios::binary);
                                   if (!in) {
                                       p.message = "cannot be read";
                                       problems.push_back(p);
                                       return true;
                                   }
                                   const std::string src((std::istreambuf_iterator<char>(in)),
                                                         std::istreambuf_iterator<char>());
                                   MapScriptOut compiled;
                                   named = &(*script_refs)[e.key];
                                   used = &uses[e.key];
                                   compiling = &e;
                                   const std::vector<MapChest> chests = content_map_chests(e);
                                   chest_flags = &chests;
                                   /* a pickup compiles with a stock item in its place: its item is a map.toml
                                    * reference stage 4 resolves, never a script.txt one */
                                   std::vector<MapPickup> pickups = content_map_pickups(e);
                                   for (MapPickup& x : pickups) x.item = "stock:item/" + (stock ? stock->items.at(0) : "x");
                                   const std::vector<MapShop> shops = content_map_shops(e);
                                   MapSpawns spawns;
                                   spawns.chests = &chests;
                                   spawns.pickups = &pickups;
                                   spawns.shops = &shops;
                                   const bool ok = content_mapscript_compile(src, "", keys, &compiled, &p.message, spawns);
                                   named = nullptr;
                                   /* each [[character]]'s `when` flag, after the script's own and the chests' (line 0) */
                                   const std::vector<MapCharacter> cast = content_map_characters(e);
                                   for (size_t i = 0; i < cast.size(); ++i) {
                                       const size_t at = cast[i].when.find("flag ");
                                       if (at == std::string::npos) continue;
                                       CallUse u{CallKind::Flag, cast[i].when.substr(at + 5)};
                                       u.field = "character[" + std::to_string(i) + "].when";
                                       used->push_back(u);
                                   }
                                   if (ok) return false;
                                   problems.push_back(p);
                                   return true;
                               }),
                found.end());
    refuse_storage(found, admitted, uses, problems, calls);
}

/* Stage 3 for one admitted pack: every content folder <dir>/<name>/<file>. */
void read_content(const Pack& p, const StockCatalog* stock, std::vector<ContentEntry>& entries,
                  std::vector<ContentProblem>& problems, std::vector<ContentProblem>& warnings) {
    for (const auto& [key, has] : p.folders) {
        const ContentType& t = *key.first;
        const std::string dir = std::string(t.dir) + "/" + key.second + "/";
        if (key.second.size() > CONTENT_NAME_MAX || !content_name_valid(key.second)) {
            problems.push_back({p.folder, dir, "", "folder name is the key's name: 1 to " +
                                                       std::to_string(CONTENT_NAME_MAX) + " of a-z, 0-9 and _"});
        } else if (!has) {
            problems.push_back({p.folder, dir + t.file, "", std::string("missing: a ") + t.type + " folder needs a " + t.file});
        } else {
            const size_t before = problems.size();
            ContentValue data;
            bool odd = false;
            content_check_file(t, path_u8(fs::u8path(p.base) / fs::u8path(p.folder + "/" + dir + t.file), &odd), p.folder,
                               dir + t.file, dir, p.files, &data, &problems);
            if (problems.size() == before && !std::strcmp(t.type, "digimon")) {
                check_assets(data, fs::u8path(p.base) / fs::u8path(p.folder + "/" + dir), p.folder, dir + t.file, problems,
                             warnings);
                const bool assets_ok = problems.size() == before;  /* the model file listed, in the pack, in size */
                ContentEntry probe{"", &t, p.id, "", "", data, {}};
                check_finisher(content_fields(probe), stock, fs::u8path(p.base) / fs::u8path(p.folder + "/" + dir),
                               p.folder, dir + t.file, "", problems);
                check_starter(content_fields(probe), stock, p.folder, dir + t.file, "", problems);
                if (assets_ok)
                    check_sleep_anim(content_fields(probe), stock,
                                     fs::u8path(p.base) / fs::u8path(p.folder + "/" + dir), "", p.folder,
                                     dir + t.file, "sleep_anim", "", problems);
            }
            if (problems.size() == before && !std::strcmp(t.type, "item")) {
                ContentEntry probe{"", &t, p.id, "", "", data, {}};
                check_item(content_fields(probe), nullptr, true, fs::u8path(p.base) / fs::u8path(p.folder + "/" + dir),
                           p.folder, dir + t.file, "", problems, warnings);
            }
            if (problems.size() == before && !std::strcmp(t.type, "map"))
                check_map(data, p, dir, p.id + ":map/" + key.second, problems, warnings);
            if (problems.size() == before && !std::strcmp(t.type, "move")) {
                ContentEntry probe{"", &t, p.id, "", "", data, {}};
                check_move(content_fields(probe), stock, fs::u8path(p.base) / fs::u8path(p.folder + "/" + dir), p.folder,
                           dir + t.file, p.id + ":move/" + key.second, problems);
            }
            if (problems.size() == before)
                entries.push_back({p.id + ":" + t.type + "/" + key.second, &t, p.id,
                                   p.folder + "/" + dir.substr(0, dir.size() - 1), p.base, std::move(data), {}});
        }
    }
}

void load(const char* packs_dir, const StockCatalog* stock, ContentRegistry* out, ContentReport* report,
          const std::vector<std::string>& extra_packs) {
    std::vector<ContentProblem>& problems = report->problems;
    const auto resolves = [&](const std::string& key, const std::map<std::string, ContentEntry>& entries) {
        if (entries.count(key)) return true;
        return stock ? stock->keys.count(key) > 0 : key.compare(0, 6, "stock:") == 0;  /* no catalog: not checked */
    };

    /* The walk of folder_content_sha256 (psxrecomp/runtime/src/mod_packages.cpp), so this reads exactly the files the
     * plan fingerprint hashes, named the same way. Everything below is derived from this one list. */
    std::error_code ec;
    std::map<std::string, Pack> packs;       /* by folder: the direct children of packs_dir (locked rule), and each
                                                extra pack folder as "<parent>/<name>" */
    std::map<std::string, uintmax_t> sizes;  /* by path under the folder's root */
    /* Walks dir, naming each file relative to base: its first part is the pack's folder, or all of `fixed`
     * ("<parent>/<name>") when dir is one pack. False when dir cannot be listed. */
    const auto walk = [&](const fs::path& dir, const fs::path& base, const std::string& fixed) {
        bool base_odd = false;
        const std::string base_u8 = fixed.empty() ? std::string(packs_dir) : path_u8(base, &base_odd);
        const auto cut = [&](const std::string& rel) {
            return fixed.empty() ? rel.find('/') : rel.size() > fixed.size() ? fixed.size() : std::string::npos;
        };
        const auto pack_of = [&](const std::string& rel, size_t slash) -> Pack& {
            Pack& p = packs[rel.substr(0, slash)];
            p.base = base_u8;
            return p;
        };
        /* An entry no one else can read (the framework hashes it as "<path>\0unreadable\n") refuses only its pack. */
        const auto unreadable = [&](const std::string& rel, size_t slash) {
            Pack& p = pack_of(rel, slash);
            if (p.unreadable) return;
            p.unreadable = true;
            p.unreadable_at = slash == std::string::npos ? "" : rel.substr(slash + 1);
        };
        for (fs::recursive_directory_iterator it(dir, ec), end; !ec && it != end; it.increment(ec)) {
            std::error_code entry_ec;
            if (it->is_directory(entry_ec)) {
                fs::directory_iterator probe(it->path(), entry_ec);
                if (entry_ec) {
                    bool odd = false;
                    const std::string rel = path_u8(it->path().lexically_relative(base), &odd);
                    unreadable(rel, cut(rel));
                    it.disable_recursion_pending();
                }
                continue;
            }
            if (!it->is_regular_file(ec)) continue;
            bool odd = false;
            const std::string rel = path_u8(it->path().lexically_relative(base), &odd);
            const size_t slash = cut(rel);
            if (slash == std::string::npos) continue;  /* a file beside the packs is no pack */
            Pack& p = pack_of(rel, slash);
            if (odd && p.odd_name.empty()) p.odd_name = rel.substr(slash + 1);
            p.files.insert(rel.substr(slash + 1));
            std::error_code size_ec;
            sizes[rel] = it->file_size(size_ec);
            if (size_ec || !reads_whole(it->path(), sizes[rel])) unreadable(rel, slash);
        }
        return !ec;
    };
    const fs::path root = fs::u8path(packs_dir);
    if (fs::exists(root, ec)) {
        if (!fs::is_directory(root, ec)) return problems.push_back({"", packs_dir, "", "not a folder"});
        if (!walk(root, root, "")) return problems.push_back({"", packs_dir, "", "cannot list: " + ec.message()});
    }
    std::set<std::string> seen;
    for (const std::string& x : extra_packs) {
        ec.clear();
        fs::path dir = fs::absolute(fs::u8path(x), ec).lexically_normal();
        if (!dir.has_filename()) dir = dir.parent_path();
        if (!dir.has_parent_path() || !dir.parent_path().has_filename()) continue;
        bool odd = false;
        const std::string fixed = path_u8(dir.parent_path().filename(), &odd) + "/" + path_u8(dir.filename(), &odd);
        if (!seen.insert(fixed).second || !fs::exists(dir, ec)) continue;  /* a missing folder holds no pack */
        if (!fs::is_directory(dir, ec)) {
            problems.push_back({"", x, "", "not a folder"});
            continue;
        }
        if (!walk(dir, dir.parent_path().parent_path(), fixed))
            problems.push_back({fixed, "", "", "cannot list: " + ec.message()});
    }
    report->found = (int)packs.size();

    /* Stage 1, in folder order: each pack's budget and pack.toml. A failure inside one pack refuses only it. */
    uintmax_t launch_bytes = 0;
    std::map<std::string, std::vector<std::string>> ids;  /* pack id -> folders */
    for (auto& [folder, p] : packs) {
        p.folder = folder;
        try {
            read_pack(p, sizes, &launch_bytes, problems);
        } catch (const std::exception& e) {
            p.ok = false;
            problems.push_back({folder, "", "", std::string("cannot read: ") + e.what()});
        }
        if (!p.id.empty()) ids[p.id].push_back(folder);
    }
    for (const auto& [id, folders] : ids) {
        if (folders.size() < 2) continue;
        for (const std::string& f : folders) {
            std::vector<std::string> others;
            for (const std::string& o : folders)
                if (o != f) others.push_back(o);
            problems.push_back({f, "pack.toml", "id", "pack id '" + id + "' is also used by: " + join(others)});
            packs[f].ok = false;
        }
    }

    /* Stage 2, the load order: dependencies first, then load_after, then pack id (Kahn's algorithm, ties by id). A
     * load_after loop gives way to pack id; a dependency loop refuses every pack it holds up. */
    std::map<std::string, Pack*> live;  /* by id */
    for (auto& [folder, p] : packs)
        if (p.ok) live[p.id] = &p;
    const ContentValue::array_type none;
    const auto list = [&none](const Pack& p, const char* key) -> const ContentValue::array_type& {
        const ContentValue* v = get(p.root, key);
        return v ? v->as_array() : none;
    };
    std::map<std::string, std::vector<std::pair<std::string, bool>>> next;  /* id -> (id after it, hard) */
    std::map<std::string, size_t> left, hard_left;
    std::set<std::string> ready, waiting;
    for (const auto& [id, p] : live) {
        std::set<std::string> hard, soft;
        for (const auto& d : list(*p, "depends"))
            if (live.count(d.as_table().at("id").as_string().str)) hard.insert(d.as_table().at("id").as_string().str);
        for (const auto& a : list(*p, "load_after"))
            if (live.count(a.as_string().str) && !hard.count(a.as_string().str)) soft.insert(a.as_string().str);
        for (const std::string& h : hard) next[h].push_back({id, true});
        for (const std::string& s : soft) next[s].push_back({id, false});
        left[id] = hard.size() + soft.size();
        hard_left[id] = hard.size();
        waiting.insert(id);
        if (!left[id]) ready.insert(id);
    }
    std::vector<Pack*> order;
    while (!waiting.empty()) {
        std::string pick = ready.empty() ? "" : *ready.begin();
        if (pick.empty())  /* only hints hold the rest up: the first pack free of dependencies goes */
            for (const std::string& id : waiting)
                if (!hard_left[id]) {
                    pick = id;
                    break;
                }
        if (pick.empty()) {
            const std::string all = join(std::vector<std::string>(waiting.begin(), waiting.end()));
            for (const std::string& id : waiting)
                problems.push_back({live[id]->folder, "pack.toml", "depends", "its dependencies loop: " + all});
            break;
        }
        ready.erase(pick);
        waiting.erase(pick);
        order.push_back(live[pick]);
        for (const auto& [id, hard] : next[pick]) {
            if (!waiting.count(id)) continue;
            if (hard) --hard_left[id];
            if (!--left[id]) ready.insert(id);
        }
    }

    /* Stage 3, in load order: dependencies (which come before the pack, so are settled), then the launch limits, then
     * the pack's content. A pack refused here refuses the packs needing it, which come later. */
    std::set<std::string> loaded;
    std::vector<Pack*> admitted;
    std::vector<ContentEntry> found;
    for (Pack* p : order) {
        bool refused = false;
        const auto& deps = list(*p, "depends");
        for (size_t i = 0; i < deps.size(); ++i) {
            const std::string& id = deps[i].as_table().at("id").as_string().str;
            const ContentValue* opt = get(deps[i], "optional");
            const ContentValue* range = get(deps[i], "version");
            const std::string field = "depends[" + std::to_string(i) + "]";
            if (!loaded.count(id)) {
                if (opt && opt->as_boolean()) continue;
                problems.push_back({p->folder, "pack.toml", field, "needs pack '" + id + "', which is not loaded"});
                refused = true;
            } else if (range && !content_version_matches(live[id]->version, range->as_string().str)) {
                problems.push_back({p->folder, "pack.toml", field,
                                    "needs '" + id + "' " + range->as_string().str + ", found " + live[id]->version});
                refused = true;
            }
        }
        if (refused) continue;
        if (loaded.size() >= CONTENT_LAUNCH_MAX_PACKS) {
            problems.push_back({p->folder, "", "", "past the launch limit of " + std::to_string(CONTENT_LAUNCH_MAX_PACKS) +
                                                       " packs; not loaded"});
            continue;
        }
        if (launch_bytes + p->content_bytes > CONTENT_LAUNCH_MAX_TOML) {
            problems.push_back({p->folder, "", "", "past the launch budget of " + kib(CONTENT_LAUNCH_MAX_TOML) +
                                                       " of TOML in all packs; not loaded"});
            continue;
        }
        launch_bytes += p->content_bytes;
        try {
            std::vector<ContentEntry> mine;
            read_content(*p, stock, mine, problems, report->warnings);
            for (ContentEntry& e : mine) found.push_back(std::move(e));
        } catch (const std::exception& e) {
            problems.push_back({p->folder, "", "", std::string("cannot read: ") + e.what()});
            continue;
        }
        loaded.insert(p->id);
        admitted.push_back(p);
    }

    refuse_entrance_conflicts(found, problems);
    std::set<std::string> overridden;  /* Digimon whose `moves`, `model` or `effect_type` an admitted [override] sets */
    for (Pack* p : admitted)
        if (const ContentValue* ov = get(p->root, "override"); ov && ov->is_table())
            for (const auto& [key, t] : ov->as_table())
                if (t.is_table() && (get(t, "moves") || get(t, "model") || get(t, "effect_type")))
                    overridden.insert(key);
    refuse_casts(found, stock, overridden, problems, report->warnings);
    std::map<std::string, std::vector<std::pair<std::string, std::string>>> script_refs;  /* map key -> its script's */
    refuse_bad_scripts(found, stock, problems, &script_refs, admitted, &out->calls);

    /* Stage 4, keys: a key that does not resolve refuses the folder holding it, and a refused folder's referrers are
     * checked again (a worklist over a reverse index: each reference is looked at a bounded number of times). */
    std::map<std::string, ContentEntry>& entries = out->entries;
    for (ContentEntry& e : found) entries.emplace(e.key, std::move(e));
    std::map<std::string, std::vector<std::pair<std::string, std::string>>> refs;  /* entry -> (field, key) */
    std::map<std::string, std::vector<std::string>> referrers;                     /* key -> entries naming it */
    std::deque<std::string> work;
    for (const auto& [key, e] : entries) {
        refs[key] = entry_refs(e);
        if (const auto s = script_refs.find(key); s != script_refs.end())
            refs[key].insert(refs[key].end(), s->second.begin(), s->second.end());
        bool bad = false;
        for (const auto& r : refs[key]) {
            referrers[r.second].push_back(key);
            bad = bad || !resolves(r.second, entries);
        }
        if (bad) work.push_back(key);
    }
    while (!work.empty()) {
        const std::string key = work.front();
        work.pop_front();
        const auto it = entries.find(key);
        if (it == entries.end()) continue;
        bool bad = false;
        for (const auto& [field, ref] : refs[key])
            if (!resolves(ref, entries)) {
                ContentProblem pr = entry_problem(it->second, field, "unknown key " + quoted(ref));
                if (field == "script.txt") {  /* refuse_bad_scripts' references: the script names it */
                    pr.path = pr.path.substr(0, pr.path.rfind('/') + 1) + field;
                    pr.field.clear();
                }
                problems.push_back(pr);
                bad = true;
            }
        if (!bad) continue;
        entries.erase(it);
        for (const std::string& r : referrers[key]) work.push_back(r);
    }

    /* Stage 5, overrides, in load order. A bad [override."<key>"] table is refused whole. */
    std::map<std::string, ContentPackReport> reports;  /* by pack id */
    std::map<std::string, std::map<std::string, std::vector<std::string>>> setters;  /* key -> field -> pack ids */
    std::map<std::string, std::string> folder_of, dir_of;
    for (Pack* p : admitted) {
        reports[p->id] = {p->folder, p->id, p->version, true, {}, {}};
        folder_of[p->id] = p->folder;
        dir_of[p->id] = p->base + "/" + p->folder;
        const ContentValue* ov = get(p->root, "override");
        if (!ov) continue;
        for (const auto& [key, table] : ov->as_table()) {
            const std::string where = "override.\"" + (key.size() > 48 ? key.substr(0, 45) + "..." : key) + "\"";
            const auto refuse = [&](const std::string& m) { problems.push_back({p->folder, "pack.toml", where, m}); };
            std::string type;
            if (key.size() > CONTENT_KEY_MAX) {
                refuse("longer than " + std::to_string(CONTENT_KEY_MAX) + " bytes");
                continue;
            }
            if (!content_key_type(key, &type)) {
                refuse(quoted(key) + " is not a key (<pack>:<type>/<name>)");
                continue;
            }
            const ContentType* t = content_type(type.c_str());
            if (!t || !t->dir || !std::strcmp(t->type, "map") || !std::strcmp(t->type, "move")) {
                refuse(type + " content cannot be overridden yet");
                continue;
            }
            if (!resolves(key, entries)) {
                refuse("unknown key " + quoted(key));
                continue;
            }
            const size_t before = problems.size();
            std::vector<ContentLeaf> leaves;
            content_check_override(*t, table, p->folder, where, p->files, &leaves, &problems);
            for (const ContentLeaf& l : leaves) {
                std::vector<std::pair<std::string, std::string>> lrefs;
                content_field_refs(*l.def, *l.value, where + "." + l.field, &lrefs);
                if (!std::strcmp(t->type, "item") && l.field == "effect") effect_refs(*l.value, where + ".effect", &lrefs);
                for (const auto& [field, ref] : lrefs)
                    if (!resolves(ref, entries))
                        problems.push_back({p->folder, "pack.toml", field, "unknown key " + quoted(ref)});
                if (!std::strcmp(t->type, "digimon") && (l.field == "model" || l.field == "texture" ||
                                                         l.field == "chart.icon"))
                    check_asset(l.field.c_str(), *l.value, nullptr, fs::u8path(dir_of[p->id]), p->folder,
                                "pack.toml", where + "." + l.field, problems, report->warnings);
                if (!std::strcmp(t->type, "digimon") && l.field == "egg" && l.value->is_table())  /* one leaf */
                    for (const char* f : {"texture", "icon"})
                        if (l.value->as_table().count(f)) {
                            const std::string name = std::string("egg.") + f;
                            check_asset(name.c_str(), l.value->as_table().at(f), nullptr, fs::u8path(dir_of[p->id]),
                                        p->folder, "pack.toml", where + "." + name, problems, report->warnings);
                        }
                if (!std::strcmp(t->type, "digimon") && l.field == "voice")
                    check_voice(*l.value, fs::u8path(dir_of[p->id]), p->folder, "pack.toml", where + ".voice", problems,
                                report->warnings);
            }
            const auto it = entries.find(key);
            if (problems.size() == before && !std::strcmp(t->type, "item")) {
                /* a pack item: its own fields with what earlier packs set, then this table's (the fill reads the
                 * merged fields, so the item rules hold on them); a stock item: this table alone */
                const bool stock_item = !key.compare(0, 6, "stock:");
                ContentFields merged;
                if (!stock_item && it != entries.end()) merged = content_fields(it->second);
                std::set<std::string> here;
                for (const ContentLeaf& l : leaves) merged[l.field] = l.value, here.insert(l.field);
                check_item(merged, &here, !stock_item, fs::u8path(dir_of[p->id]), p->folder, "pack.toml", where + ".",
                           problems, report->warnings);
                if (stock_item && problems.size() == before)
                    check_stock_item(key, leaves, stock, p->folder, where, problems, report->warnings);
            }
            if (problems.size() == before && it != entries.end() && it->second.pack != "stock" &&
                !std::strcmp(t->type, "digimon"))
                check_merged(it->second, leaves, dir_of[p->id], p->folder, dir_of, where + ".", problems, report->warnings);
            if (problems.size() == before && !std::strcmp(t->type, "digimon")) {  /* a [finisher] on the merged fields */
                ContentFields merged;
                if (it != entries.end()) merged = content_fields(it->second);
                bool here = false, sleep_here = false, model_here = false, type_here = false, starter_here = false;
                for (const ContentLeaf& l : leaves) {
                    merged[l.field] = l.value;
                    here = here || l.field == "finisher";
                    starter_here = starter_here || l.field == "starter" || l.field == "moves";
                    sleep_here = sleep_here || l.field == "sleep_anim";
                    model_here = model_here || l.field == "model";
                    type_here = type_here || l.field == "effect_type";
                }
                /* effect_type and model feed the stand_in chain: a table set before is checked again; its effect
                 * is read from the folder that set it */
                if (here || ((type_here || model_here) && it != entries.end()))
                    check_finisher(merged, stock,
                                   fs::u8path(it == entries.end() ? dir_of[p->id]
                                                                  : model_dir(it->second, here, dir_of[p->id], dir_of,
                                                                              "finisher")),
                                   p->folder, "pack.toml", where + ".", problems, key);
                if (starter_here) check_starter(merged, stock, p->folder, "pack.toml", where + ".", problems);
                if (sleep_here || model_here)  /* a stock Digimon has no model file: its dir is never read */
                    check_sleep_anim(merged, stock,
                                     fs::u8path(it == entries.end() ? dir_of[p->id]
                                                                    : model_dir(it->second, model_here, dir_of[p->id],
                                                                                dir_of)),
                                     key, p->folder, "pack.toml", where + (sleep_here ? ".sleep_anim" : ".model"),
                                     sleep_here ? "" : " (sleep_anim)", problems);
            }
            if (problems.size() != before) continue;
            ContentEntry& e = entries.emplace(key, ContentEntry{key, t, "stock", "", "", ContentValue::table_type{}, {}})
                                  .first->second;
            for (const ContentLeaf& l : leaves) {
                e.overrides[l.field] = {p->id, *l.value};
                setters[key][l.field].push_back(p->id);
                reports[p->id].overrides.push_back(key + " " + l.field);
            }
        }
    }
    for (const auto& [key, fields] : setters)
        for (const auto& [field, by] : fields)
            if (by.size() > 1)
                report->conflicts.push_back({folder_of[by.back()], "pack.toml", "override.\"" + key + "\"." + field,
                                             "set by " + join(by) + "; " + by.back() + " wins"});
    /* A chart icon naming a stock Digimon with no stock chart icon: the placeholder is drawn, said where it is set. */
    for (const auto& [key, e] : entries) {
        if (!stock || std::strcmp(e.type->type, "digimon")) continue;
        const ContentFields f = content_fields(e);
        const ContentValue* v = content_field(f, "chart.icon");
        if (!v || !v->is_string() || v->as_string().str.compare(0, 14, "stock:texture/") ||
            content_chart_stock_icon(*stock, v->as_string().str))
            continue;
        const std::string msg = quoted(v->as_string().str) + " has no stock chart icon (stock Digimon 1-" +
                                std::to_string(CHART_STOCK_ICONS) + " have one); the placeholder is drawn";
        const auto o = e.overrides.find("chart.icon");
        if (o != e.overrides.end())
            report->warnings.push_back({folder_of[o->second.pack], "pack.toml",
                                        "override.\"" + (key.size() > 48 ? key.substr(0, 45) + "..." : key) +
                                            "\".chart.icon", msg});
        else
            report->warnings.push_back(entry_problem(e, "chart.icon", msg));
    }

    /* More than 100 pack items on one shop key (the shop's list is 128 rows): said at the 101st item in key order */
    std::map<std::string, size_t> on_shop;
    for (const auto& [key, e] : entries) {
        const ContentValue* sold = e.pack == "stock" || std::strcmp(e.type->type, "item") ? nullptr
                                                                                         : content_field(content_fields(e), "sold_at");
        if (!sold || !sold->is_array()) continue;
        std::set<std::string> once;
        for (const ContentValue& k : sold->as_array())
            if (once.insert(k.as_string().str).second && ++on_shop[k.as_string().str] == 101)
                report->warnings.push_back(entry_problem(
                    e, "sold_at", "more than 100 pack items on " + k.as_string().str +
                                      ": a shop lists at most 128 rows; the fullest stock shop has 19"));
    }
    /* A [[shop]] price below half the good's own price: the pack shop sells back at half the own price (content_items'
     * source_price: a pack item's merged `price`, a stock row's with its override, else the disc's), so buying and
     * selling would make bits. A warning (a mod may want it); a stock good with no override and no disc is unchecked. */
    for (const auto& [key, e] : entries) {
        if (std::strcmp(e.type->type, "map")) continue;
        const std::vector<MapShop> shops = map_shops(e.data);
        for (size_t i = 0; i < shops.size(); ++i)
            for (size_t k = 0; k < shops[i].goods.size(); ++k) {
                const auto& [item, price] = shops[i].goods[k];
                if (!price) continue;  /* the item's own price */
                long long own = -1;
                const auto it = entries.find(item);
                const ContentValue* v = it == entries.end() ? nullptr : content_field(content_fields(it->second), "price");
                if (v && v->is_integer()) own = v->as_integer();
                else if (stock && !item.compare(0, 11, "stock:item/")) {
                    const auto& n = stock->items;
                    const size_t id = (size_t)(std::find(n.begin(), n.end(), item.substr(11)) - n.begin());
                    if (id < stock->item_prices.size()) own = stock->item_prices[id];
                }
                if (own < 0 || price >= own / 2) continue;
                report->warnings.push_back(entry_problem(
                    e, "shop[" + std::to_string(i) + "].goods[" + std::to_string(k) + "].price",
                    std::to_string(price) + " is below half the item's own price (" + std::to_string(own) +
                        "): selling it back pays " + std::to_string(own / 2)));
            }
    }
    /* More than 32 distinct pack items pinned by stock Digimon overrides' drop_item (each holds an item slot all
     * session, dw_content.cpp's plan_entry): said at the 33rd distinct key's override, in key order */
    std::set<std::string> pinned;
    for (const auto& [key, e] : entries) {
        if (e.pack != "stock" || std::strcmp(e.type->type, "digimon")) continue;
        const auto o = e.overrides.find("drop_item");
        if (o == e.overrides.end() || !o->second.value.is_string()) continue;
        const std::string& k = o->second.value.as_string().str;
        if (k.compare(0, 6, "stock:") && pinned.insert(k).second && pinned.size() == 33)
            report->warnings.push_back({folder_of[o->second.pack], "pack.toml",
                                        "override.\"" + (key.size() > 48 ? key.substr(0, 45) + "..." : key) +
                                            "\".drop_item",
                                        "more than 32 pack items pinned by stock overrides: each pinned item holds one "
                                        "of 127 item slots all session"});
    }

    for (const auto& [key, e] : entries)
        if (e.pack != "stock") reports[e.pack].contents.push_back(key);
    for (Pack* p : admitted) {
        out->packs.push_back({p->id, p->version, p->folder, p->base});
        for (const auto& [key, has] : p->folders)
            if (!std::strcmp(key.first->type, "map") && !entries.count(p->id + ":map/" + key.second))
                out->packs.back().maps_refused = true;
        report->packs.push_back(reports[p->id]);
    }
    for (const auto& [folder, p] : packs)
        if (!(p.ok && loaded.count(p.id))) report->packs.push_back({folder, p.id, p.version, false, {}, {}});
}
}  // namespace

int content_load(const char* packs_dir, const StockCatalog* stock, ContentRegistry* out, ContentReport* report,
                 const std::vector<std::string>& extra_packs) {
    *out = {};
    *report = {};
    report->stock_checked = stock != nullptr;
    try {
        load(packs_dir, stock, out, report, extra_packs);
    } catch (const std::exception& e) {
        *out = {};
        report->problems.push_back({"", packs_dir, "", std::string("cannot load: ") + e.what()});
    }
    if (stock) out->stock = *stock;
    report->hash = content_registry_hash(out);
    return (int)report->problems.size();
}

namespace {
/* A Table field's sub-table is flattened into dotted names; any other value, a key-or-table field's table among them
 * (a [finisher]), stays whole under its name, as an override sets it. */
void flatten(const ContentValue& t, const std::string& pre, const ContentField* fields, size_t n, ContentFields* out) {
    for (const auto& [k, v] : t.as_table()) {
        const ContentField* f = std::find_if(fields, fields + n, [&](const ContentField& x) { return k == x.name; });
        if (v.is_table() && (f == fields + n || (f->kind == FieldKind::Table && !f->max_items)))
            flatten(v, pre + k + ".", f == fields + n ? nullptr : f->fields, f == fields + n ? 0 : f->n_fields, out);
        else if (pre.size() || k != "format") (*out)[pre + k] = &v;
    }
}
}  // namespace

ContentFields content_fields(const ContentEntry& e) {
    ContentFields f;
    if (e.data.is_table()) flatten(e.data, "", e.type ? e.type->fields : nullptr, e.type ? e.type->n : 0, &f);
    for (const auto& [field, ov] : e.overrides) f[field] = &ov.value;
    return f;
}

const ContentValue* content_field(const ContentFields& f, const char* name) {
    const auto it = f.find(name);
    return it == f.end() ? nullptr : it->second;
}

std::string content_asset_folder(const ContentRegistry& reg, const ContentEntry& e, const char* field) {
    const auto o = e.overrides.find(field);
    if (o == e.overrides.end()) return e.folder.empty() ? "" : e.root + "/" + e.folder;
    for (const ContentPack& p : reg.packs)
        if (p.id == o->second.pack) return p.root + "/" + p.folder;
    return "";
}

MapFiles content_map_files(const ContentEntry& e) {
    const std::string dir = e.root + "/" + e.folder + "/";
    return {dir + "screen.map", dir + "screen.tfs", dir + "script.txt"};
}

std::string content_map_shape(const uint8_t* b, size_t n, MapShape* out) {
    const auto word = [&](size_t at) { return (uint32_t)b[at] | b[at + 1] << 8 | b[at + 2] << 16 | (uint32_t)b[at + 3] << 24; };
    const auto half = [&](size_t at) { return (int16_t)(b[at] | b[at + 1] << 8); };
    *out = {};
    if (n < 12) return std::to_string(n) + " bytes, too short for its header";
    const uint32_t words = word(0) / 4;
    /* setup, n8 + n4 TIMs, the object block when there is a TIM, entities, collision (docs/GAME.md 3.3) */
    if (word(0) % 4 || words < 3 || words == 4 || words > 10 || words * 4 > n)
        return "its header (" + std::to_string(word(0)) + ") is not 3 or 5-10 offsets";
    std::vector<uint32_t> off(words);
    for (uint32_t i = 0; i < words; ++i) {
        off[i] = word(4 * i);
        if (off[i] > n || (i && off[i] < off[i - 1]))
            return "offset " + std::to_string(i) + " (" + std::to_string(off[i]) + ") is out of order or past its end";
    }
    for (uint32_t i = 1; i + 3 < words; ++i) {  /* the TIMs: 8bpp (pmode 1) first, then 4bpp (pmode 0) */
        if (off[i] + 8 > n || word(off[i]) != 0x10) return "image " + std::to_string(i - 1) + " is not a TIM";
        const uint32_t pmode = word(off[i] + 4) & 7;
        if (pmode > 1 || (pmode == 1 && out->n4)) return "image " + std::to_string(i - 1) + " is not 8bpp then 4bpp";
        ++(pmode ? out->n8 : out->n4);
    }
    if (out->n8 > 3 || out->n4 > 3) return "more than 3 images of one depth (MAP_ENTRIES' counts, docs/GAME.md 3.1)";
    const uint32_t setup = off[0], end_setup = off[1];
    if (end_setup - setup < 38 * 4) return "its setup block is short";
    const int32_t w = (int32_t)word(setup + 36 * 4), h = (int32_t)word(setup + 37 * 4);
    if (w < 1 || h < 1 || w > 11 || h > 8 || w * h > 35 || end_setup - setup < (38u + (uint32_t)(w * h)) * 4)
        return "its tile grid " + std::to_string(w) + " x " + std::to_string(h) + " is not within 11 x 8, 35 tiles";
    for (int32_t k = 0; k < w * h; ++k) out->tiles += (int32_t)word(setup + (38u + (uint32_t)k) * 4) != -1;
    out->entities = off[words - 2];
    out->collision = off[words - 1];
    if (out->collision - out->entities < 122) return "its entity block is shorter than the warps and the record count";
    if ((size_t)out->collision + 10000 > n) return "its collision block is shorter than 10000 bytes";
    const int16_t count = half(out->entities + 120);
    if (count < 0 || count > 8) return std::to_string(count) + " map-Digimon records, not 0-8";
    for (uint32_t at = out->entities + 122, i = 0; i < (uint32_t)count; ++i) {
        if (at + 84 > out->collision) return "record " + std::to_string(i) + " runs into the collision block";
        const int16_t points = half(at + 0x42);
        if (points < 0 || points > 8) return "record " + std::to_string(i) + " has " + std::to_string(points) + " waypoints";
        out->record_types.push_back(half(at));
        out->record_at.push_back(at);
        at += 84 + 6u * (uint32_t)points;
        if (at > out->collision) return "record " + std::to_string(i) + " runs into the collision block";
    }
    return "";
}

std::string content_tfs_problem(const uint8_t* b, size_t n, uint32_t tiles) {
    if (n < 8) return std::to_string(n) + " bytes, too short for its header";
    const int16_t cluts = (int16_t)(b[4] | b[5] << 8);  /* truncated to i16 by setupMap */
    const size_t want = 8 + 512 * (size_t)(cluts > 0 ? cluts : 0) + 16388 * (size_t)tiles;
    if (cluts < 1 || cluts > 5) return std::to_string(cluts) + " palettes, not 1-5";
    if (n < want)  /* more is read past (tools/gen_newmap.py's files carry a tail) */
        return std::to_string(n) + " bytes, short of 8 + 512 x " + std::to_string(cluts) + " palettes + 16388 x " +
               std::to_string(tiles) + " tiles = " + std::to_string(want) + " (docs/GAME.md 3.5)";
    return "";
}

std::vector<std::string> content_map_arrivals(const ContentEntry& e) {
    std::vector<std::string> names;
    const ContentValue* list = get(e.data, "arrival");
    for (size_t i = 0; list && i < list->as_array().size(); ++i) names.push_back(get(list->as_array()[i], "name")->as_string().str);
    return names;
}

std::vector<MapCharacter> content_map_characters(const ContentEntry& e) {
    std::vector<MapCharacter> out;
    const ContentValue* list = get(e.data, "character");
    for (size_t i = 0; list && i < list->as_array().size(); ++i) {
        const ContentValue& t = list->as_array()[i];
        const ContentValue *when = get(t, "when"), *talk = get(t, "autotalk"), *moves = get(t, "moves");
        out.push_back({get(t, "name")->as_string().str, (int)get(t, "record")->as_integer(),
                       get(t, "digimon")->as_string().str, when ? when->as_string().str : "",
                       talk ? (int)talk->as_integer() : 0, {}});
        for (size_t j = 0; moves && j < moves->as_array().size(); ++j)
            out.back().moves.push_back(moves->as_array()[j].as_string().str);
    }
    return out;
}

bool content_character_moves(const MapCharacter& c, const StockCatalog& st, const uint8_t row[16], const int16_t built[4],
                             int16_t out[8]) {
    if (c.moves.empty()) return false;
    uint8_t w[4], top = 1;  /* the weights as the loader keeps them: u8 (src/main/overworld.c:1065-1068) */
    for (int j = 0; j < 4; ++j) top = std::max(top, w[j] = (uint8_t)built[j]);
    for (size_t j = 0; j < 4; ++j) {
        out[j] = 0xFF, out[4 + j] = 0;
        if (j >= c.moves.size()) continue;
        out[4 + j] = w[j] ? w[j] : top;
        const std::string& k = c.moves[j];
        const auto id = std::find(st.moves.begin(), st.moves.end(), k.compare(0, 11, "stock:move/") ? "" : k.substr(11));
        for (int s = 0; s < 16 && id != st.moves.end(); ++s)
            if (row[s] == id - st.moves.begin()) {
                out[j] = (int16_t)(0x2E + s);
                break;
            }
    }
    return true;
}

std::vector<MapChest> content_map_chests(const ContentEntry& e) { return map_chests(e.data, e.key); }
std::vector<MapPickup> content_map_pickups(const ContentEntry& e) { return map_pickups(e.data, e.key); }
std::vector<MapShop> content_map_shops(const ContentEntry& e) { return map_shops(e.data); }

int content_map_character_sid(const ContentEntry& e, const std::string& name) {
    for (const MapCharacter& c : content_map_characters(e)) {
        if (c.name != name) continue;
        /* ponytail: reads screen.map at each call (a talk's compile); cache it if fights get many members */
        std::ifstream in(fs::u8path(content_map_files(e).map_path), std::ios::binary);
        const std::vector<uint8_t> b((std::istreambuf_iterator<char>(in)), std::istreambuf_iterator<char>());
        MapShape shape;
        if (!content_map_shape(b.data(), b.size(), &shape).empty() || (size_t)c.record >= shape.record_at.size())
            return -1;
        return b[shape.record_at[(size_t)c.record] + 0x14];
    }
    return -1;
}

std::vector<MapPlace> content_map_places(const ContentEntry& e, const MapShape& shape,
                                         const std::function<int(const MapCharacter&)>& value,
                                         const std::function<int(const std::string&)>& flag_id, std::string* why) {
    std::vector<MapPlace> recs;
    for (int16_t t : shape.record_types) recs.push_back({t, 0, -1, 0});
    for (const MapCharacter& c : content_map_characters(e)) {
        if ((size_t)c.record >= recs.size()) return *why = "character " + c.name + ": no record " + std::to_string(c.record), std::vector<MapPlace>{};
        MapPlace& p = recs[(size_t)c.record];
        p = {value(c), c.autotalk, -1, 0};
        if (c.when.empty()) continue;
        const bool neg = !c.when.compare(0, 4, "not ");
        const std::string what = c.when.substr(neg ? 4 : 0);
        p.cond = neg ? 1 : 0;
        if (!what.compare(0, 8, "trigger ")) {
            p.id = (unsigned)std::atoi(what.c_str() + 8);
        } else {
            const int id = flag_id(what.substr(5));
            if (id < 0) return *why = "character " + c.name + ": no call id for " + what, std::vector<MapPlace>{};
            p.id = (unsigned)id;
        }
    }
    return recs;
}

std::string content_map_section(unsigned row, unsigned sid, unsigned at, int variant, int font,
                                const std::vector<MapPlace>& recs, std::vector<uint8_t>* out) {
    std::vector<uint8_t> s = {0xFB, 0x00, (uint8_t)sid, (uint8_t)(sid >> 8), (uint8_t)row, (uint8_t)(row >> 8),
                              0x1E, 0x00, 0xF5, (uint8_t)variant, 0x5D, (uint8_t)font};
    std::vector<int> loaded;  /* LOAD_DIGIMON once per species placed always: they share a model slot */
    for (const MapPlace& p : recs)
        if (p.type >= 0 && p.cond < 0 && std::find(loaded.begin(), loaded.end(), p.type) == loaded.end())
            loaded.push_back(p.type), s.push_back(0x46), s.push_back((uint8_t)p.type);
    for (size_t i = 0; i < recs.size(); ++i)  /* SET_DIGIMON type slot autotalk (GAME.md 3.8) */
        if (recs[i].type >= 0 && recs[i].cond < 0)
            s.insert(s.end(), {0x47, (uint8_t)recs[i].type, (uint8_t)i, (uint8_t)recs[i].autotalk});
    /* Then the records with a `when`, in record order: each run of consecutive records on one condition under one
     * IF, as factory rows 241/242 (the IF jumps to an absolute offset); the species only that run places load inside. */
    std::vector<size_t> cond;
    for (size_t i = 0; i < recs.size(); ++i)
        if (recs[i].type >= 0 && recs[i].cond >= 0) cond.push_back(i);
    for (size_t k = 0; k < cond.size();) {
        const MapPlace& head = recs[cond[k]];
        std::vector<uint8_t> inner;
        std::vector<int> here = loaded;
        for (const size_t first = k; k < cond.size() && cond[k] == cond[first] + (k - first) &&
                                     recs[cond[k]].cond == head.cond && recs[cond[k]].id == head.id; ++k) {
            const MapPlace& p = recs[cond[k]];
            if (std::find(here.begin(), here.end(), p.type) == here.end())
                here.push_back(p.type), inner.insert(inner.end(), {0x46, (uint8_t)p.type});
            inner.insert(inner.end(), {0x47, (uint8_t)p.type, (uint8_t)cond[k], (uint8_t)p.autotalk});
        }
        const size_t skip = at + s.size() + 12 + inner.size();
        s.insert(s.end(), {0x19, 0x00, (uint8_t)head.cond, 0x00, (uint8_t)head.id, (uint8_t)(head.id >> 8), 0x18, 0x00,
                           (uint8_t)skip, (uint8_t)(skip >> 8), 0x19, 0x00});
        s.insert(s.end(), inner.begin(), inner.end());
    }
    s.insert(s.end(), {0xFE, 0x00});
    if (s.size() > CONTENT_MAP_SECTION_MAX)
        return "the screen's MAPHEAD section would be " + std::to_string(s.size()) + " bytes: at most " +
               std::to_string(CONTENT_MAP_SECTION_MAX);
    *out = std::move(s);
    return "";
}

const ContentEntry* content_find(const ContentRegistry* reg, const char* key) {
    const auto it = reg->entries.find(key);
    return it == reg->entries.end() ? nullptr : &it->second;
}

uint64_t content_registry_hash(const ContentRegistry* reg) {
    Fnv f;
    for (const ContentPack& p : reg->packs) f.add(p.id), f.add(p.version);
    for (const auto& [key, e] : reg->entries) {
        f.add(key);
        f.value(e.data);
        for (const auto& [field, o] : e.overrides) f.add(field), f.add(o.pack), f.value(o.value);
    }
    return f.h;
}

namespace {
/* A stock key's id ("stock:<type>/<name>" in names), the id itself for a whole number, else -1. */
int stock_id_of(const ContentValue& v, const std::vector<std::string>& names, const std::string& prefix) {
    if (v.is_integer()) return (int)v.as_integer();
    if (!v.is_string() || v.as_string().str.compare(0, prefix.size(), prefix)) return -1;
    const auto it = std::find(names.begin(), names.end(), v.as_string().str.substr(prefix.size()));
    return it == names.end() ? -1 : (int)(it - names.begin());
}
std::string text_of(const ContentValue& v) { return v.is_string() ? "'" + v.as_string().str + "'" : toml::format(v); }
}  // namespace

std::string content_effect_header_problem(const uint8_t* b, size_t n) {
    if (!b || n < CONTENT_EFFECT_MIN) return "it is shorter than its 13-word header";
    const auto w = [&](int i) {
        return (int64_t)(int32_t)(b[4 * i] | b[4 * i + 1] << 8 | b[4 * i + 2] << 16 | (uint32_t)b[4 * i + 3] << 24);
    };
    const int64_t data = (int64_t)n - 0x34, tmd_start = w(5), tmd_end = w(6), subs = w(4), count = w(11);
    const std::string in = " is not inside its " + std::to_string(data) + " B after the header";
    if (tmd_start < 0 || tmd_start > tmd_end || tmd_end > data)
        return "its TMD (tmdStart " + std::to_string(tmd_start) + ", tmdEnd " + std::to_string(tmd_end) + ")" + in;
    static const char* const OFFSETS[] = {"startScript", "initScript", "uvAnims", "uvAnimsEnd", "subEffects"};
    for (int i = 0; i < 5; ++i)
        if (w(i) < 0 || w(i) >= data) return std::string("its ") + OFFSETS[i] + " (" + std::to_string(w(i)) + ")" + in;
    if (count < 0 || subs + 28 * count > data)
        return "its " + std::to_string(count) + " sub-effects of 28 B from " + std::to_string(subs) + " run past its " +
               std::to_string(data) + " B after the header";
    return "";
}

std::string content_voice_problem(const uint8_t* b, size_t n, bool field) {
    const size_t max = field ? CONTENT_VOICE_FIELD_MAX : CONTENT_VOICE_BATTLE_MAX;
    const uint32_t window = field ? 0x7800u : 0x2800u;
    if (n > max)
        return std::to_string(n) + " B is more than one " + (field ? "field chunk, 15 sectors (30,720 B)"
                                                                   : "battle chunk, 7 sectors (14,336 B)");
    const auto u16 = [&](size_t a) { return (uint32_t)(b[a] | b[a + 1] << 8); };
    const auto u32 = [&](size_t a) { return u16(a) | u16(a + 2) << 16; };
    if (!b || n < 8) return "it is shorter than its two offsets";
    const uint64_t vh = u32(0), vb = u32(4);
    if (vh < 8 || vh % 4 || vh + 32 > n || std::memcmp(b + vh, "pBAV", 4)) return "no VAB header (pBAV) at its vhOffset";
    if (vb <= vh || vb - vh > 0x1000)
        return "its VAB header is " + std::to_string((int64_t)(vb - vh)) +
               " B; the game's header buffer holds 4,096 B (0x1000)";
    if (vb > n) return "the file ends inside its VAB header";  /* before the size table is read: it lies below vb */
    const uint32_t programs = u16(vh + 0x12), vags = u16(vh + 0x16);
    if (!programs || programs > 128) return "it has " + std::to_string(programs) + " programs; the game plays program 0";
    const uint64_t table = vh + 32 + 128 * 16 + (uint64_t)programs * 16 * 32;
    if (vags > 255 || table + 2 * 256 > vb) return "its VAG size table is not inside its header";
    uint64_t body = 0;
    for (uint32_t i = 0; i <= vags; ++i) body += (uint64_t)u16(table + 2 * i) << 3;
    if (body > n - vb) return "the file ends inside its body";
    if (body > window)
        return "its body is " + std::to_string(body) + " B; the " + (field ? "field" : "battle") +
               " bank's sound memory holds " + (field ? "30,720 B (0x7800)" : "10,240 B (0x2800)");
    return "";
}

int content_starter_move(const ContentFields& f, const StockCatalog* stock, int* index) {
    if (index) *index = -1;
    const ContentValue* s = content_field(f, "starter");
    const ContentValue* moves = content_field(f, "moves");
    if (!s || (s->is_boolean() && !s->as_boolean()) || (!s->is_boolean() && !s->is_table())) return -2;
    /* A move as "#<id>" when it names a stock move, else its own text: a key the catalog cannot resolve still compares */
    const auto norm = [&](const ContentValue& v) -> std::string {
        if (v.is_integer()) return "#" + std::to_string(v.as_integer());
        if (!v.is_string()) return "";
        const std::string& t = v.as_string().str;
        const std::string pre = "stock:move/";
        if (stock && !t.compare(0, pre.size(), pre))
            for (size_t i = 0; i < stock->moves.size(); ++i)
                if (stock->moves[i] == t.substr(pre.size())) return "#" + std::to_string(i);
        return t;
    };
    std::vector<std::string> list;
    if (moves && moves->is_array())
        for (const ContentValue& m : moves->as_array()) list.push_back(norm(m));
    std::string want;
    if (s->is_table() && s->as_table().count("move")) want = norm(s->as_table().at("move"));
    else if (!list.empty()) want = list[0];
    for (size_t i = 0; i < list.size(); ++i)
        if (list[i] == want) {
            if (index) *index = (int)i;
            break;
        }
    return want.size() > 1 && want[0] == '#' ? std::atoi(want.c_str() + 1) : -1;
}

int content_finisher_resolve(const ContentFields& f, const StockCatalog& st, ContentFinisher* out, std::string* field,
                             std::string* why, const std::string& key) {
    const ContentValue* fin = content_field(f, "finisher");
    if (!fin || !fin->is_table()) return 0;
    *out = {};
    const auto refuse = [&](const char* at, const std::string& m) { return *field = at, *why = m, -1; };
    const auto& t = fin->as_table();
    const auto get = [&](const char* k) -> const ContentValue* {
        const auto it = t.find(k);
        return it == t.end() ? nullptr : &it->second;
    };
    const ContentValue* name = get("name");
    const ContentValue* numbers = get("numbers");
    const ContentValue* effect = get("effect");
    if (!name || !numbers || !effect) return refuse("finisher", "a [finisher] table needs effect, name and numbers");
    ContentError err;
    if (content_text_to_game(name->as_string().str.c_str(), out->name, sizeof out->name, &err) < 0)
        return refuse("finisher.name", err.message);
    out->effect = effect->as_string().str;
    if (const ContentValue* v = get("two_hit")) out->two_hit = v->as_boolean();
    const std::string MOVE = "stock:move/";
    const auto finisher_id = [&](const ContentValue& v, const char* at, int* id) {
        if (v.is_string() && v.as_string().str.compare(0, 6, "stock:"))
            return refuse(at, text_of(v) + " is a pack move: a finisher is a stock finisher (stock:move/<name>, 58-112)");
        *id = stock_id_of(v, st.moves, MOVE);
        if (*id >= 0 && (*id < 0x3A || *id > 0x70))
            return refuse(at, text_of(v) + " is move " + std::to_string(*id) + ", not a finisher (58-112, 0x3A-0x70)");
        return 0;
    };
    if (numbers->is_table()) {
        const auto& n = numbers->as_table();
        const auto num = [&](const char* k) { return n.count(k) ? n.at(k).as_integer() : 0; };
        const uint32_t dist = (uint32_t)num("distance");
        const uint16_t power = (uint16_t)num("power");
        out->row[0] = (uint8_t)dist, out->row[1] = (uint8_t)(dist >> 8), out->row[2] = (uint8_t)(dist >> 16);
        out->row[3] = (uint8_t)(dist >> 24), out->row[4] = (uint8_t)power, out->row[5] = (uint8_t)(power >> 8);
        static const char* const bytes[] = {"mp", "iframes", "range", "special", "status", "accuracy", "status_chance",
                                            "flags"};
        for (int i = 0; i < 8; ++i) out->row[6 + i] = (uint8_t)num(bytes[i]);
        out->row[15] = (uint8_t)num("multiplier");
    } else {
        if (finisher_id(*numbers, "finisher.numbers", &out->numbers) < 0) return -1;
        if (out->numbers >= 0 && st.move_data.size() >= (size_t)(out->numbers + 1) * 16)
            std::copy_n(st.move_data.begin() + out->numbers * 16, 16, out->row);
    }
    if (const ContentValue* v = get("stand_in")) {
        if (finisher_id(*v, "finisher.stand_in", &out->stand_in) < 0) return -1;
        out->stand_in_from = "given";
        return 1;
    }
    if (!numbers->is_table()) {
        out->stand_in = out->numbers;
        out->stand_in_from = "numbers'";
        return 1;
    }
    /* effect_type's Digimon (a stock Digimon's implicit effect_type is itself), else (a stock model, no effect_type)
     * the model's lender: whose effect tables it uses. A key no catalog names (no disc) leaves it unknown. */
    int d = -1;
    std::string who;
    const std::string DIGI = "stock:digimon/";
    if (const ContentValue* et = content_field(f, "effect_type")) {
        d = stock_id_of(*et, st.digimon, DIGI);
        who = "effect_type's Digimon " + text_of(*et);
        out->stand_in_from = "effect_type's";
        if (st.digimon.empty()) return 1;  /* no catalog: unknown */
    } else if (!key.compare(0, DIGI.size(), DIGI)) {
        if (st.digimon.empty()) return 1;  /* no catalog: unknown */
        const auto it = std::find(st.digimon.begin(), st.digimon.end(), key.substr(DIGI.size()));
        /* not from a pack: an override of a key the catalog lacks is refused first ("unknown key", resolves) */
        if (it == st.digimon.end()) return refuse("finisher", "'" + key + "' is not a stock Digimon");
        d = (int)(it - st.digimon.begin());
        who = "the stock Digimon itself ('" + key + "')";
        out->stand_in_from = "its own";
    } else if (const ContentValue* m = content_field(f, "model")) {
        if (st.models.empty() && m->is_string() && !m->as_string().str.compare(0, 12, "stock:model/"))
            return 1;  /* no catalog: unknown */
        const int mi = stock_id_of(*m, st.models, "stock:model/");
        for (size_t i = 0; mi >= 0 && i < st.digimon_model.size() && d < 0; ++i)
            if (st.digimon_model[i] == mi) d = (int)i;
        if (mi >= 0) {  /* a model file lends nothing */
            who = "its model lender (" + text_of(*m) + ")";
            out->stand_in_from = "its model lender's";
            if (st.digimon_model.empty()) return 1;  /* no disc: unknown */
        }
    }
    if (d >= 0 && (size_t)d >= st.digimon_moves.size()) return 1;  /* no disc: unknown, not refused */
    if (d >= 0) {
        const auto& b = st.digimon_moves[d];
        size_t n = 0;
        while (n < b.size() && b[n] != 0xFF) ++n;
        if (n && b[n - 1] >= 0x3A && b[n - 1] <= 0x70) return out->stand_in = b[n - 1], 1;
    }
    return refuse("finisher.stand_in", "none given, numbers is not a stock key, and " +
                                           (who.empty() ? std::string("it has no effect_type") : who + " has no finisher") +
                                           ": name one (stand_in = \"stock:move/<name>\")");
}

void content_report_text(const ContentReport* r, char* buf, size_t cap) {
    if (!cap) return;
    std::string s;
    size_t skipped = 0;
    const size_t room = cap > 64 ? cap - 64 : 0;  /* kept for the "... N more lines" marker */
    const auto line = [&](const std::string& l) {
        if (skipped || s.size() + l.size() + 1 > room) {
            ++skipped;  /* stop building at the cap */
            return;
        }
        s += l + "\n";
    };
    int loaded = 0;
    for (const ContentPackReport& p : r->packs) loaded += p.loaded;
    char head[200];
    std::snprintf(head, sizeof head, "content: %d pack(s), %d loaded, %d problem(s), %d conflict(s), registry %016llx%s",
                  r->found, loaded, (int)r->problems.size(), (int)r->conflicts.size(), (unsigned long long)r->hash,
                  r->stock_checked ? "" : "; stock keys not checked (no disc)");
    line(head + (r->stock_source.empty() ? "" : "; stock keys using " + r->stock_source));
    for (const ContentPackReport& p : r->packs) {
        if (!p.loaded) {
            line("refused pack " + p.folder + (p.id.empty() ? "" : " (" + p.id + " " + p.version + ")"));
            continue;
        }
        line("pack " + p.id + " " + p.version + " (" + p.folder + ")");
        for (const std::string& k : p.contents) line("  " + k);
        for (const std::string& o : p.overrides) line("  override " + o);
    }
    for (const ContentProblem& p : r->problems) line("problem: " + content_problem_text(p));
    for (const ContentProblem& p : r->conflicts) line("conflict: " + content_problem_text(p));
    for (const ContentProblem& p : r->warnings) line("warning: " + content_problem_text(p));
    if (skipped) s += "... " + std::to_string(skipped) + " more lines\n";
    const size_t n = s.size() < cap - 1 ? s.size() : cap - 1;
    std::memcpy(buf, s.data(), n);
    buf[n] = 0;
}
