/* Rotating slots: the allocator over a SlotTable (content_slots.h). */
#include "content_slots.h"

#include "mod_plugins.h"

#include <cstdio>
#include <set>

namespace {
uint32_t row_at(const SlotTable& t, uint32_t v) { return t.rows + (v - t.first) * CONTENT_SLOT_ROW; }
bool in_range(const SlotTable& t, uint32_t v) { return v >= t.first && v < t.first + t.count; }
uint32_t entry_at(const SlotTable& t, uint32_t v) { return psx_mod_read_word(row_at(t, v)); }
uint8_t flags_at(const SlotTable& t, uint32_t v) { return psx_mod_read_byte(row_at(t, v) + 6); }

void loud(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

const SlotTable* g_scan;          /* the table slot_sweep is counting (the scan callback has no context) */
std::vector<uint32_t> g_counts;
std::vector<std::string> g_lines;

void count(uint32_t v, const char* where, bool strict) {
    if (!in_range(*g_scan, v)) return;
    ++g_counts[v - g_scan->first];
    if (strict && entry_at(*g_scan, v) == 0) {
        g_lines.push_back(std::string("a reference to unbound ") + g_scan->what + " value " + std::to_string(v) +
                          " (" + where + "): the reference rule is broken");
        psx_mod_counter_add("content.slot.unbound_ref", 1);
    }
}

const SlotTable* g_digimon;
}  // namespace

uint32_t slot_reset(const SlotTable& t, const std::vector<bool>& used) {
    uint32_t free = 0;
    for (uint32_t v = t.first; v < t.first + t.count; ++v) {
        const bool r = v < used.size() && used[v];
        psx_mod_write_word(row_at(t, v), 0);
        psx_mod_write_word(row_at(t, v) + 4, r ? CONTENT_SLOT_RESERVED << 16 : 0);
        free += !r;
    }
    return free;
}

int slot_of(const SlotTable& t, uint32_t entry_index) {
    if (!entry_index) return -1;
    for (uint32_t v = t.first; v < t.first + t.count; ++v)
        if (entry_at(t, v) == entry_index) return (int)v;
    return -1;
}

int slot_bind(const SlotTable& t, uint32_t entry_index, std::string* why) {
    if (entry_index == 0 || entry_index > t.entries.size()) return *why = "no such entry", -1;
    const int bound = slot_of(t, entry_index);
    if (bound >= 0) return bound;
    const std::string key = t.entries[entry_index - 1]->key;
    for (uint32_t v = t.first; v < t.first + t.count; ++v) {
        if (entry_at(t, v) || (flags_at(t, v) & CONTENT_SLOT_RESERVED)) continue;
        if (!t.fill(v, *t.entries[entry_index - 1], why)) return -1;
        psx_mod_write_word(row_at(t, v) + 4, 0);  /* refs 0, flags 0: the next sweep counts it */
        psx_mod_write_word(row_at(t, v), entry_index);
        psx_mod_counter_add("content.slot.bound", 1);
        return (int)v;
    }
    /* Never a silent reuse: every value holds something the game may still read. */
    *why = std::string("ERROR: all ") + std::to_string(t.count) + " " + t.what + " slots are bound; " + key +
           " is not bound and nothing was overwritten";
    slot_log_once(*why);
    psx_mod_counter_add("content.slot.exhausted", 1);  /* every refusal, said or not */
    return -1;
}

void slot_ref(const SlotTable& t, uint32_t v, int delta) {
    if (!in_range(t, v) || !entry_at(t, v)) return;
    const int n = (int)psx_mod_read_half(row_at(t, v) + 4) + delta;
    psx_mod_write_half(row_at(t, v) + 4, (uint16_t)(n < 0 ? 0 : n > 0xFFFF ? 0xFFFF : n));
}

const ContentEntry* slot_entry(const SlotTable& t, uint32_t v) {
    if (!in_range(t, v)) return nullptr;
    const uint32_t e = entry_at(t, v);
    return e && e <= t.entries.size() ? t.entries[e - 1] : nullptr;
}

std::vector<std::string> slot_sweep(const SlotTable& t) {
    g_scan = &t;
    g_counts.assign(t.count, 0);
    g_lines.clear();
    t.scan(count);
    for (uint32_t v = t.first; v < t.first + t.count; ++v) {
        const uint32_t e = entry_at(t, v);
        if (!e) continue;
        const uint32_t n = g_counts[v - t.first];
        psx_mod_write_half(row_at(t, v) + 4, (uint16_t)(n > 0xFFFF ? 0xFFFF : n));
        if (n) continue;
        psx_mod_write_word(row_at(t, v), 0);
        psx_mod_counter_add("content.slot.freed", 1);
        g_lines.push_back("freed " + std::string(t.what) + " value " + std::to_string(v) + " (" +
                          (e <= t.entries.size() ? t.entries[e - 1]->key : "?") + "): nothing names it");
    }
    return g_lines;
}

void slot_log_once(const std::string& s) {
    static std::set<std::string> said;  /* host side, the emulation thread (slot binds touch guest memory) */
    if (said.insert(s).second) loud(s);
}

void content_slots_set_digimon(const SlotTable* t) { g_digimon = t; }

int content_slot_bind(uint32_t entry_index) {
    if (!g_digimon) return -1;
    std::string why;
    const int v = slot_bind(*g_digimon, entry_index, &why);
    if (v < 0 && why.compare(0, 6, "ERROR:")) loud("slot bind refused: " + why);
    return v;
}

void content_slot_ref(uint8_t v, int delta) {
    if (g_digimon) slot_ref(*g_digimon, v, delta);
}

const ContentEntry* content_slot_entry(uint8_t v) { return g_digimon ? slot_entry(*g_digimon, v) : nullptr; }
