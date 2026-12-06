/* Pack flags and the other call ids of map scripts (docs/CONTENT.md, "Map scripts"; docs/GAME.md 4.8).
 *
 * A map script names a pack flag, a variable test or a variable action by a trigger id in the reserved band
 * 0x8000-0xFFFE: entry id - 0x8000 of the call table the registry builds at load (content_mapscript.h). Every way to
 * triggers[] goes through getTriggerOffset (0x80106CA8, dw_decomp/src/main/script_interp.c:2659-2675), which isTriggerSet,
 * setTrigger and unsetTrigger reach by jal and nothing else calls. A function override on it answers a band id and
 * declines every other id, so the stock arithmetic runs for 0-0x7FFF. It tells the caller by $ra and hands back the
 * arena's FLAG_SCRATCH word with mask 1, so the caller's own read or write lands there:
 *   - a flag: a test puts it in bit 0; set and unset write the flag's bit (1, 0) themselves;
 *   - a variable test: its answer in bit 0;
 *   - a variable set or add runs from setTrigger only; a test or unset that reaches one answers clear, changes nothing;
 *   - any other $ra counts as a test and changes nothing.
 * A flag is one bit of the arena's FLAG_BITS (512 B: CONTENT_FLAG_MAX across all packs), numbered at registry load in
 * the call table's order (CallEntry::bit), so the same packs give the same bits. It takes no variable row: the
 * registry counts variables toward their 32 / 128 rows and flags toward CONTENT_FLAG_MAX, refusing the maps of the pack
 * that passes either. Guest memory only, so save states and rewind carry the bits. The record keeps a set flag as a
 * variable line holding 1, by name (content_saves.h), and routes it back to its bit at a load. */
#pragma once
#include "content_registry.h"

#include <cstdint>
#include <string>

#define CONTENT_FLAG_MAX 4096u  /* the bits of FLAG_BITS: pack flags across all packs */

/* At activation: the session's registry, whose call table the override answers from. Null: band ids decline. */
void content_flags_activate(const ContentRegistry* reg);
void content_flags_install();  /* registers the override (dw_content.cpp, with the other hooks) */

/* The session's call ids (pack: 1-based in load order): the band id, or -1 when the table has no such entry. */
int content_flag_id(int pack, const std::string& name);
/* The flag's bit in FLAG_BITS, or -1 when no loaded script names that flag. */
int content_flag_bit(int pack, const std::string& name);
/* The bits (guest memory). get/put take a content_flag_bit answer; put ignores -1. clear: a load or New Game. */
bool content_flag_get(int bit);
void content_flag_put(int bit, bool on);
void content_flags_clear();
int content_call_id(int pack, CallKind kind, const std::string& var, Cmp cmp, int32_t value);
