/* The content record's file format (content_record.h). */
#include "content_record.h"

#include <algorithm>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iterator>
#include <sstream>
#include <stdexcept>

#ifdef _WIN32
#include <io.h>
#else
#include <unistd.h>
#endif

namespace {
std::string hex8(uint32_t v) {
    char b[16];
    std::snprintf(b, sizeof b, "%08x", (unsigned)v);
    return b;
}

std::string hex_bytes(const std::vector<int>& b) {
    static const char d[] = "0123456789abcdef";
    std::string s;
    for (int x : b) s += d[(x >> 4) & 15], s += d[x & 15];
    return s;
}

uint32_t parse_hex(const std::string& s, size_t digits) {
    if (s.size() != digits) throw std::runtime_error("'" + s + "' is not " + std::to_string(digits) + " hex digits");
    uint32_t v = 0;
    for (char c : s) {
        const int d = c >= '0' && c <= '9' ? c - '0' : c >= 'a' && c <= 'f' ? c - 'a' + 10 : -1;
        if (d < 0) throw std::runtime_error("'" + s + "' is not hex");
        v = v << 4 | (uint32_t)d;
    }
    return v;
}

std::vector<int> unhex(const std::string& s) {
    std::vector<int> out;
    if (s.size() % 2) throw std::runtime_error("'" + s + "' is not whole bytes");
    for (size_t i = 0; i < s.size(); i += 2) out.push_back((int)parse_hex(s.substr(i, 2), 2));
    return out;
}

std::string quote(const std::string& s) {
    std::string out = "\"";
    for (char c : s) {
        if (c == '"' || c == '\\') out += '\\';
        if ((unsigned char)c >= 0x20) out += c;
    }
    return out + "\"";
}

std::string place_text(const char* name, const RecordPlace& p) {
    if (p.key.empty()) return {};
    std::string s = std::string(name) + " = { key = " + quote(p.key) + ", stand_in = " + std::to_string(p.stand_in);
    if (!p.moves.empty()) {
        s += ", moves = [";
        for (size_t i = 0; i < p.moves.size(); ++i) s += (i ? ", " : "") + std::to_string(p.moves[i]);
        s += "]";
    }
    return s + " }\n";
}

std::string list_text(const char* name, const std::vector<std::string>& v) {
    std::string t = std::string(name) + " = [";
    for (size_t i = 0; i < v.size(); ++i) t += (i ? ", " : "") + quote(v[i]);
    return t + "]\n";
}

using Table = ContentValue::table_type;

const ContentValue& need(const Table& m, const char* k) {
    const auto it = m.find(k);
    if (it == m.end()) throw std::runtime_error(std::string("an entry has no ") + k);
    return it->second;
}

long long whole(const ContentValue& v, const char* what, long long lo, long long hi) {
    if (!v.is_integer() || v.as_integer() < lo || v.as_integer() > hi)
        throw std::runtime_error(std::string(what) + " is not a whole number in " + std::to_string(lo) + ".." +
                                 std::to_string(hi));
    return v.as_integer();
}

std::vector<std::string> strings(const Table& m, const char* k) {
    std::vector<std::string> out;
    const auto it = m.find(k);
    if (it == m.end()) return out;
    if (!it->second.is_array()) throw std::runtime_error(std::string(k) + " is not a list");
    for (const auto& x : it->second.as_array()) {
        if (!x.is_string()) throw std::runtime_error(std::string(k) + " holds a non-string");
        out.push_back(x.as_string().str);
    }
    return out;
}

RecordPlace place(const Table& m, const char* k) {
    RecordPlace p;
    const auto it = m.find(k);
    if (it == m.end()) return p;
    if (!it->second.is_table()) throw std::runtime_error(std::string(k) + " is not a table");
    const Table& t = it->second.as_table();
    const ContentValue& key = need(t, "key");
    if (!key.is_string() || key.as_string().str.empty() || key.as_string().str.size() > CONTENT_KEY_MAX)
        throw std::runtime_error(std::string(k) + ".key is not a key");
    p.key = key.as_string().str;
    p.stand_in = (int)whole(need(t, "stand_in"), "stand_in", 0, 255);
    const auto mv = t.find("moves");
    if (mv != t.end()) {
        if (!mv->second.is_array() || mv->second.as_array().size() > 4) throw std::runtime_error("moves is not 0-4 slots");
        for (const auto& x : mv->second.as_array()) p.moves.push_back((int)whole(x, "a move slot", 0, 255));
    }
    return p;
}
}  // namespace

std::string content_record_text(const std::vector<RecordEntry>& entries) {
    std::string t = "# The content record of the memory card beside it, written by the port (docs/CONTENT.md, Saves).\n"
                    "# Each save names the packs it was made with and the key of every pack Digimon the card holds a\n"
                    "# stock stand-in for. Keyed by slot, checksum and a hash of the save. Do not edit.\n"
                    "format = ";
    /* The oldest format that holds what is there, so older ports read it: 9 with registration lines, 8 with equipped
     * pack moves, 7 with flags,
     * 6 with a map line, 5 with items, 4 with learned moves, 3 with raised. */
    const auto any = [&](std::vector<std::string> RecordEntry::*f) {
        return std::any_of(entries.begin(), entries.end(), [&](const RecordEntry& e) { return !(e.*f).empty(); });
    };
    const bool maps = std::any_of(entries.begin(), entries.end(), [](const RecordEntry& e) { return !e.map.empty(); });
    t += std::to_string(any(&RecordEntry::registration_moves) ? 9 : any(&RecordEntry::moves_equipped) ? 8
                        : any(&RecordEntry::flags) ? 7 : maps ? 6
                        : any(&RecordEntry::items) ? 5
                        : any(&RecordEntry::moves_learned) ? 4 : any(&RecordEntry::raised) ? 3 : 2) + "\n";
    for (const RecordEntry& e : entries) {
        t += "\n[[save]]\nslot = " + std::to_string(e.slot) + "\nchecksum = " + std::to_string(e.checksum) +
             "\npayload = \"" + hex8(e.payload) + "\"\n";
        t += list_text("packs", e.packs);
        t += place_text("partner", e.partner) + place_text("pstat4", e.pstat4) + place_text("pstat5", e.pstat5);
        if (!e.regs.empty()) {
            std::vector<std::string> regs;
            for (const RecordReg& r : e.regs)
                regs.push_back(std::to_string(r.index) + " " + r.p.key + " " + std::to_string(r.p.stand_in) + " " +
                               hex_bytes(r.p.moves) + " " + hex8(r.hash));
            t += list_text("registrations", regs);
        }
        if (!e.vars.empty()) t += list_text("vars", e.vars);
        if (!e.raised.empty()) t += list_text("raised", e.raised);
        if (!e.moves_learned.empty()) t += list_text("moves_learned", e.moves_learned);
        if (!e.items.empty()) t += list_text("items", e.items);
        if (!e.flags.empty()) t += list_text("flags", e.flags);
        if (!e.map.empty()) t += "map = " + quote(e.map) + "\n";
        if (!e.moves_equipped.empty()) t += list_text("moves_equipped", e.moves_equipped);
        if (!e.registration_moves.empty()) t += list_text("registration_moves", e.registration_moves);
    }
    return t;
}

bool content_record_parse(const std::string& text, std::vector<RecordEntry>* out, std::string* err) {
    ContentValue root;
    if (!content_parse_toml(text, &root, err, CONTENT_RECORD_MAX_BYTES, CONTENT_RECORD_FILE_ITEMS)) return false;
    try {
        std::vector<RecordEntry> got;
        const Table& t = root.as_table();
        const long long format = whole(need(t, "format"), "format", 1, 1 << 20);
        /* 2: before raised; 3: moves_learned; 4: items; 5: map; 6: flags; 7: moves_equipped; 8: registration_moves */
        if (format < 2 || format > CONTENT_RECORD_FORMAT)
            throw std::runtime_error("format " + std::to_string(format) + ", not 2 to " +
                                     std::to_string(CONTENT_RECORD_FORMAT));
        const auto saves = t.find("save");
        if (saves != t.end()) {
            if (!saves->second.is_array()) throw std::runtime_error("save is not a list of tables");
            for (const auto& s : saves->second.as_array()) {
                if (!s.is_table()) throw std::runtime_error("save is not a list of tables");
                const Table& m = s.as_table();
                RecordEntry e;
                e.slot = (int)whole(need(m, "slot"), "slot", 0, 14);
                e.checksum = (uint32_t)whole(need(m, "checksum"), "checksum", 0, 0xFFFFFFFFll);
                const ContentValue& pl = need(m, "payload");
                if (!pl.is_string()) throw std::runtime_error("payload is not a string");
                e.payload = parse_hex(pl.as_string().str, 8);
                e.packs = strings(m, "packs");
                e.vars = strings(m, "vars");
                e.raised = strings(m, "raised");
                e.moves_learned = strings(m, "moves_learned");
                e.flags = strings(m, "flags");
                for (const auto* list : {&e.raised, &e.moves_learned, &e.flags})
                    for (const std::string& r : *list) {  /* "<pack> <name> <name> ...": a pack (or stock), names */
                        std::istringstream rs(r);
                        std::string pack, name;
                        bool ok = (rs >> pack) && ((pack == "stock" && list != &e.flags) || content_pack_id_valid(pack));
                        int n = 0;
                        for (; rs >> name; ++n)  /* a flag's name: 24 at most (content_flags.h) */
                            ok = ok && name.size() <= (list == &e.flags ? 24u : (size_t)CONTENT_NAME_MAX) &&
                                 content_name_valid(name);
                        if (!ok || !n)
                            throw std::runtime_error(std::string(list == &e.raised ? "raised"
                                                                 : list == &e.flags ? "flags" : "moves_learned") +
                                                     " '" + r.substr(0, 80) + "' is not a pack and its names");
                    }
                e.items = strings(m, "items");
                if (e.items.size() > CONTENT_RECORD_ITEMS_MAX)
                    throw std::runtime_error("items holds more than " + std::to_string(CONTENT_RECORD_ITEMS_MAX) +
                                             " lines");
                for (const std::string& r : e.items) {  /* "<bag slot 0-29> <pack>:item/<name> <count 1-99>" */
                    std::istringstream rs(r);
                    int slot = -1, count = 0;
                    std::string key, type, extra;
                    if (!(rs >> slot >> key >> count) || (rs >> extra) || slot < 0 || slot > 29 || count < 1 ||
                        count > 99 || key.size() > CONTENT_KEY_MAX || !content_key_type(key, &type) || type != "item")
                        throw std::runtime_error("item '" + r.substr(0, 80) + "' is not a bag slot, an item key and a "
                                                 "count");
                }
                const auto mp = m.find("map");
                if (mp != m.end()) {  /* "<pack>:map/<name> <arrival|-> <x> <z> <facing>" */
                    if (!mp->second.is_string()) throw std::runtime_error("map is not a string");
                    e.map = mp->second.as_string().str;
                    std::istringstream rs(e.map);
                    std::string key, type, arrival, extra;
                    long x = 0, z = 0, facing = -1;
                    if (!(rs >> key >> arrival >> x >> z >> facing) || (rs >> extra) || key.size() > CONTENT_KEY_MAX ||
                        !content_key_type(key, &type) || type != "map" ||
                        !(arrival == "-" || (arrival.size() <= 32 && content_name_valid(arrival))) || x < -32768 ||
                        x > 32767 || z < -32768 || z > 32767 || facing < 0 || facing > 4095)
                        throw std::runtime_error("map '" + e.map.substr(0, 80) + "' is not a map key, an arrival or -, "
                                                 "x, z and a facing");
                }
                e.moves_equipped = strings(m, "moves_equipped");
                if (e.moves_equipped.size() > 3) throw std::runtime_error("moves_equipped holds more than 3 lines");
                bool taken[3] = {};
                for (const std::string& r : e.moves_equipped) {  /* "<slot 0-2> <pack> <name>", one line a slot */
                    std::istringstream rs(r);
                    int slot = -1;
                    std::string pack, name, extra;
                    if (!(rs >> slot >> pack >> name) || (rs >> extra) || slot < 0 || slot > 2 || taken[slot] ||
                        !content_pack_id_valid(pack) || name.size() > CONTENT_NAME_MAX || !content_name_valid(name))
                        throw std::runtime_error("moves_equipped '" + r.substr(0, 80) + "' is not a free slot 0-2, a "
                                                 "pack and a move name");
                    taken[slot] = true;
                }
                e.registration_moves = strings(m, "registration_moves");
                if (e.registration_moves.size() > 120)
                    throw std::runtime_error("registration_moves holds more than 120 lines");
                std::vector<bool> held(40 * 3);
                for (const std::string& r : e.registration_moves) {  /* one line a (registration, slot) */
                    std::istringstream rs(r);
                    int reg = -1, slot = -1;
                    std::string stamp, pack, name, extra;
                    const bool ok = (rs >> reg >> slot >> stamp >> pack >> name) && !(rs >> extra) && reg >= 0 &&
                                    reg < 40 && slot >= 0 && slot <= 2 && !held[reg * 3 + slot] && stamp.size() == 8 &&
                                    stamp.find_first_not_of("0123456789abcdef") == std::string::npos &&
                                    content_pack_id_valid(pack) && name.size() <= CONTENT_NAME_MAX &&
                                    content_name_valid(name);
                    if (!ok)
                        throw std::runtime_error("registration_moves '" + r.substr(0, 80) + "' is not a registration "
                                                 "0-39, a free slot 0-2, a stamp, a pack and a move name");
                    held[reg * 3 + slot] = true;
                }
                e.partner = place(m, "partner");
                e.pstat4 = place(m, "pstat4");
                e.pstat5 = place(m, "pstat5");
                for (const std::string& r : strings(m, "registrations")) {
                    std::istringstream rs(r);
                    RecordReg g;
                    std::string mv, h, extra;
                    if (!(rs >> g.index >> g.p.key >> g.p.stand_in >> mv >> h) || (rs >> extra) || g.index < 0 ||
                        g.index > 39 || g.p.stand_in < 0 || g.p.stand_in > 255)
                        throw std::runtime_error("registration '" + r + "' is malformed");
                    g.p.moves = unhex(mv);
                    g.hash = parse_hex(h, 8);
                    if (g.p.moves.size() != 3) throw std::runtime_error("registration '" + r + "' has not 3 slots");
                    e.regs.push_back(g);
                }
                got.push_back(e);
            }
        }
        out->swap(got);
        return true;
    } catch (const std::exception& ex) {
        *err = ex.what();
        return false;
    }
}

/* ---- the file (content_record_load, content_record_save) ------------------------------------------------------- */
namespace {
namespace fs = std::filesystem;

/* Every byte to p, flushed to the disk before it is closed: a rename after it never exposes a short file. */
bool write_durable(const fs::path& p, const std::string& bytes) {
#ifdef _WIN32
    FILE* f = _wfopen(p.c_str(), L"wb");
#else
    FILE* f = std::fopen(p.c_str(), "wb");
#endif
    if (!f) return false;
    bool ok = std::fwrite(bytes.data(), 1, bytes.size(), f) == bytes.size() && std::fflush(f) == 0;
#ifdef _WIN32
    ok = ok && _commit(_fileno(f)) == 0;
#else
    ok = ok && fsync(fileno(f)) == 0;
#endif
    return std::fclose(f) == 0 && ok;
}

/* bytes to `to` by way of <to>.tmp: `to` holds the old bytes or the new ones, never part of them. */
bool replace_durable(const fs::path& to, const std::string& bytes, std::string* why) {
    fs::path tmp = to;
    tmp += ".tmp";
    if (!write_durable(tmp, bytes)) return *why = "the file could not be written", false;
    std::error_code ec;
    fs::rename(tmp, to, ec);
    if (ec) return *why = "the file could not be replaced: " + ec.message(), false;
    return true;
}

/* 0: no file; 1: read; -1: cannot be read, with *out the reason. A file larger than a record can be
 * (CONTENT_RECORD_MAX_BYTES) is refused by its size before any of it is read, with the parse's own refusal. */
int slurp(const fs::path& p, std::string* out) {
    std::error_code ec;
    if (!fs::exists(p, ec)) return 0;
    const auto size = fs::file_size(p, ec);
    if (!ec && size > CONTENT_RECORD_MAX_BYTES) return *out = content_too_large(CONTENT_RECORD_MAX_BYTES), -1;
    std::ifstream in(p, std::ios::binary);
    out->assign(std::istreambuf_iterator<char>(in), std::istreambuf_iterator<char>());
    if (in.eof() || !in.fail()) return 1;
    return *out = "it cannot be read", -1;
}

/* f renamed to <f>.unreadable (-2 ... -999 when taken), never written over: it may be all that is left of some keys.
 * The new name, or "" with *err when it could not be moved (every name taken: then nothing is moved). */
std::string move_aside(const std::string& f, std::string* err) {
    fs::path aside = fs::u8path(f + ".unreadable");
    std::error_code ec;
    for (int n = 2; fs::exists(aside, ec); ++n) {
        if (n > 999) return *err = "no free name: " + f + ".unreadable to .unreadable-999 are all taken", std::string();
        aside = fs::u8path(f + ".unreadable-" + std::to_string(n));
    }
    fs::rename(fs::u8path(f), aside, ec);
    if (ec) return *err = ec.message(), std::string();
    const auto u = aside.u8string();
    return std::string(u.begin(), u.end());
}

/* A file text as entries (slurp's got and text): true, or false with *err. */
bool parse_file(int got, const std::string& text, std::vector<RecordEntry>* out, std::string* err) {
    if (got < 0) return *err = text, false;
    if (!content_record_parse(text, out, err)) return out->clear(), false;
    return true;
}
}  // namespace

bool content_record_load(const std::string& path, std::vector<RecordEntry>* out, std::string* err,
                         std::string* note) try {
    out->clear();
    note->clear();
    if (path.empty()) return true;
    const fs::path main = fs::u8path(path), bak = fs::u8path(path + ".bak");
    std::string text, btext, berr;
    const int got = slurp(main, &text);
    if (got && parse_file(got, text, out, err)) return true;
    std::vector<RecordEntry> back;
    const int bgot = slurp(bak, &btext);
    const bool bak_ok = bgot && parse_file(bgot, btext, &back, &berr);
    if (!got && !bak_ok) return true;  /* no record (or only a broken backup of one moved away): a new one */
    if (!bak_ok) {
        if (fs::exists(bak)) *err += "; its backup " + path + ".bak cannot be read either (" + berr + ")";
        return false;
    }
    /* The bad file is moved aside. A missing one (a put back that did not finish) has nothing to move. */
    std::string a, mv;
    if (got && (a = move_aside(path, &mv)).empty())
        return *err += "; it could not be moved aside to use its backup: " + mv, false;
    std::string why;
    if (!replace_durable(main, btext, &why)) return *err += "; its backup could not be put back: " + why, false;
    *out = std::move(back);
    *note = got ? "the content record " + path + " could not be read (" + *err + "): it was moved to " + a +
                      " and its backup put back in its place"
                : "the content record " + path + " was missing beside its backup: the backup was put back";
    err->clear();
    return true;
} catch (const std::exception& ex) {
    return *err = ex.what(), false;
}

namespace {
/* The record text of entries, checked to read back: true with *t, or false with *why. */
bool record_bytes(const std::vector<RecordEntry>& entries, std::string* t, std::string* why) {
    *t = content_record_text(entries);
    std::vector<RecordEntry> back;
    if (!content_record_parse(*t, &back, why) || back.size() != entries.size())
        return *why = "it would not read back (" + *why + ")", false;
    return true;
}

/* 1: f does not exist or reads as a record (its text in *text); 0: it exists and cannot be read (*err). */
int readable(const std::string& f, std::string* text, std::string* err) {
    std::vector<RecordEntry> unused;
    const int got = slurp(fs::u8path(f), text);
    return !got || parse_file(got, *text, &unused, err) ? 1 : 0;
}
}  // namespace

bool content_record_save(const std::string& path, const std::vector<RecordEntry>& entries, std::string* why,
                         const std::vector<RecordEntry>* read) try {
    std::string t, old, bold, err;
    if (!record_bytes(entries, &t, why)) return false;
    /* A file holding exactly the text of the entries the caller just read from it reads (that is how they were read),
     * so it is not parsed again; nor is a .bak holding the record's text (a full card's record parses in ~0.3 s). */
    std::vector<RecordEntry> unused;
    const int got = slurp(fs::u8path(path), &old);
    if (got && !(got == 1 && read && old == content_record_text(*read)) && !parse_file(got, old, &unused, &err))
        return *why = "it cannot be read (" + err + "): it is never written over", false;
    if (!replace_durable(fs::u8path(path), t, why)) return false;
    /* Landed: the backup becomes the same record, so a record lost later falls back to the newest keys. A backup that
     * does not read is moved aside first, never written over. */
    why->clear();
    const std::string bak = path + ".bak";
    const int bgot = slurp(fs::u8path(bak), &bold);
    const bool bak_reads =  /* the record's text read above (matched or parsed) needs no second parse */
        !bgot || (bgot == 1 && got == 1 && bold == old) || parse_file(bgot, bold, &unused, &err);
    if (!bak_reads && move_aside(bak, &err).empty())
        return *why = "its unreadable backup could not be moved aside (" + err + "), so it was not refreshed", true;
    if (!replace_durable(fs::u8path(bak), t, &err)) *why = "its backup could not be refreshed (" + err + ")";
    return true;
} catch (const std::exception& ex) {
    return *why = ex.what(), false;
}

bool content_record_save_new(const std::string& path, const std::vector<RecordEntry>& entries, std::string* why) try {
    std::string t, old, err;
    if (!record_bytes(entries, &t, why)) return false;
    std::error_code ec;
    const bool there = fs::exists(fs::u8path(path), ec);
    if (there && slurp(fs::u8path(path), &old) == 1 && old == t) return true;  /* these keys already */
    if (there && move_aside(path, &err).empty())
        return *why = "the file there could not be moved aside (" + err + ")", false;
    return replace_durable(fs::u8path(path), t, why);
} catch (const std::exception& ex) {
    return *why = ex.what(), false;
}

std::vector<RecordEntry> content_record_add(const std::vector<RecordEntry>& all, const RecordEntry& e) {
    const auto same = [&](const RecordEntry& x) { return x.checksum == e.checksum && x.payload == e.payload; };
    size_t others = 0;
    for (const RecordEntry& x : all) others += x.slot == e.slot && !same(x);
    /* ponytail: three other entries a slot, so a 4th failed card write in a row loses the oldest (the card's save,
     * if it held that one); raise CONTENT_RECORD_PER_SLOT, with the caps above it, if that ever matters. */
    size_t skip = others > CONTENT_RECORD_PER_SLOT - 1 ? others - (CONTENT_RECORD_PER_SLOT - 1) : 0;  /* the oldest */
    std::vector<RecordEntry> keep;
    for (const RecordEntry& x : all) {
        if (x.slot == e.slot && (same(x) || (skip && skip--))) continue;
        keep.push_back(x);
    }
    keep.push_back(e);
    return keep;
}

bool content_record_lookup(const std::string& path, const std::vector<RecordEntry>& entries, int slot,
                           uint32_t checksum, uint32_t payload, RecordEntry* out, bool* from_bak, std::string* err) {
    const auto find = [&](const std::vector<RecordEntry>& es) -> const RecordEntry* {
        for (auto it = es.rbegin(); it != es.rend(); ++it)
            if (it->slot == slot && it->checksum == checksum && it->payload == payload) return &*it;
        return nullptr;
    };
    *from_bak = false;
    err->clear();
    if (const RecordEntry* e = find(entries)) return *out = *e, true;
    std::vector<RecordEntry> bak;
    const RecordEntry* e = content_record_load_backup(path, &bak, err) ? find(bak) : nullptr;
    if (e) *out = *e, *from_bak = true;
    return e != nullptr;
}

std::vector<RecordEntry> content_record_read_only(const std::string& path, std::string* why) try {
    std::vector<RecordEntry> out;
    std::string text;
    why->clear();
    if (path.empty()) return out;
    const int got = slurp(fs::u8path(path), &text);
    if (got) parse_file(got, text, &out, why);
    return out;
} catch (const std::exception& ex) {
    return *why = ex.what(), std::vector<RecordEntry>();
} catch (...) {
    return *why = "it could not be read", std::vector<RecordEntry>();
}

std::string content_record_missing(const std::string& name, const std::string& unread, const std::string& bak_err) {
    return "the record entry this game came from " +
           (unread.empty() ? "is gone from " + name : "was not searched for: " + name + " cannot be read (" + unread + ")") +
           "; " + (bak_err.empty() ? "its .bak does not hold it either" : bak_err) +
           ": raised Digimon and learned moves of packs not loaded are not carried into this save";
}

bool content_record_load_backup(const std::string& path, std::vector<RecordEntry>* out, std::string* err) try {
    std::string text, why;
    out->clear();
    err->clear();
    if (path.empty()) return false;
    const int got = slurp(fs::u8path(path + ".bak"), &text);
    if (!got) return false;  /* no backup: nothing to say */
    if (parse_file(got, text, out, &why)) return true;
    return *err = "its backup " + path + ".bak cannot be read (" + why + "): not searched", false;
} catch (const std::exception& ex) {
    out->clear();
    return *err = "its backup " + path + ".bak could not be read (" + ex.what() + "): not searched", false;
} catch (...) {
    return out->clear(), *err = "its backup " + path + ".bak could not be read: not searched", false;
}

uint32_t content_fnv(const uint8_t* p, size_t n) {
    uint32_t h = 2166136261u;
    for (size_t i = 0; i < n; ++i) h = (h ^ p[i]) * 16777619u;
    return h;
}

uint32_t content_payload_hash(const uint8_t* p) {
    uint32_t h = 2166136261u;
    for (uint32_t o = 0; o < 0x4E1u; ++o) {
        if ((o >= 0x1B8 && o < 0x1BC) || (o >= 0x27C && o < 0x280) || o == 0x3ED || o == 0x3EE) continue;
        h = (h ^ p[o]) * 16777619u;
    }
    return h;
}

uint32_t content_payload_checksum(const uint8_t* p) {
    uint32_t sum = 0;
    for (uint32_t o = 0; o < 0x4E4u; ++o) sum += p[o];
    for (uint32_t o = 0x500; o < 0xF00u; ++o) sum += p[o];
    return sum;
}

bool content_file_replace(const std::string& path, const std::string& bytes, std::string* why) try {
    return replace_durable(std::filesystem::u8path(path), bytes, why);
} catch (const std::exception& ex) {
    return *why = ex.what(), false;
}
