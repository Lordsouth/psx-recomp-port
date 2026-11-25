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

/* Pages 2+ refuse every equip, and getEquippedSlot answers -1 there, until the moves part gives a move battle data:
 * battle_ok is not consulted yet (no added move has it, and nothing past 0x39 can be equipped or fought with). */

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
#endif
