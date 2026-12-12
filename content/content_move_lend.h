/* A pack move in a fight: the lend, the restore and the effect (docs/superpowers/specs/2026-12-09-moves-from-files-design.md
 * section 2; content_moves.h for the move, dw_moves.h for the at-rest equips).
 *
 * THE LEND (content_finisher.cpp's lend_fighters calls it at each *_initializeEFEEngine, after the finisher lend; a
 * tournament round also lends at STD_runMatch, whose intro starts the partner's first equipped move before that). Each
 * fighter's LendSource (below) names its pack moves: the partner's MOVE_EQUIP slots, a field enemy's map record's
 * CHAR_EQUIP row; they are lent:
 *   1. every fighter's equipped animation naming an empty slot of its row is cleared (the evolution guard: evl.c can
 *      leave moves[0] at the first 0xFF slot, the one the lend fills);
 *   2. L = content_move_pick over the fighters' equipped techniques; slot k = the move's own slot when the species'
 *      `moves` names it by key in a slot its row kept (content_moves_kept), else the row's lowest 0xFF slot, else the
 *      last slot no fighter of the species has equipped (borrowed, its byte kept in the record);
 *   3. MOVE_DATA[L] = its row, MOVE_NAMES[L] = its MOVE_LEND_NAMES row, the arena row's slot k = L;
 *   4. a move found by the learner rule's second branch plays its `animation` move's animation: the animPtr table of
 *      the species' first fighter to need one is copied into a MOVE_ALIAS row (one per species, entries 0..0x3D,
 *      offsets rebased onto that table, zero kept) with entry 0x2E + k = the entry of `animation`'s slot, and each
 *      fighter casting such a move has Entity.animPtr (+8) point at the copy (one species, one model);
 *   5. stats.base.moves[slot] = 0x2E + k;
 *   6. the record (MOVE_LEND row 1 + n), one per fighter slot: {L, species, k, the borrowed byte or 0xFF, u16 move
 *      index, fighter, equip slot, u32 the entity's own animPtr, u32 the entity}; row 0 byte 0 = the count.
 * A move whose effect cannot be read (probed before anything is written), or that gets no number or slot (its
 * animation not in the live row among the causes), fights empty: ERROR in the log and content.move.lend_failed. Every
 * choice reads guest state only, so peers and replayed savestates agree.
 *
 * THE RESTORE (before the finisher restore at every fight end and at every lend): from the records and the disc's rows only, never the registry's moves, so a session without
 * the pack heals a state that has them. Each record's row slot gets its byte back, MOVE_DATA[L] and MOVE_NAMES[L] the
 * disc's, the entity's slot 0xFF (only while it still holds 0x2E + k) and its animPtr its own (only while it points into
 * MOVE_ALIAS); then the records are cleared.
 *
 * THE EFFECT (*_handleEFEFileLoaded): for 0x100 + L of a record, the move's effect: the stock effect's 10 sectors of
 * ETCHI\EFEDAT.EFE, or its file (content_finisher_effect_bytes' checks), zero-padded to 20,480 B, +0x30 = efe_id.
 * Emulation thread only. */
#pragma once
#include <cstdint>

/* The lend pool (0x00-0x39 less the buffs 0x15 0x1E 0x22 0x29 0x2A, Counter 0x2D and the paired ids 0x2C 0x30 0x37
 * 0x39) less every technique marked in equipped, lowest first: up to n numbers into out. Returns how many it found. */
inline int content_move_pick(const bool equipped[0x3A], int n, uint8_t out[16]) {
    int got = 0;
    for (int m = 0; m < 0x3A && got < n && got < 16; ++m) {
        const bool fixed = m == 0x15 || m == 0x1E || m == 0x22 || m == 0x29 || m == 0x2A || m == 0x2D || m == 0x2C ||
                           m == 0x30 || m == 0x37 || m == 0x39;
        if (!fixed && !equipped[m]) out[got++] = (uint8_t)m;
    }
    return got;
}

/* Where a fighter's pack moves come from (Part 9 Phase B). Partner: MOVE_EQUIP's three slots (the fighter must be the
 * partner entity). Record: CHAR_EQUIP row `index`, the map record the fighter stands as (COMBAT_DATA's entityIds[i] - 2,
 * src/main/btl.c:276), four slots, read only while the screen loaded (CURRENT_SCREEN) is the map id its serve wrote.
 * Versus: VS_EQUIP row `index` (card x 40 + registration), three slots. None: nothing. A slot is lent only while the
 * fighter's stats.base.moves byte for it is 0xFF, as at rest. */
struct LendSource {
    enum Kind : uint8_t { None, Partner, Record, Versus } kind;
    uint8_t index;
};
/* types, entities, sources: the fight's fighters (count, fighter order; a type -1 or entity 0 is no fighter). Restores
 * first. Every fighter's pack moves are lent in fighter order, then slot order: one move of one species shares one L
 * and one slot k; each species gets its own MOVE_ALIAS row; a fighter's animPtr is repointed only when it casts an
 * aliased move; the records hold the fighter index and its slot. At most CONTENT_ROWS_MOVE_LEND - 1 records: one more
 * fails as any failed lend. */
void content_move_lend(const int* types, const uint32_t* entities, const LendSource* sources, int count);
/* How many entries of species t's own `moves` its arena row kept: plan_entry drops those past its model's animations
 * (content_lender_move_slots, the finisher kept last), so a pack move past them has no slot of its own and the learner
 * rule's first clause does not hold for it. 16 when nothing was dropped or t has no `moves` of its own. Read again at
 * each call (a restored state may bind other entries). Emulation thread. */
int content_moves_kept(int t);
/* Every record put back, then cleared. Idempotent; writes nothing when no record is live. fought (the field battle's
 * exit, BTL_removeCombatObjects, before BTL_handleVictorySequence's battleMoveLearning): MOVE_FOUGHT is first set to
 * each record's {L, move index}, one entry per L. */
void content_move_restore(bool fought = false);
/* MOVE_FOUGHT (Part 9 Phase B battle learning): the move index lent as L in the last field battle, or 0. Cleared at
 * every combat start (content_finisher.cpp lend_fighters, Ruling A: a lost fight's entries never reach the next won
 * one) and by battleMoveLearning's replacement once it has read it (dw_moves.cpp). */
int content_move_fought(uint8_t L);
/* MOVE_FOUGHT emptied. */
void content_move_fought_clear(void);
/* A move index no move ever holds (past DW_MOVE_FIRST_EXTRA + every learned bit): a kept MOVE_FOUGHT entry of another
 * pack set's block names it (content_move_across_fill), so its L is still not taught as the stock move L and the
 * pack move is skipped. */
constexpr uint16_t CONTENT_MOVE_UNKNOWN = 0xFFFF;
/* For 0x100 + L of a live record: the move's effect written at buf. False (nothing written) for any other id. */
bool content_move_effect(int efe_id, uint32_t buf);
/* A savestate from other packs is refilled (dw_content.cpp content_savestate): fill() runs with the lend's records, names
 * and alias tables kept across it and the refilled rows lent again, so the fight plays on as saved and its exit
 * restores (the records keep the refilled bytes to put back). MOVE_FOUGHT is kept too (a state from the victory pose,
 * between the exit restore and battleMoveLearning), each entry's L with CONTENT_MOVE_UNKNOWN for its index: the other
 * set's index means nothing reliable here, so its pack move is skipped and the stock move L is still not taught. */
void content_move_across_fill(void (*fill)(void));
