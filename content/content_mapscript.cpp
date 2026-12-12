/* The map script compiler: see content_mapscript.h. Statements are parsed whole (every key resolved, every limit
 * checked, each error naming its line), then emitted with the section table in front. */
#include "content_mapscript.h"

#include "content_schema.h"
#include "content_services.h"
#include "content_stock.h"

#include <algorithm>
#include <cstdio>
#include <cstring>
#include <map>
#include <sstream>
#include <utility>

namespace {
using Bytes = std::vector<uint8_t>;
constexpr size_t SCRIPT_MAX = 0x4000;  /* MAP_SCRIPT_BUFFER (docs/GAME.md 4.1) */
constexpr int PSTAT_SCRATCH = 90;      /* free and not saved (docs/GAME.md 4.7): the haul counts there the kinds the bag lacks */
constexpr int ARRIVAL = 0xFE;
constexpr int ARRIVAL_OWNER = 0xFF;    /* the narrator */
constexpr int TAMER_OWNER = 0xFD;      /* a selection's speaker, as stock's (docs/GAME.md 4.5) */
constexpr size_t NAME_MAX = 24;        /* CONTENT_VAR_NAME_MAX: a flag is named as a pack variable */
constexpr int STOCK_TRIGGERS = 800;    /* docs/GAME.md 4.8 */
constexpr size_t NEST_MAX = 8;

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

/* One line of a `say` or `text`: row_bytes, and in a `text full` line (allow_free) the token {free}, the control code 04
 * with the scratch pstat, which prints how many free slots a haul needs. {free} counts as 2 characters of the 28. */
std::string line_bytes(const std::string& s, bool allow_free, Bytes* out) {
    const size_t at = s.find("{free}");
    if (at == std::string::npos) return row_bytes(s, out);
    if (!allow_free) return "{free} is only for a `text full` line";
    if (s.find("{free}", at + 6) != std::string::npos) return "{free} may appear once in a line";
    const std::string a = s.substr(0, at), b = s.substr(at + 6);
    if (a.size() + b.size() + 2 > 28) return "a line is at most 28 characters ({free} counts as 2)";
    std::string w = row_bytes(a, out);
    if (!w.empty()) return w;
    out->push_back(0x04), out->push_back(PSTAT_SCRATCH);
    return row_bytes(b, out);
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

/* The IF of docs/GAME.md 4.5 with one test, of trigger `t` (cond 0: set, 1: clear), jumping to `to` when it fails.
 * The jump's u16 is at byte IF_TO. */
constexpr size_t IF_TO = 8;
Bytes if_not(unsigned cond, unsigned t, unsigned to) {
    Bytes b = {0x19, 0, (uint8_t)cond, 0};
    put16(b, t), put16(b, 0x18), put16(b, to);
    b.push_back(0x19), b.push_back(0);
    return b;
}

/* The IF of a statement's test (docs/GAME.md 4.5), its jump 0: the trigger form (`if_not`), the item count
 * `19 00 24 00 item op u16 18 00 to 19 00` (14 B) or money `19 00 25 00 00 op s32 18 00 to 19 00` (16 B). In every
 * form the jump's u16 is the last 4 bytes' first 2, so its offset is the form's own (8, 10, 12): size - 4. */
Bytes if_test(unsigned test, unsigned cond_or_op, unsigned id, int32_t value) {
    if (test == 0) return if_not(cond_or_op, id, 0);
    Bytes b = {0x19, 0, (uint8_t)test, 0};
    if (test == 0x24) b.push_back((uint8_t)id), b.push_back((uint8_t)cond_or_op), put16(b, (unsigned)value);
    else b.push_back(0), b.push_back((uint8_t)cond_or_op), put32(b, value);
    for (int v : {0x18, 0x00, 0x00, 0x00, 0x19, 0x00}) b.push_back((uint8_t)v);
    return b;
}

/* Jump to `to` when trigger `t` is set. */
Bytes jump_if_set(unsigned t, unsigned to) { return if_not(1, t, to); }

Bytes text_row(const char* s) { Bytes b; row_bytes(s, &b); return b; }

/* The boxes a reward shows when it refuses: a line list each. Empty: the default (glade's v1 texts for a haul, the
 * factory's FULL_LINES for a reward without money). */
struct Refusals { std::vector<Bytes> full, stack, purse; };

/* newmap_engine.haul_tail. `at` is the offset of the section's win path from the script's start. Every path ends with
 * FE 00. Every box is `owner`'s; a box with no lines of its own shows the glade's fixed v1 text. */
Bytes haul_tail(size_t at, unsigned trigger, const std::vector<std::pair<int, int>>& items, int bits,
                const std::vector<std::vector<Bytes>>& paid_pages, const Refusals& own, int owner) {
    Bytes needs = text_row("Needs ");
    needs.push_back(0x04), needs.push_back(PSTAT_SCRATCH);
    cat(needs, text_row(" free slots."));
    const std::vector<Bytes> full_lines = !own.full.empty() ? own.full
        : std::vector<Bytes>{text_row("Not enough room in the bag."), needs, text_row("Then win again.")};
    const std::vector<Bytes> stack_lines = !own.stack.empty() ? own.stack
        : std::vector<Bytes>{text_row("An item stack is too full."), text_row("Use some up."), text_row("Then win again.")};
    const std::vector<Bytes> purse_lines = !own.purse.empty() ? own.purse
        : std::vector<Bytes>{text_row("Your purse is too full."), text_row("Spend some bits first."),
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

/* newmap_engine.reward_tail: a reward of items alone, all or nothing. A failed give jumps to the rollback for that
 * position, which takes back what went in (in the order given), shows the full box and ends with the flag clear. */
Bytes reward_tail(size_t at, unsigned trigger, const std::vector<std::pair<int, int>>& items,
                  const std::vector<std::vector<Bytes>>& paid_pages, const Refusals& own, int owner) {
    const std::vector<Bytes> full_lines = !own.full.empty() ? own.full
        : std::vector<Bytes>{text_row("Your bag is full."), text_row("Make room and come back.")};
    Bytes paid = {0x1C, 0};
    put16(paid, trigger);
    for (const auto& page : paid_pages) cat(paid, say(owner, page));
    paid.push_back(0xFE), paid.push_back(0);
    const size_t K = items.size(), give_len = 4 + jump_if_set(0, 0).size();
    std::vector<Bytes> rollback;
    for (size_t k = 0; k < K; ++k) {
        Bytes r;
        for (size_t j = 0; j < k; ++j)
            for (uint8_t v : {(uint8_t)0x29, (uint8_t)0, (uint8_t)items[j].first, (uint8_t)items[j].second}) r.push_back(v);
        cat(r, say(owner, full_lines));
        r.push_back(0xFE), r.push_back(0);
        rollback.push_back(r);
    }
    const size_t end = at + jump_if_set(0, 0).size() + give_len * K + paid.size() - 2;
    Bytes s = jump_if_set(trigger, end);
    size_t to = end + 2;
    std::vector<size_t> starts;
    for (const Bytes& r : rollback) starts.push_back(to), to += r.size();
    for (size_t k = 0; k < K; ++k) {
        for (uint8_t v : {(uint8_t)0x28, (uint8_t)0, (uint8_t)items[k].first, (uint8_t)items[k].second}) s.push_back(v);
        cat(s, jump_if_set(0, starts[k]));
    }
    cat(s, paid);
    for (const Bytes& r : rollback) cat(s, r);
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

/* A 32-bit whole number, a minus sign allowed. */
bool whole(const std::string& s, int32_t* v) {
    const size_t neg = !s.empty() && s[0] == '-';
    if (s.size() == neg || s.size() - neg > 10) return false;
    for (size_t i = neg; i < s.size(); ++i) if (s[i] < '0' || s[i] > '9') return false;
    const long long n = std::stoll(s);
    if (n < INT32_MIN || n > INT32_MAX) return false;
    return *v = (int32_t)n, true;
}

struct Stmt {
    enum Kind { SAY, BATTLE, REWARD, WARP, END, TRIGGER, IF, ELSE, ENDIF, FIGHT, SERVICE, GIVE, CHOICE, CASE, ENDCHOICE, MUSIC, SHOP } kind;
    int line;
    std::vector<Bytes> rows;                    /* SAY, CHOICE */
    std::vector<int> team;                      /* FIGHT: the characters' talk script ids */
    unsigned trigger = 0;                       /* REWARD */
    std::vector<std::pair<int, int>> items;
    int bits = 0;                               /* REWARD; GIVE: the amount or bits; IF item, money: the operand;
                                                   MUSIC: the variant */
    bool money = false, speaker = false;        /* REWARD: the haul form (with money); the owner is the section's */
    Refusals own;                               /* REWARD: `text full|stack|purse` */
    std::vector<std::vector<Bytes>> pages;
    int row = 0, exit = 0;                      /* WARP */
    unsigned op = 0, id = 0;                    /* TRIGGER: 1C or 1D and the id; IF: the cond (0 set, 1 clear) or the
                                                   game's compare op, the trigger or item; GIVE: 28-2B, the item;
                                                   CASE: its number; MUSIC: the font (0xFF: resetBGM); SHOP: the
                                                   shop's index */
    unsigned test = 0;                          /* IF: 0 a trigger, 0x24 an item count, 0x25 money */
    int ref = -1, place = -1;                   /* IF, ELSE, CASE, ENDCHOICE: the label jumped to (CHOICE: the first
                                                   case's, one a row); ELSE, ENDIF, CASE, ENDCHOICE: the label placed */
    bool skip = false;                          /* names a key with no value now (MAP_KEY_UNBOUND): emits nothing */
};
/* `music <font 0-33> [variant <0-10>]` into *st: the font (0 stops the music: 0xFF, resetBGM) and the variant,
 * pstat 0xF5 (docs/GAME.md 11.1). Empty string on success, else why not. */
std::string music(const std::vector<Tok>& t, Stmt* st) {
    const char* usage = "expected `music <font 0-33> [variant <0-10>]`";
    long long font = 0, variant = 0;
    if ((t.size() != 2 && t.size() != 4) || t[1].quoted || (t.size() == 4 && (t[2].s != "variant" || t[3].quoted)) ||
        !number(t[1].s, 0, 99999, &font))
        return usage;
    if (font > 33) return "a music font is 0 to 33 (0 stops the music)";
    if (t.size() == 4) {
        if (!font) return "`music 0` stops the music: it takes no variant";
        if (!number(t[3].s, 0, 99999, &variant)) return usage;
        if (variant > 10) return "a music variant is 0 to 10";
    }
    st->kind = Stmt::MUSIC, st->id = font ? (unsigned)font : 0xFF, st->bits = (int)variant;
    return "";
}

/* `shop <name>` in section `section` into *st: the index of the screen's [[shop]] of that name. Empty string on
 * success, else why not. */
std::string shop(const std::vector<Tok>& t, const std::vector<MapShop>* shops, int section, Stmt* st) {
    if (t.size() != 2 || t[1].quoted) return "expected `shop <name>`";
    if (section == ARRIVAL) return "`shop` needs a talk section: the arrival has no one to speak";
    for (size_t i = 0; shops && i < shops->size(); ++i)
        if ((*shops)[i].name == t[1].s) return st->kind = Stmt::SHOP, st->id = (unsigned)i, "";
    return "unknown shop " + t[1].s + " (a [[shop]] name of this screen)";
}

/* `<pack>:move/<name>` (a stock: key too: it names no pack move, so it teaches nothing and is never known); whether
 * some pack holds it is stage 4's question. */
bool move_key(const Tok& t) {
    const size_t at = t.s.find(":move/");
    return !t.quoted && at != std::string::npos && at > 0 && at + 6 < t.s.size();
}

struct Section {
    int id; int line; std::vector<Stmt> body; bool closed = false;
    Bytes head;                     /* before the body: the spawns */
    std::vector<size_t> head_jumps; /* where head holds a u16 jump target counted from the head's start */
};
/* An open `if`: its labels, past its branch and its end; fold 1 or 0: an `if item` on an item with no value now, its
 * true or false branch the one emitted. An open `choice`: its first case's label (one a row), its end, the rows and the
 * next case's number. */
struct Block {
    int line; int no, end; bool has_else;
    int fold = -1;
    bool choice = false;
    int rows = 0, next = 1;
};
const char* const OPS[] = {"==", "!=", "<", "<=", ">", ">="};  /* Cmp's order */
const uint8_t GAME_OP[] = {0, 1, 5, 3, 4, 2};                  /* scriptCompareValue's codes, in Cmp's order */

/* "<file>:<line>: " as errors name a line ("line <n>: " for an empty file name) */
std::string at_line(const std::string& file, int line) {
    return (file.empty() ? "line " : file + ":") + std::to_string(line) + ": ";
}

std::string section_name(int id) { return id == ARRIVAL ? "arrival" : std::to_string(id); }

bool run(const std::string& text, const std::string& file, const MapKeyResolver& keys, const MapSpawns& spawns,
         MapScriptOut* out, Fail* f) {
    std::vector<Section> sections;
    std::vector<Block> blocks;  /* the open ifs of the section being read */
    struct Pending { int line = 0; Refusals r; std::vector<std::vector<Bytes>> paid; bool free = false; } pend;  /* `text` lines waiting for their reward */
    int n = 0, labels = 0;
    size_t at = 0;
    const auto fail = [&](const std::string& why) { return *f = {why, n}, false; };
    /* A use's call id, *id; else false with the error. */
    const auto call_id = [&](CallUse use, unsigned* id) {
        use.line = n;
        const bool move = use.kind == CallKind::Teach || use.kind == CallKind::Knows;  /* its key was checked by the caller */
        if (!move && (use.var.empty() || use.var.size() > NAME_MAX || !content_name_valid(use.var)))
            return fail("a flag or variable name is 1 to " + std::to_string(NAME_MAX) + " of a-z, 0-9 and _");
        const int v = keys.call ? keys.call(use) : -1;
        if (v < CALL_BAND || v >= CALL_BAND + (int)CALL_MAX)
            return fail("no call id for " + std::string(move ? "move " : use.kind == CallKind::Flag ? "flag " : "variable ") + use.var +
                        ": the script is compiled without its pack's call table");
        return *id = (unsigned)v, true;
    };
    /* the innermost open block's refusal at an `end` or the file's end */
    const auto unclosed = [&]() {
        const Block& b = blocks.back();
        return *f = {b.choice ? "this `choice` has no `endchoice`" : "this `if` has no `endif`", b.line}, false;
    };
    /* `k` closes or continues the innermost block, which must be a choice (or an if): else false with why not */
    const auto top_is = [&](bool choice, const std::string& k) {
        if (!blocks.empty() && blocks.back().choice == choice) return true;
        if (std::none_of(blocks.begin(), blocks.end(), [&](const Block& b) { return b.choice == choice; }))
            return fail("`" + k + "` has no `" + (choice ? "choice" : "if") + "`");
        const Block& b = blocks.back();
        return fail(std::string("the `") + (b.choice ? "choice" : "if") + "` at line " + std::to_string(b.line) +
                    " has no `" + (b.choice ? "endchoice" : "endif") + "` before this `" + k + "`");
    };
    const auto trigger_no = [&](const std::string& s, const char* usage, unsigned* id) {
        long long v = 0;
        if (!number(s, 0, 99999, &v)) return fail(usage);
        if (v >= STOCK_TRIGGERS) return fail("a stock trigger is 0 to " + std::to_string(STOCK_TRIGGERS - 1));
        return *id = (unsigned)v, true;
    };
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
            pend = {};
            sections.push_back({id, n, {}, false});
            continue;
        }
        if (sections.empty() || sections.back().closed) return fail("`" + k + "` is outside a section (open one with `section`)");
        Section& sec = sections.back();
        Stmt st{Stmt::END, n};
        /* In the branch of a folded `if item` that is not emitted, every statement is still checked (and its flags
         * named, so call ids stay as at load) but compiles to nothing and says nothing (out->skipped kept as it was). */
        const bool was_dead = std::any_of(blocks.begin(), blocks.end(),
                                          [](const Block& b) { return b.fold >= 0 && (b.fold == 1) == b.has_else; });
        const size_t warned = out->skipped.size();
        const auto keep = [&](Stmt s) {
            if (was_dead) s.skip = true, out->skipped.resize(warned);
            sec.body.push_back(std::move(s));
        };
        if (!blocks.empty() && blocks.back().choice && blocks.back().next == 1 && k != "case")
            return fail("after `choice` comes `case 1`");
        const Stmt::Kind last = sec.body.empty() ? Stmt::END : sec.body.back().kind;
        if ((last == Stmt::REWARD || last == Stmt::SERVICE) && k != "end" && k != "else" && k != "endif" && k != "case" &&
            k != "endchoice")
            return fail("`" + k + "` can never run: " +
                        (last == Stmt::REWARD ? "every path of a reward ends the script" : "a `service` leaves the script"));
        if (k == "end") {
            if (t.size() != 1) return fail("`end` takes nothing");
            if (!blocks.empty()) return unclosed();
            if (pend.line) return *f = {"`text` lines are for the `reward` after them: there is none", pend.line}, false;
            sec.closed = true;
        } else if (k == "battle") {
            if (t.size() != 1) return fail("`battle` takes nothing");
            st.kind = Stmt::BATTLE;
        } else if (k == "fight") {
            st.kind = Stmt::FIGHT;
            if (t.size() < 2 || t.size() > 4) return fail("expected `fight <character> [<character> [<character>]]`");
            std::string names;
            for (size_t i = 1; i < t.size(); ++i) {
                const int sid = t[i].quoted || !keys.character ? -1 : keys.character(t[i].s);
                if (sid != MAP_KEY_UNBOUND && (sid < 0 || sid > 0xFE))
                    return fail("unknown character " + t[i].s + " (a [[character]] name)");
                for (size_t j = 1; j < i; ++j)
                    if (t[j].s == t[i].s) return fail(t[i].s + " is named twice in one fight");
                names += (i > 1 ? ", " : "") + t[i].s;
                if (sid != MAP_KEY_UNBOUND) st.team.push_back(sid);  /* one not standing now is left out */
            }
            st.skip = st.team.empty();
            if (st.skip)
                out->skipped.push_back(at_line(file, n) + "fight " + names + ": none of them stands now, so this "
                                                          "fight does nothing");
        } else if (k == "text") {
            const std::string what = t.size() > 1 ? t[1].s : "";
            if (t.size() < 3 || t.size() > 5 || (what != "paid" && what != "full" && what != "stack" && what != "purse"))
                return fail("expected `text paid|full|stack|purse \"<line>\" [\"<line>\" [\"<line>\"]]` (1 to 3 lines)");
            std::vector<Bytes> rows;
            for (size_t i = 2; i < t.size(); ++i) {
                if (!t[i].quoted) return fail("a line is written in double quotes");
                Bytes row;
                const std::string w = line_bytes(t[i].s, what == "full", &row);
                if (!w.empty()) return fail(w);
                pend.free = pend.free || t[i].s.find("{free}") != std::string::npos;
                rows.push_back(row);
            }
            std::vector<Bytes>* slot = what == "full" ? &pend.r.full : what == "stack" ? &pend.r.stack : &pend.r.purse;
            if (what == "paid") pend.paid.push_back(rows);  /* one box each; repeat for more */
            else if (!slot->empty()) return fail("`text " + what + "` is given twice for one reward");
            else *slot = rows;
            if (!pend.line) pend.line = n;
            continue;
        } else if (k == "say") {
            st.kind = Stmt::SAY;
            if (t.size() < 2) return fail("`say` needs a quoted line");
            if (t.size() > 4) return fail("a box is 1 to 3 lines (this one has " + std::to_string(t.size() - 1) + ")");
            for (size_t i = 1; i < t.size(); ++i) {
                if (!t[i].quoted) return fail("a line is written in double quotes");
                Bytes row;
                const std::string w = line_bytes(t[i].s, false, &row);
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
            const char* usage = "expected `reward flag <trigger> items <key> <n>[, <key> <n>...] [money <bits>] [speaker]`";
            size_t i = 1;
            std::vector<std::string> item_keys;
            if (t.size() < 6 || t[i].s != "flag") return fail(usage);
            if (!trigger_no(t[i + 1].s, usage, &st.trigger)) return false;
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
            if (i < t.size() && t[i].s == "money") {
                if (i + 1 >= t.size() || !number(t[i + 1].s, 1, 999999, &v))
                    return fail("money is 1 to 999999 bits: " + std::string(usage));
                st.money = true, st.bits = (int)v;
                i += 2;
            }
            if (i < t.size() && t[i].s == "speaker") st.speaker = true, ++i;
            if (i != t.size()) return fail(usage);
            if (st.speaker && sec.id == ARRIVAL) return fail("`speaker` needs a talk section: the arrival has no one to speak");
            if (!st.money && (!pend.r.stack.empty() || !pend.r.purse.empty() || pend.free))
                return fail("`text stack`, `text purse` and {free} belong to a reward with `money`");
            st.own = pend.r;
            const auto paid = pend.paid;
            pend = {};
            if (st.skip) {  /* no paid boxes: item_name is never asked for a value it was not given */
                keep(st);
                continue;
            }
            std::vector<std::string> lines;
            for (const auto& [id, amount] : st.items) lines.push_back("Got " + keys.item_name(id) + " x" + std::to_string(amount) + "!");
            if (st.money) lines.push_back("Got " + std::to_string(st.bits) + " bits!");
            if (!paid.empty()) st.pages = paid, lines.clear();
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
        } else if (k == "service") {
            st.kind = Stmt::SERVICE;
            if (t.size() != 2 || t[1].quoted) return fail("expected `service <name>`");
            if (!content_service_known(t[1].s)) return fail("unknown service " + t[1].s + " (the one service is market_evolution)");
            if (sec.id == ARRIVAL) return fail("`service` needs a talk section: the arrival has no one to speak");
        } else if (k == "teach") {
            st.kind = Stmt::TRIGGER, st.op = 0x1C;
            if (t.size() != 2 || !move_key(t[1])) return fail("expected `teach <move key>`");
            if (!call_id({CallKind::Teach, t[1].s}, &st.id)) return false;
        } else if (k == "set" || k == "clear" || k == "add") {
            st.kind = Stmt::TRIGGER;
            st.op = k == "clear" ? 0x1D : 0x1C;
            const std::string what = t.size() > 1 ? t[1].s : "";
            const std::string var_usage = "expected `" + k + " var <name> <whole number>` (a 32-bit whole number)";
            const char* trigger_usage = k == "set" ? "expected `set trigger <0-799>`" : "expected `clear trigger <0-799>`";
            if (k != "add" && what == "trigger") {
                if (t.size() != 3) return fail(trigger_usage);
                if (!trigger_no(t[2].s, trigger_usage, &st.id)) return false;
            } else if (k != "add" && what == "flag") {
                if (t.size() != 3) return fail("expected `" + k + " flag <name>`");
                if (!call_id({CallKind::Flag, t[2].s}, &st.id)) return false;
            } else if (k != "clear" && what == "var") {
                CallUse use{k == "set" ? CallKind::VarSet : CallKind::VarAdd, t.size() > 2 ? t[2].s : ""};
                if (t.size() != 4 || !whole(t[3].s, &use.value)) return fail(var_usage);
                if (!call_id(use, &st.id)) return false;
            } else
                return fail(k == "set"     ? "expected `set flag <name>`, `set trigger <0-799>` or `set var <name> <whole number>`"
                            : k == "clear" ? "expected `clear flag <name>` or `clear trigger <0-799>`"
                                           : var_usage);
        } else if (k == "if") {
            st.kind = Stmt::IF;
            const bool neg = t.size() > 1 && t[1].s == "not";
            const size_t i = neg ? 2 : 1;
            const std::string what = t.size() > i ? t[i].s : "";
            const char* usage = "expected `if [not] flag <name>`, `if [not] trigger <0-799>`, `if var <name> <op> <whole number>`, "
                                "`if item <key> <op> <0-99>` or `if money <op> <0-999999>`";
            st.op = neg;
            int fold = -1;
            if ((what == "item" || what == "money") && !neg) {
                const bool item = what == "item";
                const size_t o = item ? 3 : 2;  /* the op's token */
                const char* u = item ? "expected `if item <key> <op> <0-99>`, <op> one of == != < <= > >="
                                     : "expected `if money <op> <0-999999>`, <op> one of == != < <= > >=";
                const auto op = t.size() == o + 2 ? std::find(std::begin(OPS), std::end(OPS), t[o].s) : std::end(OPS);
                if (op == std::end(OPS) || (item && t[2].quoted) || !number(t[o + 1].s, 0, item ? 99 : 999999, &v))
                    return fail(u);
                const size_t c = (size_t)(op - std::begin(OPS));
                st.test = item ? 0x24 : 0x25, st.op = GAME_OP[c], st.bits = (int)v;
                if (item) {
                    const int id = keys.item(t[2].s);
                    if (id == MAP_KEY_UNBOUND) {  /* nothing can hold it: the count is 0, and only the branch that holds is emitted */
                        const bool holds[] = {0 == v, 0 != v, 0 < v, 0 <= v, 0 > v, 0 >= v};
                        fold = holds[c] ? 1 : 0;
                    } else if (id < 0 || id > 255) return fail("unknown item key " + t[2].s);
                    st.id = (unsigned)id;
                }
            } else if (what == "trigger") {
                if (t.size() != i + 2) return fail(usage);
                if (!trigger_no(t[i + 1].s, "expected `if [not] trigger <0-799>`", &st.id)) return false;
            } else if (what == "flag") {
                if (t.size() != i + 2) return fail(usage);
                if (!call_id({CallKind::Flag, t[i + 1].s}, &st.id)) return false;
            } else if (what == "knows") {
                if (t.size() != i + 2 || !move_key(t[i + 1])) return fail("expected `if [not] knows <move key>`");
                if (!call_id({CallKind::Knows, t[i + 1].s}, &st.id)) return false;
            } else if (what == "var" && !neg) {
                CallUse use{CallKind::VarTest, t.size() > 2 ? t[2].s : ""};
                const auto op = t.size() == 5 ? std::find(std::begin(OPS), std::end(OPS), t[3].s) : std::end(OPS);
                if (op == std::end(OPS) || !whole(t[4].s, &use.value))
                    return fail("expected `if var <name> <op> <whole number>`, <op> one of == != < <= > >=");
                use.cmp = (Cmp)(op - std::begin(OPS));
                if (!call_id(use, &st.id)) return false;
            } else
                return fail(usage);
            if (blocks.size() == NEST_MAX) return fail("ifs nest at most " + std::to_string(NEST_MAX) + " deep");
            blocks.push_back({n, labels, labels + 1, false});
            blocks.back().fold = fold;
            labels += 2;
            st.ref = blocks.back().no;
            st.skip = fold >= 0;
        } else if (k == "else" || k == "endif") {
            if (t.size() != 1) return fail("`" + k + "` takes nothing");
            if (!top_is(false, k)) return false;
            Block& b = blocks.back();
            st.skip = b.fold >= 0;  /* a folded if's branches are emitted bare */
            if (k == "else") {
                if (b.has_else) return fail("the `if` at line " + std::to_string(b.line) + " already has an `else`");
                b.has_else = true;
                st.kind = Stmt::ELSE, st.ref = b.end, st.place = b.no;
            } else {
                st.kind = Stmt::ENDIF, st.place = b.has_else ? b.end : b.no;
                blocks.pop_back();
            }
        } else if (k == "give" || k == "take") {
            st.kind = Stmt::GIVE;
            const bool give = k == "give";
            const std::string what = t.size() > 1 ? t[1].s : "";
            const std::string usage = "expected `" + k + " item <key> <1-99>` or `" + k + " money <1-999999>`";
            if (what == "item") {
                if (t.size() != 4 || t[2].quoted) return fail(usage);
                const int id = keys.item(t[2].s);
                if (id != MAP_KEY_UNBOUND && (id < 0 || id > 255)) return fail("unknown item key " + t[2].s);
                if (!number(t[3].s, 1, 99, &v)) return fail("an amount is 1 to 99 (the stack limit)");
                st.op = give ? 0x28 : 0x29, st.id = (unsigned)id, st.bits = (int)v;
                st.skip = id == MAP_KEY_UNBOUND;
                if (st.skip)
                    out->skipped.push_back(at_line(file, n) + k + " item " + t[2].s + ": it cannot be bound now, so this " +
                                           (give ? "gives" : "takes") + " nothing");
            } else if (what == "money") {
                if (t.size() != 3) return fail(usage);
                if (!number(t[2].s, 1, 999999, &v)) return fail("money is 1 to 999999 bits");
                st.op = give ? 0x2A : 0x2B, st.bits = (int)v;
            } else return fail(usage);
        } else if (k == "choice") {
            st.kind = Stmt::CHOICE;
            if (t.size() < 3 || t.size() > 4)
                return fail("a choice has 2 or 3 rows (this one has " + std::to_string(t.size() - 1) + ")");
            for (size_t i = 1; i < t.size(); ++i) {
                if (!t[i].quoted) return fail("a row is written in double quotes");
                Bytes row;
                const std::string w = row_bytes(t[i].s, &row);
                if (!w.empty()) return fail(w);
                st.rows.push_back(row);
            }
            if (blocks.size() == NEST_MAX) return fail("a choice counts as an if: ifs nest at most " + std::to_string(NEST_MAX) + " deep");
            const int rows = (int)st.rows.size();
            blocks.push_back({n, labels, labels + rows, false});
            blocks.back().choice = true, blocks.back().rows = rows;
            labels += rows + 1;
            st.ref = blocks.back().no;
        } else if (k == "case" || k == "endchoice") {
            const bool c = k == "case";
            if (c ? t.size() != 2 || !number(t[1].s, 1, 99999, &v) : t.size() != 1)
                return fail(c ? "expected `case <n>`" : "`endchoice` takes nothing");
            if (!top_is(true, k)) return false;
            Block& b = blocks.back();
            const std::string at = "the choice at line " + std::to_string(b.line) + " has " + std::to_string(b.rows) + " rows: ";
            if (c && v > b.rows) return fail(at + "there is no `case " + t[1].s + "`");
            if (c && v != b.next) return fail("`case " + t[1].s + "` is out of order: the next is `case " + std::to_string(b.next) + "`");
            if (!c && b.next <= b.rows) return fail(at + "`case " + std::to_string(b.next) + "` is missing");
            st.ref = b.end;
            if (c) st.kind = Stmt::CASE, st.id = (unsigned)v, st.place = b.no + (int)v - 1, ++b.next;
            else st.kind = Stmt::ENDCHOICE, st.place = b.end, blocks.pop_back();
        } else if (k == "music") {
            const std::string w = music(t, &st);
            if (!w.empty()) return fail(w);
        } else if (k == "shop") {
            const std::string w = shop(t, spawns.shops, sec.id, &st);
            if (!w.empty()) return fail(w);
        } else return fail("unknown statement `" + k + "`");
        keep(st);
    }
    if (!blocks.empty()) return unclosed();
    if (!sections.empty() && !sections.back().closed)
        return *f = {"section " + section_name(sections.back().id) + " has no end", sections.back().line}, false;

    /* A `fight` that stands now leaves pstat 0xFA at 1 for the script's next arrival (a fled or won fight returns here):
     * the arrival clears it before it ends, and the script gets an arrival section if it had none. A fight skipped (no
     * one in it stands) never sets it, so such a script is as if it had no fight. */
    const auto fighting = [](const Section& x) {
        return std::any_of(x.body.begin(), x.body.end(), [](const Stmt& y) { return y.kind == Stmt::FIGHT && !y.skip; });
    };
    const bool any_fight = std::any_of(sections.begin(), sections.end(), fighting);
    if (any_fight && std::none_of(sections.begin(), sections.end(), [](const Section& x) { return x.id == ARRIVAL; }))
        sections.insert(sections.begin(), Section{ARRIVAL, 0, {Stmt{Stmt::END, 0}}, true});

    /* map.toml's chests: SPAWN_CHEST (75 item x y z rot trigger, docs/GAME.md 4.6) at the start of the arrival, as
     * every stock chest is. spawnChest reads the flag: set, the chest stands open and its item is never given, so an
     * opened chest holds stock item 0 and its pack item is not bound for it. */
    Bytes spawn;
    for (size_t i = 0; spawns.chests && i < spawns.chests->size(); ++i) {
        const MapChest& c = (*spawns.chests)[i];
        const std::string at = "map.toml: chest " + c.name + ": ";
        CallUse use{CallKind::Flag, c.flag};
        use.field = "chest[" + std::to_string(i) + "].flag";
        const int id = keys.call ? keys.call(use) : -1;
        if (id < CALL_BAND || id >= CALL_BAND + (int)CALL_MAX)
            return *f = {at + "no call id for flag " + c.flag + ": the script is compiled without its pack's call table", 0}, false;
        const int item = keys.flag_set && keys.flag_set(c.flag) ? 0 : keys.item(c.item);
        if (item == MAP_KEY_UNBOUND) {
            out->skipped.push_back(at + c.item + " has no value now, so this chest is not placed");
            continue;
        }
        if (item < 0 || item > 254) return *f = {at + "unknown item key " + c.item, 0}, false;
        spawn.push_back(0x75), spawn.push_back((uint8_t)item);
        for (int v : {c.x, 0, c.z, c.facing, id}) put16(spawn, (unsigned)v & 0xFFFF);
    }
    /* map.toml's pickups: SPAWN_ITEM (74 item cx cy, cells, docs/GAME.md 4.6) after the chests. Stock keeps no flag for
     * one (it comes back at every load); a once pickup is placed under an IF on its pack flag, which dw.content's
     * pickupItem wrap sets when it is taken, and while the flag is set it compiles to nothing (its item is never
     * bound). chance < 100: stock's gate, STORE_RANDOM into the scratch pstat and IF pstat <= chance - 1. */
    std::vector<size_t> jumps;
    for (size_t i = 0; spawns.pickups && i < spawns.pickups->size(); ++i) {
        const MapPickup& p = (*spawns.pickups)[i];
        const std::string at = "map.toml: pickup " + p.name + ": ";
        int id = 0;
        if (p.once) {
            CallUse use{CallKind::Flag, p.flag};
            use.field = "pickup[" + std::to_string(i) + "].flag";
            id = keys.call ? keys.call(use) : -1;
            if (id < CALL_BAND || id >= CALL_BAND + (int)CALL_MAX)
                return *f = {at + "no call id for flag " + p.flag + ": the script is compiled without its pack's call table", 0}, false;
            if (keys.flag_set && keys.flag_set(p.flag)) continue;
        }
        const int item = keys.item(p.item);
        if (item == MAP_KEY_UNBOUND) {
            out->skipped.push_back(at + p.item + " has no value now, so this pickup is not placed");
            continue;
        }
        if (item < 0 || item > 254) return *f = {at + "unknown item key " + p.item, 0}, false;
        size_t to = 0;  /* the IF's jump past the op, fixed below */
        if (p.once) {
            to = spawn.size() + IF_TO;
            cat(spawn, if_not(1, (unsigned)id, 0));
        } else if (p.chance < 100) {
            for (int v : {0x24, 0x00, PSTAT_SCRATCH, 99}) spawn.push_back((uint8_t)v);
            to = spawn.size() + IF_TO;
            for (int v : {0x19, 0x00, 0x08 | 3, 0x00, PSTAT_SCRATCH, p.chance - 1, 0x18, 0x00, 0, 0, 0x19, 0x00})
                spawn.push_back((uint8_t)v);  /* the pstat test: 0x08, low bits 3 for <= (4.5) */
        }
        const auto [cx, cy] = content_pickup_cell(p.x, p.z);
        spawn.push_back(0x74), spawn.push_back((uint8_t)item), put16(spawn, (unsigned)cx), put16(spawn, (unsigned)cy);
        if (to) spawn[to] = (uint8_t)spawn.size(), spawn[to + 1] = (uint8_t)(spawn.size() >> 8), jumps.push_back(to);
    }
    if (!spawn.empty()) {
        auto arrival = std::find_if(sections.begin(), sections.end(), [](const Section& x) { return x.id == ARRIVAL; });
        if (arrival == sections.end())
            arrival = sections.insert(sections.begin(), Section{ARRIVAL, 0, {Stmt{Stmt::END, 0}}, true});
        arrival->head = std::move(spawn);
        arrival->head_jumps = std::move(jumps);
    }

    /* the table: u16 first-body offset, {section, offset} pairs, 0xFFFF; then the bodies in order */
    Bytes b;
    const size_t table = 2 + 4 * sections.size() + 2;
    std::vector<size_t> starts;
    // bodies are emitted after the table, so offsets are known as we go; a jump to a label later on is fixed up after
    Bytes bodies;
    std::vector<size_t> label((size_t)labels);
    std::vector<std::pair<size_t, int>> fix;  /* (where in bodies, label) */
    for (const Section& s : sections) {
        starts.push_back(table + bodies.size());
        const size_t head_at = table + bodies.size();
        cat(bodies, s.head);
        for (size_t j : s.head_jumps) {
            const size_t w = head_at - table + j, v = head_at + (bodies[w] | bodies[w + 1] << 8);
            bodies[w] = (uint8_t)v, bodies[w + 1] = (uint8_t)(v >> 8);
        }
        /* After a predefined fight a win comes back here with pstat 0xFA still 1 (docs/GAME.md 6.1): in a section
         * with a `fight`, `end`, `reward` and `warp` clear it first, as the factory's talks do. */
        const bool fa = s.id == ARRIVAL ? any_fight : fighting(s);
        const Bytes clear_fa = {0x1E, 0x00, 0xFA, 0x00};
        for (const Stmt& st : s.body) {
            if (st.skip) continue;
            switch (st.kind) {
                case Stmt::SAY: cat(bodies, say(s.id == ARRIVAL ? ARRIVAL_OWNER : s.id, st.rows)); break;
                case Stmt::BATTLE: for (uint8_t v : {0x27, 0x00, 0x67, 0x00, 0x01, 0x00, 0x66, 0x00}) bodies.push_back(v); break;
                case Stmt::FIGHT:  /* FADEOUT_HUD, a frame, 0xFA 1, the team in 0xFB-0xFD (0xFF none), START_BATTLE */
                    for (uint8_t v : {0x27, 0x00, 0x67, 0x00, 0x01, 0x00, 0x1E, 0x00, 0xFA, 0x01}) bodies.push_back(v);
                    for (size_t k = 0; k < 3; ++k)
                        for (uint8_t v : {0x1E, 0x00, (int)(0xFB + k), k < st.team.size() ? st.team[k] : 0xFF})
                            bodies.push_back(v);
                    bodies.push_back(0x66), bodies.push_back(0);
                    break;
                case Stmt::WARP:  /* WARP_TO leaves the section: the clear `end` makes is never reached */
                    if (fa) cat(bodies, clear_fa);
                    for (uint8_t v : {(uint8_t)0x4B, (uint8_t)st.row, (uint8_t)st.exit, (uint8_t)0xFF}) bodies.push_back(v);
                    break;
                case Stmt::REWARD:  /* the clear first: haul_tail's jumps are offsets from where it starts */
                    if (fa) cat(bodies, clear_fa);
                    {
                        const int owner = st.speaker ? s.id : 0xFF;
                        cat(bodies, st.money ? haul_tail(table + bodies.size(), st.trigger, st.items, st.bits, st.pages, st.own, owner)
                                             : reward_tail(table + bodies.size(), st.trigger, st.items, st.pages, st.own, owner));
                    }
                    break;
                case Stmt::SERVICE:  /* the owner for the served script, then JUMP_TO_FILE: the section's end never runs */
                    if (fa) cat(bodies, clear_fa);
                    for (int v : {0x1E, 0x00, SERVICE_OWNER_PSTAT, s.id, 0x17, 0x00, SERVICE_SCRIPT_ID & 0xFF,
                                  SERVICE_SCRIPT_ID >> 8, s.id, 0x00})
                        bodies.push_back((uint8_t)v);
                    break;
                case Stmt::END:  /* every path of a reward or a service emitted has ended already */
                    if (&st == &s.body[0] || ((&st - 1)->kind != Stmt::REWARD && (&st - 1)->kind != Stmt::SERVICE) ||
                        (&st - 1)->skip) {
                        if (fa) cat(bodies, clear_fa);
                        bodies.push_back(0xFE), bodies.push_back(0);
                    }
                    break;
                case Stmt::TRIGGER: bodies.push_back((uint8_t)st.op), bodies.push_back(0), put16(bodies, st.id); break;
                case Stmt::IF: {
                    const Bytes x = if_test(st.test, st.op, st.id, st.bits);
                    fix.push_back({bodies.size() + x.size() - 4, st.ref});  /* the form's own jump offset (if_test) */
                    cat(bodies, x);
                    break;
                }
                case Stmt::GIVE:  /* 28/29 00 item n; 2A/2B 00 s32 (docs/GAME.md 4.6) */
                    bodies.push_back((uint8_t)st.op), bodies.push_back(0);
                    if (st.op < 0x2A) bodies.push_back((uint8_t)st.id), bodies.push_back((uint8_t)st.bits);
                    else put32(bodies, st.bits);
                    break;
                case Stmt::CHOICE:  /* the tamer speaks it; SET_SELECTION, a row a case; Triangle lands after 12 00 */
                    for (int v : {0x1B, TAMER_OWNER, 0x10, (int)st.rows.size()}) bodies.push_back((uint8_t)v);
                    for (size_t i = 0; i < st.rows.size(); ++i) fix.push_back({bodies.size(), st.ref + (int)i}), put16(bodies, 0);
                    bodies.push_back(0x1A), bodies.push_back(0);
                    for (size_t i = 0; i < st.rows.size(); ++i) {
                        if (i) bodies.push_back(0x0D), bodies.push_back(0);
                        cat(bodies, st.rows[i]);
                    }
                    for (int v : {0x0D, 0x00, 0x00, 0x00, 0x12, 0x00, 0x16, 0x00}) bodies.push_back((uint8_t)v);
                    fix.push_back({bodies.size(), st.ref + (int)st.rows.size() - 1}), put16(bodies, 0);  /* cancel: the last case */
                    break;
                case Stmt::MUSIC:  /* the font load overwrites the resident TFS: 64 24 (readMapTFS) reads it again,
                                    * or tiles scrolled in and the time-of-day palettes come from the font (docs/GAME.md 11.1) */
                    if (st.id == 0xFF) {
                        bodies.push_back(0x5D), bodies.push_back(0xFF);
                        break;
                    }
                    for (int v : {0x1E, 0x00, 0xF5, st.bits, 0x5D, (int)st.id, 0x64, 0x24}) bodies.push_back((uint8_t)v);
                    break;
                case Stmt::SHOP:  /* the owner, SHOP_PSTAT, the `found` gate, the buy shop (trigger 3 clear) with the
                                   * section as its keeper, CALL_ROUTINE 8; after it closes both are cleared again */
                    for (int v : {0x1B, s.id, 0x1E, 0x00, SHOP_PSTAT, (int)st.id + 1, 0x1C, 0x00, SHOP_FOUND & 0xFF,
                                  SHOP_FOUND >> 8, 0x1D, 0x00, 0x03, 0x00, 0x1E, 0x00, 0xFE, s.id, 0x64, 0x08, 0x1D, 0x00,
                                  SHOP_FOUND & 0xFF, SHOP_FOUND >> 8, 0x1E, 0x00, SHOP_PSTAT, 0x00})
                        bodies.push_back((uint8_t)v);
                    break;
                case Stmt::CASE:
                case Stmt::ENDCHOICE:  /* the case before ends with a jump past endchoice: nothing falls through */
                    if (st.kind == Stmt::ENDCHOICE || st.id > 1) {
                        bodies.push_back(0x16), bodies.push_back(0);
                        fix.push_back({bodies.size(), st.ref}), put16(bodies, 0);
                    }
                    label[(size_t)st.place] = table + bodies.size();
                    break;
                case Stmt::ELSE:  /* the branch before jumps past the end; the `else` branch starts here */
                    bodies.push_back(0x16), bodies.push_back(0);  /* JUMP_TO */
                    fix.push_back({bodies.size(), st.ref}), put16(bodies, 0);
                    label[(size_t)st.place] = table + bodies.size();
                    break;
                case Stmt::ENDIF: label[(size_t)st.place] = table + bodies.size(); break;
            }
        }
    }
    for (const auto& [where, l] : fix)
        bodies[where] = (uint8_t)label[(size_t)l], bodies[where + 1] = (uint8_t)(label[(size_t)l] >> 8);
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

int content_call_find(const std::vector<CallEntry>& table, int pack, const CallUse& u) {
    for (size_t i = 0; i < table.size(); ++i) {
        const CallEntry& e = table[i];
        if (e.pack == pack && e.kind == u.kind && e.var == u.var && e.cmp == u.cmp && e.value == u.value)
            return CALL_BAND + (int)i;
    }
    return -1;
}

int content_call_intern(std::vector<CallEntry>* table, int pack, const CallUse& u) {
    const int id = content_call_find(*table, pack, u);
    if (id >= 0 || table->size() >= CALL_MAX) return id;
    int bit = -1;  /* a flag: the next bit, so bits follow the table's order */
    if (u.kind == CallKind::Flag)
        bit = (int)std::count_if(table->begin(), table->end(), [](const CallEntry& e) { return e.kind == CallKind::Flag; });
    table->push_back({pack, u.kind, u.var, u.cmp, u.value, bit});
    return CALL_BAND + (int)table->size() - 1;
}

RecordFlags content_record_flags(const std::vector<CallEntry>& table, const std::vector<std::string>& pack_ids,
                                 const std::vector<std::string>& partial, const std::vector<std::string>& flags,
                                 const std::vector<std::string>& vars) {
    RecordFlags r;
    const auto bit = [&](int pack, const std::string& name) {
        const int id = content_call_find(table, pack, {CallKind::Flag, name});
        return id < 0 ? -1 : table[(size_t)(id - CALL_BAND)].bit;
    };
    const auto pack_of = [&](const std::string& id) {
        const auto it = std::find(pack_ids.begin(), pack_ids.end(), id);
        return it == pack_ids.end() ? 0 : (int)(it - pack_ids.begin()) + 1;
    };
    for (const std::string& s : flags) {
        std::istringstream in(s);
        std::string pack, name;
        in >> pack;
        const int p = pack_of(pack);
        if (!p) {
            r.unloaded.push_back(s);
            continue;
        }
        const bool part = std::find(partial.begin(), partial.end(), pack) != partial.end();
        while (in >> name)
            if (const int b = bit(p, name); b >= 0) r.set.push_back(b);
            else (part ? r.kept : r.dropped).push_back(pack + " " + name);
    }
    for (const std::string& v : vars) {
        std::istringstream in(v);
        std::string pack, name;
        long long value = 0;
        const int p = (in >> pack >> name >> value) ? pack_of(pack) : 0;
        const int b = p ? bit(p, name) : -1;
        if (b < 0) r.vars.push_back(v);
        else if (value) r.set.push_back(b);
    }
    return r;
}

bool content_mapscript_compile(const std::string& text, const std::string& file, const MapKeyResolver& keys,
                               MapScriptOut* out, std::string* err, const MapSpawns& spawns) {
    *out = {};
    Fail f{"", 0};
    if (run(text, file, keys, spawns, out, &f)) return true;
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
    r.call = [](const CallUse&) { return -1; };
    r.character = [](const std::string&) { return -1; };
    return r;
}
