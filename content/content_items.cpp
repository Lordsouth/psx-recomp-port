/* The four item tables at 255 rows (content_items.h). */
#include "content_items.h"

#include "mod_plugins.h"

#include "dw_content_layout.inc"

#include <cstdint>

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t GATE = 0x1C;  /* Item.itemColor: 0 field, 1 battle, 2 both, 0xFF none (key item) */

void copy(uint32_t dst, uint32_t src, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(dst + i, psx_mod_read_byte(src + i));
}

void clear(uint32_t at, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(at + i, 0);
}
}  // namespace

void content_items_fill() {
#define STOCK_ROWS(T) copy(A + CONTENT_OFF_##T, CONTENT_SRC_##T, CONTENT_N_ITEM_STOCK * CONTENT_STRIDE_##T)
    STOCK_ROWS(ITEM_PARA);
    STOCK_ROWS(ITEM_DESCS);
    STOCK_ROWS(ITEM_CLUT);
    STOCK_ROWS(ITEM_FUNCTIONS);
#undef STOCK_ROWS
    clear(A + CONTENT_OFF_ITEM_SLOT_TABLE, CONTENT_ROWS_ITEM_SLOT_TABLE * CONTENT_STRIDE_ITEM_SLOT_TABLE);
    clear(A + CONTENT_OFF_ITEM_DESC_TEXT, CONTENT_ROWS_ITEM_DESC_TEXT * CONTENT_STRIDE_ITEM_DESC_TEXT);
    for (uint32_t v = CONTENT_N_ITEM_STOCK; v < CONTENT_ROWS_ITEM_PARA; ++v) {
        const uint32_t para = A + CONTENT_OFF_ITEM_PARA + v * CONTENT_STRIDE_ITEM_PARA;
        clear(para, CONTENT_STRIDE_ITEM_PARA);
        psx_mod_write_byte(para + GATE, 0xFF);
        psx_mod_write_word(A + CONTENT_OFF_ITEM_DESCS + v * 4,
                           A + CONTENT_OFF_ITEM_DESC_TEXT + (v - CONTENT_N_ITEM_STOCK) * CONTENT_STRIDE_ITEM_DESC_TEXT);
        psx_mod_write_byte(A + CONTENT_OFF_ITEM_CLUT + v, 0);
        psx_mod_write_word(A + CONTENT_OFF_ITEM_FUNCTIONS + v * 4, CONTENT_ITEM_HANDLER);
    }
}
