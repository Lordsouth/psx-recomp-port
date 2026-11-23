/* The content record's file format (content_record.h). */
#include "content_record.h"

#include <cstdio>
#include <sstream>
#include <stdexcept>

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
                    "format = " + std::to_string(CONTENT_RECORD_FORMAT) + "\n";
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
    }
    return t;
}

bool content_record_parse(const std::string& text, std::vector<RecordEntry>* out, std::string* err) {
    ContentValue root;
    if (!content_parse_toml(text, &root, err, CONTENT_RECORD_MAX_BYTES, CONTENT_RECORD_FILE_ITEMS)) return false;
    try {
        std::vector<RecordEntry> got;
        const Table& t = root.as_table();
        if (whole(need(t, "format"), "format", 1, 1 << 20) != CONTENT_RECORD_FORMAT)
            throw std::runtime_error("format " + std::to_string(t.at("format").as_integer()) + ", not " +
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
