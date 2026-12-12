/* dw_moves.h -- the move list the Tech screen shows, page by page (dw_moves.cpp; docs/INTERNALS.md 3.6, "The move
 * pages"). C and C++. */
#pragma once
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

/* A technique of the list. key: "<pack>:move/<name>" ("stock:move/<name>" for 0x00-0x39); name: its name as written;
 * icon: its element, the screen row it sits on (0-6, as MOVE_DATA's special: fire, battle, air, earth, ice, mech,
 * filth); battle_ok: it has battle data, so it can be equipped (0: equipping it is refused). */
typedef struct {
    const char* key;
    const char* name;
    uint16_t icon;
    uint8_t battle_ok;
} DwMove;

#define DW_MOVE_STOCK 0x3Au       /* the stock techniques, 0x00-0x39: page 1, the stock 8x7 grid */
#define DW_MOVE_FIRST_EXTRA 64u   /* the first index past learnedMoves[2]'s 64 bits: moves from here are kept by key in
                                   * the save's content record; 0x3A-0x3F hold no move, so a card's bits 58-63 never
                                   * name a pack's move */

/* The list's length: DW_MOVE_STOCK today; DW_MOVE_FIRST_EXTRA + n once n moves are added. Pages 2+ exist only past
 * DW_MOVE_STOCK. */
uint32_t dw_move_count(void);
/* The move at an index, or NULL (past the count, 0x3A-0x3F, or dw.content inert this session). */
const DwMove* dw_move_get(uint32_t index);

/* A pack's moves (content_moves.h) enter the list at DW_MOVE_FIRST_EXTRA in key order, icon = element, battle_ok 1.
 * Pages 2+ equip one when it is learned and the partner can learn it (the learner rule); a cell without battle data
 * (battle_ok 0: a test fake) or one the partner cannot learn draws the stock grey box and refuses.
 *
 * AT REST (Part 9 spec section 4, Ruling M8) an equipped pack move's stats.base.moves[slot] and EQUIPPED_MOVES[slot]
 * stay 0xFF, and the arena's MOVE_EQUIP records {move index, species} for the slot. The three slots are one budget
 * across the pages. An entry counts while the partner is that species and the slot's byte is 0xFF, or while a fight's
 * lend (MOVE_LEND) holds that slot for fighter 0. */

/* The partner's learned pack moves (the popcount of LEARNED_EXTRA; 0 while dw.content is inert). The evolution tech
 * count adds it to the 64 stock bits (Ruling M4): getNumMasteredMoves' wrap and dw_evolution.c. */
int dw_moves_extra_count(void);

/* Slot 0-2's at-rest pack move index, or 0. An entry that no longer counts is cleared (no evolution hook needed). */
int dw_move_equipped(int slot);
/* Every at-rest record cleared (a load or a new game: dw_content_learned_clear calls it). */
void dw_move_equip_clear(void);

/* Teaching the partner a pack move (an item's `teach` effect, a map script's `teach`). key: "<pack>:move/<name>". */
enum DwTeach { DW_TEACH_TAUGHT, DW_TEACH_KNOWN, DW_TEACH_NOT_LEARNER, DW_TEACH_UNKNOWN };
/* Teaches it (its learned bit) when the move is loaded this session, not learned, and the partner can learn it (the
 * learner rule against its live row); returns DW_TEACH_TAUGHT then. Otherwise changes nothing and says why. */
int dw_move_teach(const char* key);
/* dw_move_teach's answer, changing nothing: DW_TEACH_TAUGHT says it would teach it. */
int dw_move_teach_check(const char* key);

#ifdef DW_TEST_HOOKS
/* Test builds only (CMake -DDW_TEST_HOOKS=ON; `content move test add <key> <name>`, queued to a VBlank): a fake
 * technique, name and icon only (no battle data), appended to the list at DW_MOVE_FIRST_EXTRA + n; its icon (the row
 * it sits on) is n % 7. key: "<pack>:move/<name>", no spaces, not stock, not already in the list. Returns its index,
 * or 0 when refused (a bad or repeated key, an empty or long name, the learned set full, dw.content inert). Call it on
 * the emulation thread, never while the Tech screen is up. */
uint32_t dw_move_add_test(const char* key, const char* name);
#endif

#ifdef __cplusplus
}

struct ContentMove;
/* The pack move at a list index (DW_MOVE_FIRST_EXTRA and up), or nullptr (stock, a test fake, past the count). */
const ContentMove* dw_move_pack(uint32_t index);
#endif
