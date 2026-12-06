/* Pack flags and the other call ids of map scripts (docs/CONTENT.md, "Map scripts"; docs/GAME.md 4.8).
 *
 * A map script names a pack flag, a variable test or a variable action by a trigger id in the reserved band
 * 0x8000-0xFFFE: entry id - 0x8000 of the call table the registry builds at load (content_mapscript.h). Every way to
 * triggers[] goes through getTriggerOffset (0x80106CA8, dw_decomp/src/main/script_interp.c:2659-2675), which isTriggerSet,
 * setTrigger and unsetTrigger reach by jal and nothing else calls. A function override on it answers a band id and
 * declines every other id, so the stock arithmetic runs for 0-0x7FFF. It tells the caller by $ra and hands back the
 * arena's FLAG_SCRATCH word with mask 1, so the caller's own read or write lands there:
 *   - a flag: a test puts it in bit 0; set and unset write the flag's variable row (1, 0) themselves;
 *   - a variable test: its answer in bit 0;
 *   - a variable set or add runs from setTrigger only; a test or unset that reaches one answers clear, changes nothing;
 *   - any other $ra counts as a test and changes nothing.
 * A flag is a pack-variable row holding 0 or 1 (content_saves.h; a missing row reads 0), so flags save, load and clear
 * with the variables. The registry refuses at load any map whose names could not all get a row. */
#pragma once
#include "content_registry.h"

#include <cstdint>
#include <string>

/* At activation: the session's registry, whose call table the override answers from. Null: band ids decline. */
void content_flags_activate(const ContentRegistry* reg);
void content_flags_install();  /* registers the override (dw_content.cpp, with the other hooks) */

/* The session's call ids (pack: 1-based in load order): the band id, or -1 when the table has no such entry. */
int content_flag_id(int pack, const std::string& name);
int content_call_id(int pack, CallKind kind, const std::string& var, Cmp cmp, int32_t value);
