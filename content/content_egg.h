/* A rebirth's egg (docs/CONTENT.md, "egg"; docs/INTERNALS.md 3.6, "Eggs").
 *
 * Stock: a natural death opens DOO2's egg box (MAPHEAD routine 0x1D opens it, 29 ticks it; four eggs), out of lives
 * DOOA_getSequenceState picks eggSlot = rand() % 4; both hatch REINCARNATE_BABY_TYPE[eggSlot] (main executable data,
 * 0x80134BAC: 1, 15, 29, 43) and draw egg shape eggSlot. With pack eggs the box lists them after the stock four and the
 * random pick takes them in; a picked pack egg's baby is written into the table's row for its shape for the rebirth,
 * and the table is put back to stock after initializeReincarnatedPartner, whose wrap gives the baby its stats and
 * lifespan. A pack egg's own icon (`[egg] icon`) is drawn in the box from a VRAM slot, and its own texture (`[egg]
 * texture`) is written over TAMA's art and its shape's CLUT row at the rebirth's start. State lives in the arena's
 * EGG_STATE (guest RAM). With no pack egg every hook declines. Emulation thread. */
#pragma once
#include "content_registry.h"
#include "content_stock.h"

#include <string>

/* At activation (dw_content.cpp): the pack eggs by key and their shapes, from the registry (nullptr when inert). */
void content_egg_activate(const StockCatalog* stock, const ContentRegistry* reg);

/* Every frame (dw_content.cpp's content_vblank): a hatched egg's lifespan is put back once the death sequence's own
 * end (remainingLifetime 360) is past. */
void content_egg_vblank();

/* A savestate made with other packs (dw_content.cpp's content_savestate): EGG_STATE cleared, the baby table stock. */
void content_egg_reset();

/* `content slot egg <key>`: the next rebirth hatches that pack egg, whichever egg is picked; "off" clears it. False,
 * with *why, for a key that is no pack egg. Emulation thread (the slot queue). */
bool content_egg_force(const std::string& key, std::string* why);
