/* Counts an entry hook's calls by the backend running the hooked function, so tools/verify_content.py hooks can see
 * a hook fire on a function with a guarded patch inside it: interpreted (before the background rebuild), from the
 * rebuilt shard (after it), and never from the stale compiled static body. Counters: <name>.interp, .shard, .static,
 * .other (mod_counters). */
#pragma once
#include "mod_plugins.h"

extern int psx_exec_phase(void);  /* runtime dirty_ram_interp.c: 1 interpreter, 2 native shard, 3 static text */

#define DW_HOOK_COUNT(name)                                                                                 \
    do {                                                                                                    \
        static const char* const dw_names_[4] = {name ".other", name ".interp", name ".shard", name ".static"}; \
        const int dw_p_ = psx_exec_phase();                                                                 \
        psx_mod_counter_add(dw_names_[dw_p_ >= 1 && dw_p_ <= 3 ? dw_p_ : 0], 1);                            \
    } while (0)
