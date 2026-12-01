/* A rebirth's egg (docs/CONTENT.md, "egg"; docs/INTERNALS.md 3.6, "Eggs").
 *
 * Stock: a natural death opens DOO2's egg box (MAPHEAD routine 0x1D opens it, 29 ticks it; four eggs), out of lives
 * DOOA_getSequenceState picks eggSlot = rand() % 4; both hatch REINCARNATE_BABY_TYPE[eggSlot] (main executable data,
 * 0x80134BAC: 1, 15, 29, 43) and draw egg shape eggSlot. With pack eggs the box lists them after the stock four and the
 * random pick takes them in; a picked pack egg's baby is written into the table's row for its shape for the rebirth,
 * and the table is put back to stock after initializeReincarnatedPartner, whose wrap gives the baby its stats and
 * lifespan. State lives in the arena's EGG_STATE (guest RAM). With no pack egg every hook declines. Emulation thread. */
#pragma once
