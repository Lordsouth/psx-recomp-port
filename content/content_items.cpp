/* The four item tables at 255 rows, and pack items in them (content_items.h). */
#include "content_items.h"
#include "content_slots.h"
#include "content_text.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <set>
#include <vector>

/* itemKeeperFillItemList (src/shop/script_menu.c:1536; a #define: gen_content_core.py check_hooked reads it) */
#define FN_ITEM_KEEPER_FILL 0x80107444u

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t GATE = 0x1C;  /* Item.itemColor: 0 field, 1 battle, 2 both, 0xFF none (key item) */

/* The places that name an item (include/dw/item.h, map_object.h, script.h:194; docs/GAME.md 17.6). */
constexpr uint32_t INVENTORY = 0x8013D474u;       /* types[30], amounts[30], names[30], size u8 at +0x5A */
constexpr uint32_t TAMER_ITEM = 0x8013D4D0u;      /* TamerItem: WorldItem (SVECTOR, i32 type at +8), time */
constexpr uint32_t DROPPED_ITEMS = 0x8013D4E0u;   /* DroppedItem[11], 16 B: WorldItem, tileX, tileY */
constexpr uint32_t CHEST_ARRAY = 0x80150F00u;     /* Chest[8], 56 B: u8 item at +50 */
constexpr uint32_t SHOP_ITEM_TYPE = 0x80134F78u;  /* u8: the shop row last chosen, never cleared */
constexpr uint32_t ITEM_MENU_LEFT = 0x80134F68u, ITEM_MENU_RIGHT = 0x80134F6Cu;  /* ItemMenuBox*: buf +0, count u8 +8 */

void copy(uint32_t dst, uint32_t src, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(dst + i, psx_mod_read_byte(src + i));
}

void clear(uint32_t at, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(at + i, 0);
}

bool ram(uint32_t p) { return p >= 0x80000000u && p < 0x80200000u; }

void plan_log(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

std::vector<const ContentEntry*> g_entries;  /* pack items in key order: entry_index i is [i - 1] */
SlotTable g_items;
bool g_ready;                                /* g_items holds this activation's entries */
std::set<std::string> g_used_logged;         /* item_use's message, once a key (host side: a log, not game state) */

uint32_t entry_index_of(const std::string& key) {
    const auto it = std::lower_bound(g_entries.begin(), g_entries.end(), key,
                                     [](const ContentEntry* e, const std::string& k) { return e->key < k; });
    return it != g_entries.end() && (*it)->key == key ? (uint32_t)(it - g_entries.begin()) + 1 : 0;
}

/* SlotTable::fill for items: every row of value v from entry e (content_items.h). The use gate is 0xFF whatever `use`
 * says (Phase A); food sorts as misc (5). */
bool fill_item(uint32_t v, const ContentEntry& e, std::string* why) {
    try {
        const ContentFields f = content_fields(e);
        static const char* const SORTS[] = {"heal", "cure", "food", "disk", "evolution", "misc"};
        const std::string& sort = content_field(f, "sort")->as_string().str;
        int16_t s = 5;
        for (int16_t i = 0; i < 6; ++i)
            if (sort == SORTS[i]) s = i == 2 ? 5 : i;
        uint8_t name[20] = {0}, desc[CONTENT_STRIDE_ITEM_DESC_TEXT] = {0};
        ContentError err;
        if (content_text_to_game(content_field(f, "name")->as_string().str.c_str(), name, sizeof name, &err) < 0 ||
            content_text_to_game(content_field(f, "description")->as_string().str.c_str(), desc, sizeof desc, &err) < 0)
            return *why = e.key + ": " + err.message, false;
        const uint32_t para = A + CONTENT_OFF_ITEM_PARA + v * CONTENT_STRIDE_ITEM_PARA;
        const uint32_t text = A + CONTENT_OFF_ITEM_DESC_TEXT + (v - CONTENT_N_ITEM_STOCK) * CONTENT_STRIDE_ITEM_DESC_TEXT;
        clear(para, CONTENT_STRIDE_ITEM_PARA);
        for (uint32_t i = 0; i < sizeof name; ++i) psx_mod_write_byte(para + i, name[i]);
        psx_mod_write_word(para + 0x14, (uint32_t)content_field(f, "price")->as_integer());
        psx_mod_write_half(para + 0x18, (uint16_t)content_field(f, "merit_price")->as_integer());
        psx_mod_write_half(para + 0x1A, (uint16_t)s);
        psx_mod_write_byte(para + GATE, 0xFF);
        psx_mod_write_byte(para + 0x1D, content_field(f, "droppable")->as_boolean() ? 1 : 0);
        for (uint32_t i = 0; i < sizeof desc; ++i) psx_mod_write_byte(text + i, desc[i]);
        psx_mod_write_word(A + CONTENT_OFF_ITEM_DESCS + v * 4, text);
        psx_mod_write_byte(A + CONTENT_OFF_ITEM_CLUT + v, 0);
        psx_mod_write_word(A + CONTENT_OFF_ITEM_FUNCTIONS + v * 4, CONTENT_ITEM_HANDLER);
        plan_log("bound " + e.key + " to item value " + std::to_string(v));
        return true;
    } catch (const std::exception& ex) {
        return *why = ex.what(), false;
    }
}

/* An item menu box's (id, count) pairs up to its itemCount (script.h:194; destroyItemMenuBox nulls the pointer). */
void scan_menu(uint32_t ptr, void (*add)(uint32_t, const char*, bool)) {
    const uint32_t box = psx_mod_read_word(ptr);
    if (!ram(box)) return;
    const uint32_t buf = psx_mod_read_word(box), n = psx_mod_read_byte(box + 8);
    if (!ram(buf)) return;
    for (uint32_t i = 0; i < n; ++i) add(psx_mod_read_byte(buf + 2 * i), "a shop or Item Keeper list", false);
}

/* SlotTable::scan for items (the reference rule, content_slots.h). The bag, the hand, the field and the chests hold
 * only item ids (strict); the menus are scratch the next shop reuses (not strict). SHOP_ITEM_TYPE is never cleared
 * after a sale, so it names an item only while a menu box exists: every reader runs inside the shop routine. */
void scan_items(void (*add)(uint32_t, const char*, bool)) {
    const uint32_t size = std::min<uint32_t>(psx_mod_read_byte(INVENTORY + 0x5A), 30);
    for (uint32_t i = 0; i < size; ++i) add(psx_mod_read_byte(INVENTORY + i), "the bag", true);
    add(psx_mod_read_byte(TAMER_ITEM + 8), "the item in hand", true);
    for (uint32_t i = 0; i < 11; ++i) add(psx_mod_read_byte(DROPPED_ITEMS + 16 * i + 8), "an item on the field", true);
    for (uint32_t i = 0; i < 8; ++i) add(psx_mod_read_byte(CHEST_ARRAY + 56 * i + 50), "a chest", true);
    if (ram(psx_mod_read_word(ITEM_MENU_LEFT)) || ram(psx_mod_read_word(ITEM_MENU_RIGHT)))
        add(psx_mod_read_byte(SHOP_ITEM_TYPE), "the shop's chosen item", false);
    scan_menu(ITEM_MENU_LEFT, add);
    scan_menu(ITEM_MENU_RIGHT, add);
}

/* handleDoubleFloppy(itemId) (src/main/item.c:2351), every slot row's handler: an id >= 128 is a pack item, which
 * has no effect until Part 7 Phase B; the call is claimed so Double Floppy's heal never runs for it. */
int ov_item_use(struct CPUState* cpu) {
    const uint32_t id = cpu->gpr[4] & 0xFFFF;
    if (id < CONTENT_N_ITEM_STOCK) return 0;
    const ContentEntry* e = content_items_entry((uint8_t)id);
    const std::string key = e ? e->key : "unbound item value " + std::to_string(id);
    if (g_used_logged.insert(key).second) plan_log("used " + key + ": effects come with Part 7 Phase B");
    return 1;
}

/* itemKeeperFillItemList (src/shop/script_menu.c:1536-1608): the bag's pane flags an entry 0x80 (movable) unless his
 * counter for it is 99, a counter that for an id >= 128 lies past his 128 (smth[0x54 + id]: cards[] and triggers[]).
 * The wrap takes the flag off every such entry, so keeperMoveOne/Ten/Stack refuse it (:2061-2229). Always on: an id
 * >= 128 in the bag from any source must not reach the save's cards and triggers. */
int ov_item_keeper(struct CPUState* cpu) {
    func_override_call_original(cpu);
    const uint32_t box = psx_mod_read_word(ITEM_MENU_RIGHT);
    const uint32_t buf = ram(box) ? psx_mod_read_word(box) : 0;
    if (!ram(buf)) return 1;
    for (uint32_t i = 0, n = psx_mod_read_byte(box + 8); i < n; ++i) {
        const uint8_t id = psx_mod_read_byte(buf + 2 * i);
        if (id >= CONTENT_N_ITEM_STOCK && id != 0xFF)
            psx_mod_write_byte(buf + 2 * i + 1, psx_mod_read_byte(buf + 2 * i + 1) & 0x7F);
    }
    return 1;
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
    if (g_ready) slot_reset(g_items, {});
}

void content_items_activate(const StockCatalog*, const ContentRegistry* reg) {
    g_ready = false;
    g_entries.clear();
    g_items.entries.clear();
    g_used_logged.clear();
    if (!reg) return;
    for (const auto& [key, e] : reg->entries)
        if (e.type && !std::strcmp(e.type->type, "item") && e.pack != "stock") g_entries.push_back(&e);
    g_items = {"item", A + CONTENT_OFF_ITEM_SLOT_TABLE, CONTENT_N_ITEM_STOCK, CONTENT_N_ITEM_SLOTS, g_entries,
               fill_item, scan_items};
    g_ready = true;
}

void content_items_map_loaded() {
    if (g_ready)
        for (const std::string& l : slot_sweep(g_items)) plan_log(l);
}

int content_items_bind(const std::string& key, std::string* why) {
    if (!g_ready) return *why = "dw.content is inert", -1;
    const uint32_t e = entry_index_of(key);
    if (!e) return *why = "not a pack item in this session", -1;
    return slot_bind(g_items, e, why);
}

const ContentEntry* content_items_entry(uint8_t v) { return g_ready ? slot_entry(g_items, v) : nullptr; }

bool content_items_known(const std::string& key) { return g_ready && entry_index_of(key) != 0; }

#ifdef DW_TEST_HOOKS
std::string content_items_give(const std::string& key, int count) {
    if (count < 1 || count > 99) return " refused: the count must be 1-99";
    std::string why;
    const int v = content_items_bind(key, &why);
    if (v < 0) return " refused: " + why;
    const uint32_t size = std::min<uint32_t>(psx_mod_read_byte(INVENTORY + 0x5A), 30);
    const uint32_t amounts = INVENTORY + 30, names = INVENTORY + 60;
    const auto done = [&](uint32_t i) {
        return " -> " + std::to_string(v) + " in bag slot " + std::to_string(i) + ", " +
               std::to_string(psx_mod_read_byte(amounts + i));
    };
    for (uint32_t i = 0; i < size; ++i) {
        if (psx_mod_read_byte(INVENTORY + i) != (uint32_t)v) continue;
        const uint32_t n = psx_mod_read_byte(amounts + i);
        if (n >= 99) return " refused: the bag's stack of it holds 99";
        psx_mod_write_byte(amounts + i, (uint8_t)std::min<uint32_t>(99, n + (uint32_t)count));
        return done(i);
    }
    for (uint32_t i = 0; i < size; ++i) {
        if (psx_mod_read_byte(INVENTORY + i) != 0xFF) continue;
        bool used[30] = {false};
        for (uint32_t j = 0; j < size; ++j) {
            const uint32_t c = psx_mod_read_byte(names + j);
            if (c < size) used[c] = true;
        }
        uint32_t cell = 0;
        while (cell < size && used[cell]) ++cell;
        psx_mod_write_byte(INVENTORY + i, (uint8_t)v);
        psx_mod_write_byte(amounts + i, (uint8_t)count);
        psx_mod_write_byte(names + i, (uint8_t)cell);
        return done(i);
    }
    return " refused: the bag has no free slot";
}
#endif

PSX_MOD_CONSTRUCTOR(content_items_register) {
    /* Each function's first four words on the stock disc (both in the executable). */
    static const uint32_t g_use[] = {0x3C018015u, 0x27BDFFE0u, 0x842257F4u, 0x00000000u};
    static const uint32_t g_keeper[] = {0x8F82948Cu, 0x3C018014u, 0x24440054u, 0x8F82943Cu};
    psx_mod_register_function_override("dw.content:item_use", CONTENT_ITEM_HANDLER, ov_item_use, g_use, 4, 0);
    psx_mod_register_function_override("dw.content:item_keeper", FN_ITEM_KEEPER_FILL, ov_item_keeper, g_keeper, 4,
                                       FO_CREDIT_SELF);
}
