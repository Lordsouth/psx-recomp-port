/* The four item tables at 255 rows (docs/INTERNALS.md 3.6; Part 7). ITEM_PARA, ITEM_DESCS, ITEM_CLUT_DATA and
 * ITEM_FUNCTIONS live in the arena, where dw.core's retargets send every site (tools/gen_content_core.py): rows 0-127
 * are the stock rows, rows 128-254 the pack items' slots. EVOLUTION_ITEM_TARGET stays stock. Emulation thread only. */
#pragma once

/* Every slot row's handler: handleDoubleFloppy, which holds no core word (a declining override claims ids >= 128). */
#define CONTENT_ITEM_HANDLER 0x800C4950u

/* fill()'s part (dw_content.cpp; its zero loop stops at REGISTRY_HASH, so these blocks are cleared only here): rows
 * 0-127 copied from the stock tables in guest RAM; every row 128-254 an empty item that no menu offers to use (a zero
 * ITEM_PARA row with gate 0xFF), its description its own empty ITEM_DESC_TEXT row (never 0), CLUT 0 and the handler;
 * the text rows and ITEM_SLOT_TABLE cleared. */
void content_items_fill();
