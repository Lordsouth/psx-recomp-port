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

#ifdef __cplusplus
}
#endif
