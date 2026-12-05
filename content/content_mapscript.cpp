/* The map script compiler: see content_mapscript.h. Statements are parsed whole (every key resolved, every limit
 * checked, each error naming its line), then emitted with the section table in front. */
#include "content_mapscript.h"

#include "content_stock.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <map>
#include <utility>

namespace {
using Bytes = std::vector<uint8_t>;
constexpr size_t SCRIPT_MAX = 0x4000;  /* MAP_SCRIPT_BUFFER (docs/GAME.md 4.1) */
constexpr int PSTAT_SCRATCH = 90;      /* free and not saved (docs/GAME.md 4.7): the haul counts there the kinds the bag lacks */
constexpr int ARRIVAL = 0xFE;
constexpr int ARRIVAL_OWNER = 0xFF;    /* the narrator */

struct Fail { std::string why; int line; };

void put16(Bytes& b, unsigned v) { b.push_back(v & 0xFF), b.push_back((v >> 8) & 0xFF); }
void put32(Bytes& b, int32_t v) { for (int i = 0; i < 4; ++i) b.push_back((uint8_t)((uint32_t)v >> (8 * i))); }
void cat(Bytes& a, const Bytes& b) { a.insert(a.end(), b.begin(), b.end()); }

/* One glyph of the US font (docs/GAME.md 4.9): fullwidth Shift-JIS, high byte first. Punctuation is the pair the font
 * draws (Shift-JIS has no fullwidth apostrophe, so these are emitted, not encoded). 0 for a character with no glyph. */
unsigned glyph(char c) {
    if (c >= 'A' && c <= 'Z') return 0x8260 + (c - 'A');
    if (c >= 'a' && c <= 'z') return 0x8281 + (c - 'a');
    if (c >= '0' && c <= '9') return 0x824F + (c - '0');
    switch (c) {
        case ' ': return 0x8140;
        case '.': return 0x8142;
        case ',': return 0x8143;
        case '!': return 0x8149;
        case '?': return 0x8148;
        case '\'': return 0x8175;
        case '-': return 0x817C;
    }
    return 0;
}

/* A row of text: at most 28 characters of the glyph set. Empty string on success, else why not. */
std::string row_bytes(const std::string& s, Bytes* out) {
    if (s.size() > 28) return "a line is at most 28 characters (this one has " + std::to_string(s.size()) + ")";
    for (char c : s) {
        const unsigned g = glyph(c);
        if (!g) {
            char shown[16];
            std::snprintf(shown, sizeof shown, (unsigned char)c >= 0x20 && (unsigned char)c < 0x7F ? "'%c'" : "0x%02X", (unsigned char)c);
            return std::string("the character ") + shown + " has no glyph (use A-Z a-z 0-9 space . , ! ? ' -)";
        }
        out->push_back((uint8_t)(g >> 8)), out->push_back((uint8_t)g);
    }
    return "";
}

/* newmap_engine.dialog_text and say: rows joined by 0D 00, the box closed by 0D 00 00 00. */
Bytes say(int owner, const std::vector<Bytes>& rows) {
    Bytes b = {0x1B, (uint8_t)owner, 0x1A, 0};
    for (size_t i = 0; i < rows.size(); ++i) {
        if (i) b.push_back(0x0D), b.push_back(0);
        cat(b, rows[i]);
    }
    for (uint8_t v : {0x0D, 0x00, 0x00, 0x00}) b.push_back(v);
    return b;
}

/* The IF of docs/GAME.md 4.5: jump to `to` when trigger `t` is set. */
Bytes jump_if_set(unsigned t, unsigned to) {
    Bytes b = {0x19, 0, 0x01, 0};
    put16(b, t), put16(b, 0x18), put16(b, to);
    b.push_back(0x19), b.push_back(0);
    return b;
}

Bytes text_row(const char* s) { Bytes b; row_bytes(s, &b); return b; }

/* newmap_engine.haul_tail with the glade's own FULL, STACK and PURSE lines (the fixed v1 texts), owner 0xFF. `at` is
 * the offset of the section's win path from the script's start. Every path ends with FE 00. */
Bytes haul_tail(size_t at, unsigned trigger, const std::vector<std::pair<int, int>>& items, int bits,
                const std::vector<std::vector<Bytes>>& paid_pages) {
    const int owner = 0xFF;
    Bytes needs = text_row("Needs ");
    needs.push_back(0x04), needs.push_back(PSTAT_SCRATCH);
    cat(needs, text_row(" free slots."));
    const std::vector<Bytes> full_lines = {text_row("Not enough room in the bag."), needs, text_row("Then win again.")};
    const std::vector<Bytes> stack_lines = {text_row("An item stack is too full."), text_row("Use some up."),
                                            text_row("Then win again.")};
    const std::vector<Bytes> purse_lines = {text_row("Your purse is too full."), text_row("Spend some bits first."),
                                            text_row("Then win again.")};
    const size_t K = items.size();
    const size_t purse_len = 2 + 8 + 4 + 2, count_len = 4 + K * 18, pre_len = 2 + 6 * K + 4 + 2;
    const size_t give_len = 4 + jump_if_set(0, 0).size();
    Bytes paid = {0x2A, 0};
    put32(paid, bits);
    paid.push_back(0x1C), paid.push_back(0), put16(paid, trigger);
    for (const auto& page : paid_pages) cat(paid, say(owner, page));
    paid.push_back(0xFE), paid.push_back(0);
    Bytes full = say(owner, full_lines);
    full.push_back(0xFE), full.push_back(0);
    const size_t pre_at = at + jump_if_set(trigger, 0).size();
    const size_t give_at = pre_at + pre_len + purse_len;
    const size_t paid_at = give_at + K * give_len;
    const size_t end = paid_at + paid.size() - 2;
    const size_t roll = end + 2;
    const size_t count_at = roll + 4 * K;
    const size_t stack = count_at + count_len + full.size();
    const size_t purse = stack + say(owner, stack_lines).size() + 2;
    Bytes pre = {0x19, 0};
    for (size_t i = 0; i < K; ++i) {
        for (uint8_t v : {(uint8_t)(i == 0 ? 0x24 : 0x64), (uint8_t)0, (uint8_t)items[i].first, (uint8_t)4}) pre.push_back(v);
        put16(pre, 99 - items[i].second);
    }
    pre.push_back(0x10), pre.push_back(0), put16(pre, stack), pre.push_back(0x19), pre.push_back(0);
    for (uint8_t v : {0x19, 0x00, 0x25, 0x00, 0x00, 0x04}) pre.push_back(v);
    put32(pre, 999999 - bits);
    pre.push_back(0x10), pre.push_back(0), put16(pre, purse), pre.push_back(0x19), pre.push_back(0);
    Bytes count = {0x1E, 0, (uint8_t)PSTAT_SCRATCH, 0};
    for (size_t i = 0; i < K; ++i) {
        const size_t after = count_at + count.size() + 14 + 4;
        for (uint8_t v : {0x19, 0x00, 0x24, 0x00, (int)items[i].first, 0x00, 0x00, 0x00}) count.push_back((uint8_t)v);
        count.push_back(0x18), count.push_back(0), put16(count, after), count.push_back(0x19), count.push_back(0);
        for (uint8_t v : {0x1F, 0x00, PSTAT_SCRATCH, 0x01}) count.push_back((uint8_t)v);
    }
    Bytes gives, removes;
    for (size_t k = 0; k < K; ++k) {
        for (uint8_t v : {(uint8_t)0x28, (uint8_t)0, (uint8_t)items[k].first, (uint8_t)items[k].second}) gives.push_back(v);
        cat(gives, jump_if_set(0, roll + 4 * (K - k)));
    }
    for (size_t k = K; k-- > 0;)
        for (uint8_t v : {(uint8_t)0x29, (uint8_t)0, (uint8_t)items[k].first, (uint8_t)items[k].second}) removes.push_back(v);
    Bytes s = jump_if_set(trigger, end);
    for (const Bytes* p : {&pre, &gives, &paid, &removes, &count, &full}) cat(s, *p);
    cat(s, say(owner, stack_lines)), s.push_back(0xFE), s.push_back(0);
    cat(s, say(owner, purse_lines)), s.push_back(0xFE), s.push_back(0);
    return s;
}

/* ---- parsing ---- */
struct Tok { std::string s; bool quoted; };

std::vector<Tok> tokens(const std::string& line, std::string* why) {
    std::vector<Tok> t;
    for (size_t i = 0; i < line.size();) {
        const char c = line[i];
        if (c == ' ' || c == '\t' || c == '\r') ++i;
        else if (c == '#') break;
        else if (c == ',') t.push_back({",", false}), ++i;
        else if (c == '"') {
            const size_t e = line.find('"', i + 1);
            if (e == std::string::npos) return *why = "a quote is not closed", t;
            t.push_back({line.substr(i + 1, e - i - 1), true});
            i = e + 1;
        } else {
            size_t e = i;
            while (e < line.size() && !strchr(" \t\r,#\"", line[e])) ++e;
            t.push_back({line.substr(i, e - i), false});
            i = e;
        }
    }
    return t;
}

bool number(const std::string& s, long long lo, long long hi, long long* v) {
    if (s.empty() || s.size() > 9) return false;
    for (char c : s) if (c < '0' || c > '9') return false;
    *v = std::stoll(s);
    return *v >= lo && *v <= hi;
}

struct Stmt {
    enum Kind { SAY, BATTLE, REWARD, WARP, END } kind;
    int line;
    std::vector<Bytes> rows;                    /* SAY */
    unsigned trigger = 0;                       /* REWARD */
    std::vector<std::pair<int, int>> items;
    int bits = 0;
    std::vector<std::vector<Bytes>> pages;
    int row = 0, exit = 0;                      /* WARP */
    bool skip = false;                          /* names a key with no value now (MAP_KEY_UNBOUND): emits nothing */
};
struct Section { int id; int line; std::vector<Stmt> body; bool closed = false; };

/* "<file>:<line>: " as errors name a line ("line <n>: " for an empty file name) */
std::string at_line(const std::string& file, int line) {
    return (file.empty() ? "line " : file + ":") + std::to_string(line) + ": ";
}

std::string section_name(int id) { return id == ARRIVAL ? "arrival" : std::to_string(id); }

bool run(const std::string& text, const std::string& file, const MapKeyResolver& keys, MapScriptOut* out, Fail* f) {
    std::vector<Section> sections;
    int n = 0;
    size_t at = 0;
    const auto fail = [&](const std::string& why) { return *f = {why, n}, false; };
    while (at < text.size()) {
        size_t e = text.find('\n', at);
        if (e == std::string::npos) e = text.size();
        const std::string line = text.substr(at, e - at);
        at = e + 1;
        ++n;
        std::string why;
        const std::vector<Tok> t = tokens(line, &why);
        if (!why.empty()) return fail(why);
        if (t.empty()) continue;
        if (t[0].quoted) return fail("a statement starts with a keyword");
        const std::string& k = t[0].s;
        long long v = 0;
        if (k == "section") {
            if (!sections.empty() && !sections.back().closed)
                return *f = {"section " + section_name(sections.back().id) + " (line " + std::to_string(sections.back().line) +
                                 ") has no end before this section", n}, false;
            int id;
            if (t.size() == 2 && t[1].s == "arrival") id = ARRIVAL;
            else if (t.size() == 3 && t[1].s == "talk") {
                if (!number(t[2].s, 0, 99999, &v)) return fail("a talk section is a number, 5 to 12");
                if (v < 5 || v > 12) return fail("talk " + t[2].s + ": a talk section is 5 to 12");
                id = (int)v;
            } else return fail("expected `section arrival` or `section talk <5-12>`");
            for (const Section& s : sections)
                if (s.id == id) return fail("this section is also at line " + std::to_string(s.line));
            sections.push_back({id, n, {}, false});
            continue;
        }
        if (sections.empty() || sections.back().closed) return fail("`" + k + "` is outside a section (open one with `section`)");
        Section& sec = sections.back();
        Stmt st{Stmt::END, n};
        const bool after_reward = !sec.body.empty() && sec.body.back().kind == Stmt::REWARD;
        if (after_reward && k != "end") return fail("`" + k + "` can never run: every path of a reward ends the script");
        if (k == "end") {
            if (t.size() != 1) return fail("`end` takes nothing");
            sec.closed = true;
        } else if (k == "battle") {
            if (t.size() != 1) return fail("`battle` takes nothing");
            st.kind = Stmt::BATTLE;
        } else if (k == "say") {
            st.kind = Stmt::SAY;
            if (t.size() < 2) return fail("`say` needs a quoted line");
            if (t.size() > 4) return fail("a box is 1 to 3 lines (this one has " + std::to_string(t.size() - 1) + ")");
            for (size_t i = 1; i < t.size(); ++i) {
                if (!t[i].quoted) return fail("a line is written in double quotes");
                Bytes row;
                const std::string w = row_bytes(t[i].s, &row);
                if (!w.empty()) return fail(w);
                st.rows.push_back(row);
            }
        } else if (k == "warp") {
            st.kind = Stmt::WARP;
            const char* usage = "expected `warp <map key> <arrival>` (a stock exit number 0-255, or a pack screen's arrival name)";
            if (t.size() != 3 || t[1].quoted) return fail(usage);
            st.row = keys.map_row(t[1].s);
            st.skip = st.row == MAP_KEY_UNBOUND;
            if (!st.skip && (st.row < 0 || st.row > 255)) return fail("unknown map key " + t[1].s);
            if (st.skip)  /* its arrival is not looked up: the screen has no row to read it from */
                out->skipped.push_back(at_line(file, n) + "warp " + t[1].s +
                                       ": the screen has no row now, so this warp does nothing");
            else if (t[1].s.compare(0, 6, "stock:") == 0) {
                if (!number(t[2].s, 0, 255, &v)) return fail(usage);
                st.exit = (int)v;
            } else {
                st.exit = keys.arrival(t[1].s, t[2].s);
                if (st.exit < 0 || st.exit > 255)
                    return fail("unknown arrival \"" + t[2].s + "\" of " + t[1].s);
            }
            if (std::find(out->map_keys.begin(), out->map_keys.end(), t[1].s) == out->map_keys.end())
                out->map_keys.push_back(t[1].s);
        } else if (k == "reward") {
            st.kind = Stmt::REWARD;
            const char* usage = "expected `reward flag <trigger> items <key> <n>[, <key> <n>...] money <bits>`";
            size_t i = 1;
            std::vector<std::string> item_keys;
            if (t.size() < 8 || t[i].s != "flag" || !number(t[i + 1].s, 0, 0xFFFF, &v)) return fail(usage);
            st.trigger = (unsigned)v;
            i += 2;
            if (t[i++].s != "items") return fail(usage);
            for (;;) {
                if (i + 1 >= t.size() || t[i].quoted) return fail(usage);
                const int id = keys.item(t[i].s);
                if (id == MAP_KEY_UNBOUND && !st.skip) {
                    st.skip = true;
                    out->skipped.push_back(at_line(file, n) + "reward: " + t[i].s + " cannot be bound now, so this "
                                           "reward gives nothing and its flag stays unset");
                } else if (id != MAP_KEY_UNBOUND && (id < 0 || id > 255)) return fail("unknown item key " + t[i].s);
                if (std::find(item_keys.begin(), item_keys.end(), t[i].s) != item_keys.end())
                    return fail("item key " + t[i].s + " is named twice in one reward");
                item_keys.push_back(t[i].s);
                if (!number(t[i + 1].s, 1, 99, &v)) return fail("an amount is 1 to 99 (the stack limit)");
                st.items.push_back({id, (int)v});
                i += 2;
                if (i < t.size() && t[i].s == ",") { ++i; continue; }
                break;
            }
            if (i + 2 != t.size() || t[i].s != "money" || !number(t[i + 1].s, 1, 999999, &v))
                return fail("money is 1 to 999999 bits: " + std::string(usage));
            st.bits = (int)v;
            if (st.skip) {  /* no paid boxes: item_name is never asked for a value it was not given */
                sec.body.push_back(st);
                continue;
            }
            std::vector<std::string> lines;
            for (const auto& [id, amount] : st.items) lines.push_back("Got " + keys.item_name(id) + " x" + std::to_string(amount) + "!");
            lines.push_back("Got " + std::to_string(st.bits) + " bits!");
            for (size_t p = 0; p < lines.size(); p += 3) {
                std::vector<Bytes> page;
                for (size_t j = p; j < lines.size() && j < p + 3; ++j) {
                    Bytes row;
                    const std::string w = row_bytes(lines[j], &row);
                    if (!w.empty()) return fail("the paid box line \"" + lines[j] + "\": " + w);
                    page.push_back(row);
                }
                st.pages.push_back(page);
            }
        } else return fail("unknown statement `" + k + "`");
        sec.body.push_back(st);
    }
    if (!sections.empty() && !sections.back().closed)
        return *f = {"section " + section_name(sections.back().id) + " has no end", sections.back().line}, false;

    /* the table: u16 first-body offset, {section, offset} pairs, 0xFFFF; then the bodies in order */
    Bytes b;
    const size_t table = 2 + 4 * sections.size() + 2;
    std::vector<size_t> starts;
    // bodies are emitted after the table, so offsets are known as we go
    Bytes bodies;
    for (const Section& s : sections) {
        starts.push_back(table + bodies.size());
        for (const Stmt& st : s.body) {
            if (st.skip) continue;
            switch (st.kind) {
                case Stmt::SAY: cat(bodies, say(s.id == ARRIVAL ? ARRIVAL_OWNER : s.id, st.rows)); break;
                case Stmt::BATTLE: for (uint8_t v : {0x27, 0x00, 0x67, 0x00, 0x01, 0x00, 0x66, 0x00}) bodies.push_back(v); break;
                case Stmt::WARP:
                    for (uint8_t v : {(uint8_t)0x4B, (uint8_t)st.row, (uint8_t)st.exit, (uint8_t)0xFF}) bodies.push_back(v);
                    break;
                case Stmt::REWARD: cat(bodies, haul_tail(table + bodies.size(), st.trigger, st.items, st.bits, st.pages)); break;
                case Stmt::END:  /* every path of a reward emitted has ended already */
                    if (&st == &s.body[0] || (&st - 1)->kind != Stmt::REWARD || (&st - 1)->skip)
                        bodies.push_back(0xFE), bodies.push_back(0);
                    break;
            }
        }
    }
    put16(b, (unsigned)table);
    for (size_t i = 0; i < sections.size(); ++i) put16(b, sections[i].id), put16(b, (unsigned)starts[i]);
    put16(b, 0xFFFF);
    cat(b, bodies);
    if (b.size() > SCRIPT_MAX)
        return *f = {"the script compiles to " + std::to_string(b.size()) + " bytes: the game reads at most " +
                         std::to_string(SCRIPT_MAX) + " (0x4000)", 0}, false;
    out->bytes = std::move(b);
    return true;
}
}  // namespace

bool content_mapscript_compile(const std::string& text, const std::string& file, const MapKeyResolver& keys,
                               MapScriptOut* out, std::string* err) {
    *out = {};
    Fail f{"", 0};
    if (run(text, file, keys, out, &f)) return true;
    *out = {};
    if (f.line == 0) *err = (file.empty() ? "" : file + ": ") + f.why;
    else *err = at_line(file, f.line) + f.why;
    return false;
}

MapKeyResolver content_mapscript_offline(const StockCatalog* stock,
                                         const std::map<std::string, std::vector<std::string>>* arrivals) {
    const auto kind = [](const std::string& key, const char* type, std::string* name, bool* is_stock) {
        const std::string mid = std::string(":") + type + "/";
        const size_t at = key.find(mid);
        if (at == std::string::npos || at == 0 || at + mid.size() == key.size()) return false;
        *is_stock = key.compare(0, at, "stock") == 0;
        *name = key.substr(at + mid.size());
        return true;
    };
    MapKeyResolver r;
    r.item = [=](const std::string& key) {
        std::string name;
        bool is_stock;
        if (!kind(key, "item", &name, &is_stock)) return -1;
        if (!is_stock || !stock) return 128;
        const auto it = std::find(stock->items.begin(), stock->items.end(), name);
        return it == stock->items.end() ? -1 : (int)(it - stock->items.begin());
    };
    r.map_row = [=](const std::string& key) {
        std::string name;
        bool is_stock;
        if (!kind(key, "map", &name, &is_stock)) return -1;
        if (!is_stock || !stock) return 239;
        const auto it = stock->map_rows.find(name);
        return it == stock->map_rows.end() ? -1 : it->second;
    };
    r.arrival = [=](const std::string& key, const std::string& name) {
        if (!arrivals) return 0;
        const auto it = arrivals->find(key);
        if (it == arrivals->end()) return -1;
        const auto at = std::find(it->second.begin(), it->second.end(), name);
        return at == it->second.end() ? -1 : (int)(at - it->second.begin());
    };
    r.item_name = [=](int id) {
        return stock && id >= 0 && (size_t)id < stock->item_names.size() ? stock->item_names[id] : std::string("Pack item");
    };
    return r;
}
