/* Rotating slots (docs/INTERNALS.md 3.6, "Rotating slots"; docs/CONTENT.md, Slots).
 *
 * The game numbers a Digimon with one byte. The values stock and the active roster leave unused are slots: each holds
 * whichever registry entry the game needs right now. One allocator serves every byte-indexed table; a table is a
 * SlotTable, data, not code: where its rows live, which values it has, what to write when a value is bound and where
 * the game keeps the references that hold one.
 *
 * Everything that changes lives in guest memory, in the slot rows (the arena's slot table): savestates, rewind and
 * netplay carry it. The descriptor and its entry list are host-side and immutable for the session.
 *
 * A slot row, 8 bytes: u32 entry_index (1-based into SlotTable::entries; 0 = free), u16 refs, u8 flags, u8 0.
 *
 * THE REFERENCE RULE. refs(v) is the number of places in guest memory that name v (SlotTable::scan lists them). It is
 * recounted from guest memory at every sweep, never kept by paired +1/-1 events, so it cannot drift over a missed
 * unload, a savestate or rewind. A sweep frees every bound value with no reference. Between sweeps a binding is
 * never freed, so a model in flight is never invalidated; content_slot_ref adjusts refs for a reference the port itself
 * makes between sweeps (the chooser's pending evolution target), and the next sweep's recount replaces it. A strict
 * reference to a value that is not bound is a broken rule: the sweep reports and counts it.
 *
 * Exhaustion is a loud error: reported on the plan log, counted, and the bind refused (-1). A bound value is never
 * reused. Nothing here throws. */
#pragma once
#include "content_registry.h"

#include <cstdint>
#include <string>
#include <vector>

#define CONTENT_SLOT_ROW 8u
#define CONTENT_SLOT_RESERVED 0x80u  /* flags: a value stock or the roster uses, never a slot */

struct SlotTable {
    const char* what;                         /* "Digimon": for messages and counters */
    uint32_t rows;                            /* guest address of the slot row of value `first` */
    uint32_t first, count;                    /* the values first .. first + count - 1 */
    std::vector<const ContentEntry*> entries; /* entry_index i names entries[i - 1] */
    /* Writes every table row of entry e at value v; false with *why when it cannot. */
    bool (*fill)(uint32_t v, const ContentEntry& e, std::string* why);
    /* Calls add once for every place in guest memory that names a value, with a name for the place. strict: the place
     * only ever holds this table's values, so naming an unbound one breaks the rule; a place that may hold other
     * numbers too (script scratch) only holds a binding. */
    void (*scan)(void (*add)(uint32_t value, const char* where, bool strict));
};

/* The table's rows cleared, and the values `used` names (by value) marked reserved. Returns the free values' count. */
uint32_t slot_reset(const SlotTable& t, const std::vector<bool>& used);
/* entry_index's bound value, or -1. */
int slot_of(const SlotTable& t, uint32_t entry_index);
/* Binds entry_index (filling its rows) unless it is bound already; returns the value, or -1 with *why. */
int slot_bind(const SlotTable& t, uint32_t entry_index, std::string* why);
void slot_ref(const SlotTable& t, uint32_t v, int delta);
const ContentEntry* slot_entry(const SlotTable& t, uint32_t v);
/* The sweep: refs recounted from guest memory, unreferenced bindings freed. Returns one line per freed value and per
 * reference to an unbound value (also counted, "content.slot.unbound_ref"). */
std::vector<std::string> slot_sweep(const SlotTable& t);
/* The plan log's line s ("dw.content: s"), the first time this launch only: a skip or ERROR said at every fill while
 * the slots are exhausted (a shop list after every purchase, a Digimon row at every bind) says nothing new. */
void slot_log_once(const std::string& s);

/* The Digimon table (dw_content.cpp registers it with content_slots_set_digimon; nullptr while the plugin is inert).
 * The brief's API: */
void content_slots_set_digimon(const SlotTable* t);
int content_slot_bind(uint32_t entry_index);           /* the byte value, or -1 (reported) */
void content_slot_ref(uint8_t v, int delta);
const ContentEntry* content_slot_entry(uint8_t v);
