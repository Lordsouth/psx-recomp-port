/* A Digimon's own finisher in a fight (docs/CONTENT.md, "[finisher]"; docs/INTERNALS.md 3.6, "Finishers").
 *
 * THE LEND. Outside fights a pack Digimon with a [finisher] table holds its stand_in (a stock finisher id) as the last
 * entry of its move list. At every *_initializeEFEEngine (a field battle, each tournament round, a versus match) the
 * fight's finishers are first restored, then each distinct fighter type with a [finisher] (fighter order) is lent the
 * lowest id L in 0x3A-0x6F that no fighter's 16-entry move list holds and no earlier lend took (0x70 is never lent:
 * utils2.c:338 reaches it for H-Kabuterimon). The lend writes
 * MOVE_DATA[L] (the numbers), MOVE_NAMES[L] (a pointer to the arena copy of its name: every fight name site reads
 * MOVE_NAMES[entityGetTechFromAnim(..)]), the arena DIGIMON_DATA finisher byte = L, and the record in the arena
 * (FINISHER_LEND), so a savestate carries it with the rows. The fight's EFE list then asks for 0x100 + L: the stock CD
 * read of slot L runs, and at *_handleEFEFileLoaded the pack's effect is written over it, its effect id (+0x30) =
 * 0x100 + L (a mismatch would stop the list at -3, battle_effect.c:1760-1765).
 *
 * THE RESTORE (every lend, and every fight's end: *_removeCombatObjects, VS__deinitializeStatusEffects): each row
 * 0x3A-0x70 of MOVE_DATA and MOVE_NAMES that differs from the verified disc executable's (StockCatalog::move_data,
 * move_names) is rewritten, every pack row's finisher byte is set to its stand_in, and the record is cleared. It reads
 * no record, so a savestate that brought lent rows back without one heals at the next fight at the latest.
 *
 * THE MULTIPLIER (Digimon World 1.5's damage helper): each record keeps its row's byte 15 and two_hit (flags bit 0).
 * Wraps of *_calculateDamage (BTL, STD; VS_rollAttackOutcome in versus) multiply a hit's damage when the move is a lent
 * L cast by its lender's type: x2 with two_hit, else x byte 15 (0 and 1 are x1), clamped to 1-9999. They call the
 * original first, so dw.core's patches inside it run. Any other move, a stock finisher included, is never multiplied.
 *
 * L depends only on guest state (the fighters' types and move lists) and the session's registry, so every peer and a
 * replayed savestate agree. Nothing here writes guest memory while dw.content is inert (Digimon World 1.5, another
 * executable) or when no pack declares a [finisher] table: stock stays stock. Emulation thread only.
 *
 * THE SLEEP ANIMATION (sleep_anim, the same file): an override of partnerTickSleep handles only its sub-state 2 for a
 * partner whose entry has a sleep_anim, starting that entry of its animation table where stock starts 11 (the call at
 * 0x800DDB30, partner.c:303-308). It declines every other call, and declines outright while no pack declares one. */
#pragma once
#include "content_registry.h"

#include <cstdint>

/* At activation (dw_content.cpp): the catalog (its pristine rows) and the registry, for the session. */
void content_finisher_activate(const StockCatalog* stock, const ContentRegistry* reg);
/* The rows 0x3A-0x70 and their names back to the disc's, every pack row's finisher byte to its stand_in, the record
 * cleared. Idempotent. */
void content_finisher_restore(void);
/* Restore, then lend each distinct fighter type with a [finisher] (fighter_types: count species values, fighter
 * order). */
void content_finisher_lend(const int* fighter_types, int count);
/* The Tech screen's scope (dw_moves.cpp): when species t has a [finisher] table and no lend is recorded (a fight's
 * lend, or an enclosing scope's, is never wiped), content_finisher_lend(&t, 1) and return its id L with *stand_in its
 * finisher at rest; the caller restores before it returns. 0, nothing written, otherwise. */
int content_finisher_lend_one(int t, int* stand_in);
/* For effect id 0x100 + L of a live lend: the lender's effect zero-padded to 20,480 B, +0x30 = efe_id, written at
 * guest_buf. False (nothing written) for any other id. */
bool content_finisher_effect(int efe_id, uint32_t guest_buf);
