/* The four item tables at 255 rows, and pack items in them (content_items.h). */
#include "content_items.h"
#include "content_effects.h"
#include "content_icons.h"
#include "content_maps.h"
#include "content_mapscript.h"
#include "content_saves.h"
#include "content_slots.h"
#include "content_text.h"
#include "../dw_guest.h"
#include "../dw_moves.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"

#include <algorithm>
#include <cstdint>
#include <cstdio>
#include <cstring>
#include <filesystem>
#include <map>
#include <set>
#include <sstream>
#include <vector>

/* itemKeeperFillItemList (src/shop/script_menu.c:1536), setItemTexture (src/main/utils2.c:288) and libgs's GsDrawOt,
 * which hands the frame's ordering table to the GPU (a #define each: gen_content_core.py check_hooked reads them) */
#define FN_ITEM_KEEPER_FILL 0x80107444u
#define FN_SET_ITEM_TEXTURE 0x800E5DFCu
#define FN_GS_DRAW_OT 0x80098808u
/* partnerWillRefuseItem (src/main/partner_impl.c:1431), the field feed's accept test */
#define FN_REFUSE_ITEM 0x800A72B0u
/* shopFillBuyItemList (src/main/script_common.c:695) and shopFillMeritItemList (src/shop/script_menu.c:1479) */
#define FN_SHOP_BUY_FILL 0x800FA834u
#define FN_SHOP_MERIT_FILL 0x801072C4u
/* pickupItem (src/main/item.c:2639), tamerTickPickupItem's take of a field item once its room test passed */
#define FN_PICKUP_ITEM 0x800C5490u

/* dw_content.cpp: a Digimon key's byte value now (its stock id, or its bound slot; -1), a pack Digimon key bound (-1
 * with why), the key species v has now, and a pack Digimon's name and level from the registry (no bind). */
int dw_content_key_value(const std::string& key);
int dw_content_bind_key(const std::string& key, std::string* why);
std::string dw_content_key_of(int32_t v);
bool dw_content_pack_info(const std::string& key, uint8_t name[21], int* level);

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t GATE = 0x1C;  /* Item.itemColor: 0 field, 1 battle, 2 both, 0xFF none (key item) */

/* `use` as the gate byte (getItemOptionColor, src/main/inventory.c:215-240). */
uint8_t gate_of(const std::string& use) { return use == "field" ? 0 : use == "battle" ? 1 : use == "both" ? 2 : 0xFF; }

/* `sort` as the stock sort index (heal 0 .. misc 5, food 2); -1 for none of them. */
int sort_index(const std::string& sort) {
    static const char* const SORTS[] = {"heal", "cure", "food", "disk", "evolution", "misc"};
    for (int i = 0; i < 6; ++i)
        if (sort == SORTS[i]) return i;
    return -1;
}

/* The places that name an item (include/dw/item.h, map_object.h, script.h:194; docs/GAME.md 17.6). */
constexpr uint32_t INVENTORY = 0x8013D474u;       /* types[30], amounts[30], names[30], size u8 at +0x5A */
constexpr uint32_t TAMER_ITEM = 0x8013D4D0u;      /* TamerItem: WorldItem (SVECTOR, i32 type at +8), time */
constexpr uint32_t DROPPED_ITEMS = 0x8013D4E0u;   /* DroppedItem[11], 16 B: WorldItem, tileX, tileY */
constexpr uint32_t CHEST_ARRAY = 0x80150F00u;     /* Chest[8], 56 B: u8 item at +50 */
constexpr uint32_t SHOP_ITEM_TYPE = 0x80134F78u;  /* u8: the shop row last chosen, never cleared */
constexpr uint32_t ITEM_MENU_LEFT = 0x80134F68u, ITEM_MENU_RIGHT = 0x80134F6Cu;  /* ItemMenuBox*: buf +0, count u8 +8 */
/* The shop lists' budgets (MONEY i32, MERIT i16) and the map row (CURRENT_SCREEN_ID u16); ScriptState* and PSTATS are
 * in content_items.h. */
constexpr uint32_t MONEY = 0x80134EB8u, MERIT = 0x80134FC4u, SCREEN_ROW = 0x80134FFEu;

/* What effects touch (include/dw/entity.h, params.h): the partner's stats in PARTNER_ENTITY (base off, def, speed,
 * brain at +0x38..+0x3E, base hp +0x48, mp +0x4A, current hp +0x4C, mp +0x4E) and PARTNER_PARA's condition (u32 +0:
 * 0x20 injured, 0x40 sick) and timers. GAME_STATE (i8) 1 is a fight, the stock handlers' only battle test. */
constexpr uint32_t GAME_STATE = 0x80134F0Au, ENTITY_TABLE = 0x8012F344u;
constexpr uint32_t PARTNER = 0x801557A8u, BASE_OFF = PARTNER + 0x38, BASE_HP = PARTNER + 0x48, BASE_MP = PARTNER + 0x4A,
                   CUR_HP = PARTNER + 0x4C, CUR_MP = PARTNER + 0x4E;
constexpr uint32_t PARA = 0x80138460u, AREA_TIMER = PARA + 0x34, SICK_TIMER = PARA + 0x36, INJURY_TIMER = PARA + 0x38;
/* PARTNER_PARA's food fields (i16) and the partner's RAISE_DATA row (28 B: energyCap u8 +8, energyThreshold u8 +9),
 * read from the arena, where dw.core moves the game's reads. PARTNER_ANIMATION (i8) is written with startAnimation. */
constexpr uint32_t POOP = PARA + 0x18, TIRED = PARA + 0x22, DISCIPLINE = PARA + 0x28, HAPPINESS = PARA + 0x2A,
                   ENERGY = PARA + 0x3C, STARVATION = PARA + 0x40, WEIGHT = PARA + 0x42, LIFETIME = PARA + 0x48,
                   TRAIN_BOOST = PARA + 0x4C;
constexpr uint32_t PARTNER_ANIMATION = 0x80134E2Cu;
/* handleEvoItems' state (src/main/item.c:2190-2216): EVOLUTION_TARGET i16, HAS_USED_EVOITEM u8; ITEM_SCOLD_FLAG u8, 2
 * after a scold: partnerWillRefuseItem then accepts the next item and clears it (partner_impl.c:1469-1472). The
 * DIGIMON_DATA level byte (+0x1D) is read from the arena, where dw.core moves the game's reads (bound rows are written
 * at bind). */
constexpr uint32_t EVOLUTION_TARGET = 0x80134E50u, HAS_USED_EVOITEM = 0x80134E52u, ITEM_SCOLD_FLAG = 0x80134C59u;
constexpr uint32_t DD_LEVEL = 0x1D;
/* The guest functions the stock handlers call (decomp config/us/symbols*.txt); the BTL_ two live in the battle
 * overlay window, so only with GAME_STATE 1. */
constexpr uint32_t ADD_HEALING_PARTICLE = 0x800C1560u, ADD_ENTITY_TEXT = 0x800DF868u, START_ANIMATION = 0x800C1A04u,
                   SET_FOOD_TIMER = 0x800A4A08u, BTL_HEAL_STATUS = 0x8005ED08u, BTL_REMOVE_DEATH_COUNTDOWN = 0x80062874u,
                   REMOVE_TAMER_ITEM = 0x800C55FCu, CLOSE_INVENTORY_BOXES = 0x800DB238u, TAMER_SET_STATE = 0x800AA188u,
                   PARTNER_SET_STATE = 0x800DF4D0u;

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
std::set<std::string> g_refuse_logged;       /* item_refuse's message, once a key a map (host side, as above) */

uint32_t entry_index_of(const std::string& key) {
    const auto it = std::lower_bound(g_entries.begin(), g_entries.end(), key,
                                     [](const ContentEntry* e, const std::string& k) { return e->key < k; });
    return it != g_entries.end() && (*it)->key == key ? (uint32_t)(it - g_entries.begin()) + 1 : 0;
}

/* SlotTable::fill for items: every row of value v from entry e (content_items.h). The use gate from `use`: field 0,
 * battle 1, both 2, none 0xFF (getItemOptionColor, src/main/inventory.c:215-240); food sorts as misc (5): fishing
 * lists sort 2 as bait and draws its own sprite, so a pack item is never bait. */
bool fill_item(uint32_t v, const ContentEntry& e, std::string* why) {
    try {
        const ContentFields f = content_fields(e);
        const int si = sort_index(content_field(f, "sort")->as_string().str);
        const int16_t s = si < 0 || si == 2 ? 5 : (int16_t)si;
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
        psx_mod_write_byte(para + GATE, gate_of(content_field(f, "use")->as_string().str));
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

std::vector<bool> g_held;  /* content_items_fill: the values the scan finds, by value */
/* content_items_fill: each stock row's price word as the fill wrote it (the source copy, a stock [override] price on
 * top), so a restore prices a stock item as the fill did and never reads the stock table again (a test scribbles it). */
int32_t g_stock_price[CONTENT_N_ITEM_STOCK];
bool g_stock_priced;

/* An item menu box's (id, count) pairs up to its itemCount (script.h:194; destroyItemMenuBox nulls the pointer). */
void scan_menu(uint32_t ptr, void (*add)(uint32_t, const char*, bool)) {
    const uint32_t box = psx_mod_read_word(ptr);
    if (!ram(box)) return;
    const uint32_t buf = psx_mod_read_word(box), n = psx_mod_read_byte(box + 8);
    if (!ram(buf)) return;
    for (uint32_t i = 0; i < n; ++i) add(psx_mod_read_byte(buf + 2 * i), "a shop or Item Keeper list", false);
}

/* SlotTable::scan for items (the reference rule, content_slots.h). The bag, the hand, the field, the chests and the
 * Digimon rows' dropItem hold only item ids (strict); the menus are scratch the next shop reuses (not strict).
 * SHOP_ITEM_TYPE is never cleared after a sale, so it names an item only while a menu box exists: every reader runs
 * inside the shop routine. The dropItem bytes: every stock row (no stock row holds 128-254, so only an override puts
 * a pack value there, pinned for the session) and each bound Digimon slot's row (a freed slot's row keeps stale bytes;
 * the Digimon sweep runs first, so a slot freed at a map load frees its drop in the same load). */
void scan_items(void (*add)(uint32_t, const char*, bool)) {
    const uint32_t size = std::min<uint32_t>(psx_mod_read_byte(INVENTORY + 0x5A), 30);
    for (uint32_t i = 0; i < size; ++i) add(psx_mod_read_byte(INVENTORY + i), "the bag", true);
    add(psx_mod_read_byte(TAMER_ITEM + 8), "the item in hand", true);
    for (uint32_t i = 0; i < 11; ++i) add(psx_mod_read_byte(DROPPED_ITEMS + 16 * i + 8), "an item on the field", true);
    for (uint32_t i = 0; i < 8; ++i) add(psx_mod_read_byte(CHEST_ARRAY + 56 * i + 50), "a chest", true);
    for (uint32_t v = 0; v < CONTENT_N_ROWS; ++v)
        if (v < CONTENT_N_STOCK || content_slot_entry((uint8_t)v))
            add(psx_mod_read_byte(A + CONTENT_OFF_DIGIMON_DATA + v * CONTENT_STRIDE_DIGIMON_DATA + 0x21),
                "a Digimon's drop", true);
    if (ram(psx_mod_read_word(ITEM_MENU_LEFT)) || ram(psx_mod_read_word(ITEM_MENU_RIGHT)))
        add(psx_mod_read_byte(SHOP_ITEM_TYPE), "the shop's chosen item", false);
    scan_menu(ITEM_MENU_LEFT, add);
    scan_menu(ITEM_MENU_RIGHT, add);
}

/* giveItem's rule (src/main/item.c:2562-2614) on a bag laid out as INVENTORY: an existing stack of v below the size
 * grows to at most 99; else slot `want` when it is below the size and free, else the first free slot below it, takes
 * (v, n) with the first name cell no slot uses. The slot, with *added what went in; -1: no free slot; -2: the stack
 * holds 99. */
int bag_put(uint32_t bag, uint8_t v, uint32_t n, int want, uint32_t* added) {
    const uint32_t size = std::min<uint32_t>(psx_mod_read_byte(bag + 0x5A), 30), amounts = bag + 30, names = bag + 60;
    for (uint32_t i = 0; i < size; ++i) {
        if (psx_mod_read_byte(bag + i) != v) continue;
        const uint32_t have = psx_mod_read_byte(amounts + i);
        if (have >= 99) return -2;
        *added = std::min<uint32_t>(99 - have, n);
        psx_mod_write_byte(amounts + i, (uint8_t)(have + *added));
        return (int)i;
    }
    int at = want >= 0 && (uint32_t)want < size && psx_mod_read_byte(bag + (uint32_t)want) == 0xFF ? want : -1;
    for (uint32_t i = 0; at < 0 && i < size; ++i)
        if (psx_mod_read_byte(bag + i) == 0xFF) at = (int)i;
    if (at < 0) return -1;
    bool used[30] = {false};
    for (uint32_t j = 0; j < size; ++j) {
        const uint32_t c = psx_mod_read_byte(names + j);
        if (c < size) used[c] = true;
    }
    uint32_t cell = 0;
    while (cell < size && used[cell]) ++cell;
    psx_mod_write_byte(bag + (uint32_t)at, v);
    psx_mod_write_byte(amounts + (uint32_t)at, (uint8_t)n);
    psx_mod_write_byte(names + (uint32_t)at, (uint8_t)cell);
    *added = n;
    return at;
}

/* handleDoubleFloppy(itemId) (src/main/item.c:2351), every slot row's handler: an id >= 128 is a pack item, whose
 * effects run here (content_effects_run) and never a stock handler's body. An id below 128 declines: stock items, and
 * handleStatusItems(9)'s own call of it. */
int ov_item_use(struct CPUState* cpu) {
    const uint32_t id = cpu->gpr[4] & 0xFFFF;
    if (id < CONTENT_N_ITEM_STOCK) return 0;
    const ContentEntry* e = content_items_entry((uint8_t)id);
    const std::string key = e ? e->key : "unbound item value " + std::to_string(id);
    if (g_used_logged.insert(key).second) plan_log("used " + key);
    if (e) content_effects_run(cpu, *e, (int8_t)psx_mod_read_byte(GAME_STATE) == 1);
    return 1;
}

/* partnerWillRefuseItem() (src/main/partner_impl.c:1431-1495; 1 refuses: the head shake, the item stays in the bag
 * and its handler never runs): the original first, so stock ids and the RNG draws are unchanged, then a pack item it
 * accepted (an id >= 128 passes every stock test) gets the pack rule, content_items_refuse. */
int ov_item_refuse(struct CPUState* cpu) {
    const uint8_t scold = psx_mod_read_byte(ITEM_SCOLD_FLAG);
    func_override_call_original(cpu);
    const uint32_t id = psx_mod_read_word(TAMER_ITEM + 8);
    if (cpu->gpr[2] != 0 || id < CONTENT_N_ITEM_STOCK || id > 254) return 1;
    std::string why;
    if (!content_items_refuse((uint8_t)id, &why)) return 1;
    cpu->gpr[2] = 1;
    if (scold == 2) psx_mod_write_byte(ITEM_SCOLD_FLAG, 2);  /* the original spent the "after a scold" grace on an
                                                                accept this refusal undoes: it is kept for the next */
    const std::string key = content_items_entry((uint8_t)id)->key;
    if (g_refuse_logged.insert(key).second) plan_log("refused " + key + ": " + why);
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

/* ---- pack item icons (docs/GAME.md 17.2: no free VRAM, so a pack icon borrows a stock cell per draw) ------------
 * The borrowed cell and CLUT row are Giga Hand's (item 125): ITEM.TIM cell u 208, v 112 of the page at (320, 0), so
 * VRAM (372, 112), 4 x 16 halfwords; CLUT row ITEM_CLUT_DATA[125] = 4, VRAM (224, 492), 16 halfwords. */
constexpr uint32_t BORROW = 125;
constexpr uint32_t CELL_X = 320 + BORROW % 16 * 4, CELL_Y = BORROW / 16 * 16, CLUT_X = 224, CLUT_Y = 488 + 4;
constexpr uint32_t U = BORROW % 16 * 16, V = BORROW / 16 * 16;
constexpr uint16_t CLUT = CLUT_Y << 6 | CLUT_X >> 4;  /* getClut */
constexpr uint16_t TPAGE = 320 >> 6;                  /* getTPage(0, 0, 320, 0), as every caller sets it */
constexpr uint32_t ICON_BYTES = 32 + 128;             /* an upload's payload: the 16 CLUT colours, then 4 x 16 pixels */

/* The packet block (psx_mod_alloc_gpu_dma_memory, guest memory, so savestates, rewind and render passes carry it):
 * the frame's list (u32 count, u32 half, then RECORDS rows of u32 prim, u32 value), then two halves of CAP icons'
 * nodes, a half per splice pass. An icon's nodes: load (the cell upload, the CLUT upload, a cache flush), draw (the
 * POLY_FT4's 9 words), restore (the uploads of ITEM.TIM's words). */
constexpr uint32_t CAP = 64, RECORDS = 256;
constexpr uint32_t UPLOAD_WORDS = 3 + 32 + 3 + 8 + 1;
constexpr uint32_t NODE_BYTES = 4 * (2 * (1 + UPLOAD_WORDS) + 1 + 9);
constexpr uint32_t LIST = 8, HALVES = LIST + 8 * RECORDS, BLOCK = HALVES + 2 * CAP * NODE_BYTES;

uint32_t g_block;                               /* 0: no packet block, every pack icon is left undrawn */
uint8_t g_stock_words[ICON_BYTES];              /* ITEM.TIM's borrowed words, read at activation */
bool g_stock_ok;
const ContentRegistry* g_reg;
std::map<std::string, std::vector<uint8_t>> g_icons;  /* by key: the upload payload, empty when the file is unusable */
std::set<std::string> g_icon_logged;            /* each icon message once (host side: a log, not game state) */

void icon_log(const std::string& s) {
    if (g_icon_logged.insert(s).second) plan_log(s);
}

/* The upload payload of value v's icon (its file read once by key), or nullptr: unbound, or no usable file. */
const uint8_t* icon_of(uint8_t v) {
    const ContentEntry* e = content_items_entry(v);
    if (!e) return icon_log("item value " + std::to_string(v) + " is not bound: no icon is drawn"), nullptr;
    auto it = g_icons.find(e->key);
    if (it == g_icons.end()) {
        std::vector<uint8_t> out;
        const ContentValue* f = g_reg ? content_field(content_fields(*e), "icon") : nullptr;
        if (f && f->is_string()) {
            const std::vector<uint8_t> b = content_icon_file_head(
                std::filesystem::u8path(content_asset_folder(*g_reg, *e, "icon")) / std::filesystem::u8path(f->as_string().str));
            ContentTim t;
            if (content_icon_problem(b.data(), b.size()).empty() && content_tim4(b, &t)) {
                out.assign(b.begin() + 20, b.begin() + 52);
                out.insert(out.end(), b.begin() + t.image, b.begin() + t.image + 128);
            }
        }
        if (out.empty()) icon_log(e->key + ": its icon file is no longer a 16 x 16 4-bit TIM: no icon is drawn");
        it = g_icons.emplace(e->key, std::move(out)).first;
    }
    return it->second.empty() ? nullptr : it->second.data();
}

/* Two GP0 0xA0 uploads (the cell's 4 x 16 halfwords, then the CLUT row's 16) and GP0 0x01 (texture cache flush) from
 * an upload payload, at `at`: UPLOAD_WORDS words. */
uint32_t put_uploads(uint32_t at, const uint8_t* p) {
    const auto word = [&](uint32_t w) { psx_mod_write_word(at, w), at += 4; };
    const auto data = [&](const uint8_t* b, uint32_t n) {
        for (uint32_t i = 0; i < n; i += 4) word(b[i] | b[i + 1] << 8 | b[i + 2] << 16 | (uint32_t)b[i + 3] << 24);
    };
    word(0xA0000000u), word(CELL_Y << 16 | CELL_X), word(16u << 16 | 4u), data(p + 32, 128);
    word(0xA0000000u), word(CLUT_Y << 16 | CLUT_X), word(1u << 16 | 16u), data(p, 32);
    word(0x01000000u);
    return at;
}

/* setItemTexture(POLY_FT4* prim, u8 id) (src/main/utils2.c:288-307): a stock id declines (the stock body runs, with
 * dw.core's ITEM_CLUT retarget inside it). An id 128-254: the UVs, CLUT and tpage written as the stock body writes
 * them (setUVWH(prim, u, v, 16, 16), setClut), naming the borrowed cell and row, and the prim recorded for the splice. */
int ov_item_icon(struct CPUState* cpu) {
    const uint32_t prim = cpu->gpr[4], id = cpu->gpr[5] & 0xFF;
    if (id < CONTENT_N_ITEM_STOCK || id == 0xFF || !ram(prim)) return 0;
    const uint32_t uv[4][2] = {{U, V}, {U + 16, V}, {U, V + 16}, {U + 16, V + 16}};
    for (uint32_t k = 0; k < 4; ++k) {
        psx_mod_write_byte(prim + 12 + 8 * k, (uint8_t)uv[k][0]);
        psx_mod_write_byte(prim + 13 + 8 * k, (uint8_t)uv[k][1]);
    }
    psx_mod_write_half(prim + 14, CLUT);
    psx_mod_write_half(prim + 22, TPAGE);
    /* Unrecorded, the prim would draw the borrowed cell (Giga Hand): its tag length 0 instead, a transparent cell. Both
     * callers SetPolyFT4 before this call and AddPrim after it keeps the length (utils2.c:276-285, item.c:2488-2501). */
    if (!g_block) return psx_mod_write_byte(prim + 3, 0), icon_log("no packet block: pack item icons are not drawn"), 1;
    const uint32_t n = psx_mod_read_word(g_block);
    if (n >= RECORDS)
        return psx_mod_write_byte(prim + 3, 0),
               icon_log("more than " + std::to_string(RECORDS) + " pack item icons in a frame"), 1;
    psx_mod_write_word(g_block + LIST + 8 * n, prim);
    psx_mod_write_word(g_block + LIST + 8 * n + 4, id);
    psx_mod_write_word(g_block, n + 1);
    return 1;
}

/* The splice, before the ordering table goes to the GPU: each recorded prim that still carries the borrowed signature
 * (a POLY_FT4 tag and code, tpage, CLUT, u0 v0; the field's close-up 15 x 15 UVs pass) gets three nodes in this pass's
 * half, linked load -> draw -> restore -> the prim's old next, and its own tag becomes length 0 linking to the load. A
 * prim past CAP, of an unbound value or a broken file, or with no stock words to restore, is left undrawn (its tag
 * length 0, linking on): a transparent cell. The list is cleared. Uploads never share a node with the draw: the
 * widescreen pre-pass stops reading a node at its first 0xA0-0xBF (psxrecomp gpu.c gpu_ws_prepass_linked_list). */
void splice() {
    if (!g_block) return;
    const uint32_t n = std::min(psx_mod_read_word(g_block), RECORDS);
    if (!n) return;
    psx_mod_write_word(g_block, 0);
    const uint32_t half = psx_mod_read_word(g_block + 4) & 1, base = g_block + HALVES + half * CAP * NODE_BYTES;
    uint32_t used = 0;
    for (uint32_t i = 0; i < n; ++i) {
        const uint32_t prim = psx_mod_read_word(g_block + LIST + 8 * i);
        const uint8_t v = (uint8_t)psx_mod_read_word(g_block + LIST + 8 * i + 4);
        if (!ram(prim)) continue;
        const uint32_t tag = psx_mod_read_word(prim), uvc = psx_mod_read_word(prim + 12);
        if (tag >> 24 != 9 || (psx_mod_read_byte(prim + 7) & 0xFC) != 0x2C || uvc != ((uint32_t)CLUT << 16 | V << 8 | U) ||
            psx_mod_read_half(prim + 22) != TPAGE)
            continue;
        const uint8_t* icon = icon_of(v);
        if (!icon || used == CAP || !g_stock_ok) {
            if (icon && used == CAP) icon_log("more than " + std::to_string(CAP) + " pack item icons in a frame: the rest are not drawn");
            psx_mod_write_word(prim, tag & 0xFFFFFFu);
            continue;
        }
        const uint32_t load = base + used++ * NODE_BYTES, draw = load + 4 * (1 + UPLOAD_WORDS),
                       restore = draw + 4 * 10;
        psx_mod_write_word(load, UPLOAD_WORDS << 24 | (draw & 0xFFFFFFu));
        put_uploads(load + 4, icon);
        psx_mod_write_word(draw, 9u << 24 | (restore & 0xFFFFFFu));
        copy(draw + 4, prim + 4, 36);
        psx_mod_write_word(restore, UPLOAD_WORDS << 24 | (tag & 0xFFFFFFu));
        /* The disc's ITEM.TIM words, not live VRAM: a texture mod that changes Giga Hand's cell or row is put back to the
         * disc's after a frame that draws a pack icon. */
        put_uploads(restore + 4, g_stock_words);
        psx_mod_write_word(prim, load & 0xFFFFFFu);
    }
    if (used) psx_mod_write_word(g_block + 4, half ^ 1);
}

/* GsDrawOt(GsOT*) (libgs; `lw a0, 16(a0); jal DrawOTag`): the splice, then the original. */
int ov_draw_ot(struct CPUState* cpu) {
    splice();
    func_override_call_original(cpu);
    return 1;
}

/* addWithLimit (src/main/item.c:2917): *v += amount, capped on top only. */
void add_limit(uint32_t at, int32_t amount, int32_t limit) {
    const int32_t v = (int16_t)psx_mod_read_half(at) + amount;
    psx_mod_write_half(at, (uint16_t)(v > limit ? limit : v));
}

int32_t half(uint32_t at) { return (int16_t)psx_mod_read_half(at); }
void put(uint32_t at, int32_t v) { psx_mod_write_half(at, (uint16_t)v); }
uint32_t raise_row() { return A + CONTENT_OFF_RAISE + psx_mod_read_word(PARTNER) * CONTENT_STRIDE_RAISE; }

/* handleFood's epilogue (src/main/item.c:2905-2927) with a pack food's values: addEnergy (capped at energyCap),
 * reduceTiredness (here a delta: + tires, floored at 0), addHappiness and addDiscipline (capped at 100, no floor),
 * addWeight (1-99), decreasePoopLevel, setTrainingBoost(0, 0, 0) (a running boost cancelled) and the lifetime. No
 * favourite-food bonus (a pack item cannot be a favourite food) and no sickness roll. */
void food(const ItemEffect& x) {
    put(ENERGY, std::min<int32_t>(half(ENERGY) + x.energy, psx_mod_read_byte(raise_row() + 8)));
    put(TIRED, std::max(half(TIRED) + x.tiredness, 0));
    put(HAPPINESS, std::min(half(HAPPINESS) + x.happiness, 100));
    put(DISCIPLINE, std::min(half(DISCIPLINE) + x.discipline, 100));
    put(WEIGHT, std::clamp(half(WEIGHT) + x.weight, 1, 99));
    put(POOP, half(POOP) - 1);
    for (uint32_t i = 0; i < 3; ++i) put(TRAIN_BOOST + 2 * i, 0);
    put(LIFETIME, half(LIFETIME) + x.lifetime);
}

/* partnerHandleFoodFeed (src/main/partner_impl.c:1615-1654), which returns early for an id >= 128 when the stock call
 * after the handler makes it, so this is its only run. Hungry: at the energy threshold, happiness +5, discipline +1,
 * the hungry bit cleared, setFoodTimer and starvation 0, and animation 0xB. Fed while full: happiness -3, discipline -2.
 * No clamps (tickConditionBoundaries clamps). */
void hunger(Guest& g, int32_t partner) {
    const uint32_t type = psx_mod_read_word(PARTNER);
    const bool sated = half(ENERGY) >= psx_mod_read_byte(raise_row() + 9);
    const uint32_t c = psx_mod_read_word(PARA);
    if (!(c & 4)) {
        put(HAPPINESS, half(HAPPINESS) - 3);
        put(DISCIPLINE, half(DISCIPLINE) - 2);
        return;
    }
    if (!sated) return;
    put(HAPPINESS, half(HAPPINESS) + 5);
    put(DISCIPLINE, half(DISCIPLINE) + 1);
    psx_mod_write_word(PARA, c & ~4u);
    g.call(SET_FOOD_TIMER, {(int32_t)type});
    put(STARVATION, 0);
    psx_mod_write_byte(PARTNER_ANIMATION, 0xB);
    g.call(START_ANIMATION, {partner, 0xB});
}

/* An evolve target's byte value: its stock id or bound slot, else the pack Digimon bound now; -1 with *why. */
int evolve_target(const std::string& into, std::string* why) {
    const int v = dw_content_key_value(into);
    return v >= 0 ? v : dw_content_bind_key(into, why);
}

uint8_t level_of(int32_t t) {
    return psx_mod_read_byte(A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)t * CONTENT_STRIDE_DIGIMON_DATA + DD_LEVEL);
}

/* The slot table's why without its leading "ERROR: ", for a line that has its own. */
std::string unprefixed(std::string why) {
    if (!why.compare(0, 7, "ERROR: ")) why.erase(0, 7);
    return why;
}

/* The evolve rules (handleEvoItems' and partnerWillRefuseItem's, without the stock bug: GAME.md 12.2): "" accepts.
 * The target is not the partner; `from` holds the partner's key; with no `from` the target is one level up (the
 * DIGIMON_DATA level byte, or for a pack target not bound yet its registry level, the byte its bind writes). Only an
 * accepted target is bound, here, so the handler's bind right after cannot fail; one that cannot be bound is an ERROR
 * naming the item and the target. */
std::string evolve_refusal(const ContentEntry& e, const ItemEffect& x) {
    const int32_t partner = (int32_t)psx_mod_read_word(PARTNER);
    const int now = dw_content_key_value(x.into);  /* -1: a pack target not bound (never the partner, which is) */
    if (now == partner) return "evolve: the partner is " + x.into + " already";
    const std::string pkey = dw_content_key_of(partner);
    if (!x.from.empty() && std::find(x.from.begin(), x.from.end(), pkey) == x.from.end())
        return "evolve: the partner (" + (pkey.empty() ? std::to_string(partner) : pkey) + ") is not in its from list";
    uint8_t name[21];
    int level = now >= 0 ? level_of(now) : -1;
    if (x.from.empty() && (now >= 0 || dw_content_pack_info(x.into, name, &level)) && level != level_of(partner) + 1)
        return "evolve: " + x.into + " is level " + std::to_string(level) + ", the partner level " +
               std::to_string(level_of(partner)) + " (no from list: one level up only)";
    std::string why;
    if (now < 0 && evolve_target(x.into, &why) < 0) {
        plan_log("ERROR: item " + e.key + ": its evolve target " + x.into + " cannot be bound: " + unprefixed(why) +
                 "; the feed is refused and the item kept");
        return "evolve: its target " + x.into + " cannot be bound";
    }
    return "";
}

/* Why a teach would not teach (dw_move_teach_check, which changes nothing): "" teaches. */
std::string teach_why(const ItemEffect& x) {
    switch (dw_move_teach_check(x.move.c_str())) {
    case DW_TEACH_TAUGHT: return "";
    case DW_TEACH_KNOWN: return "the partner knows " + x.move + " already";
    case DW_TEACH_NOT_LEARNER: {
        const int32_t partner = (int32_t)psx_mod_read_word(PARTNER);
        const std::string pkey = dw_content_key_of(partner);
        return "the partner (" + (pkey.empty() ? std::to_string(partner) : pkey) + ") cannot learn " + x.move;
    }
    default: return x.move + " is not loaded in this session";
    }
}

/* The stock buy list's flag rule (shopFillBuyItemList, src/main/script_common.c:719-757) for value v at `price`
 * against `budget`: 0 when it costs more; with a free bag slot 1 unless a stack of it holds 99; with none, 1 when a
 * stack of it holds under 99 (giveItem keeps one stack a type). The stock merit list skips the 99 test with a free slot
 * (src/shop/script_menu.c:1508-1527), so a 99 stack takes merit for nothing: its pack rows take this rule instead. */
uint8_t list_flag(uint8_t v, int32_t price, int32_t budget) {
    if (price > budget) return 0;
    const uint32_t size = std::min<uint32_t>(psx_mod_read_byte(INVENTORY + 0x5A), 30);
    bool space = false, stack = false;
    for (uint32_t i = 0; i < size; ++i) {
        const uint8_t t = psx_mod_read_byte(INVENTORY + i);
        space |= t == 0xFF;
        if (t != v) continue;
        if (psx_mod_read_byte(INVENTORY + 30 + i) == 99) return 0;
        stack = true;
    }
    return space || stack ? 1 : 0;
}

/* A shop list's pack rows, after the stock rows the original wrote into the box at `ptr` (ITEM_MENU_LEFT's buy list,
 * ITEM_MENU_RIGHT's merit list: 128 pairs each, openShop and openMeritShop allocate 0x100 B): every pack item in key
 * order that the list takes (its sold_at names `shop`; shop "" is the merit list: merit_price > 0), bound now and
 * appended as (value, flag) while the list holds under 128 rows. A bind that fails skips its row with a line; the
 * 129th row ends the list with one. -> some row has flag 1. */
bool pack_rows(uint32_t ptr, const std::string& shop) {
    const bool merit = shop.empty();
    const uint32_t box = psx_mod_read_word(ptr);
    const uint32_t buf = ram(box) ? psx_mod_read_word(box) : 0;
    if (!ram(buf)) return false;
    const std::string where = merit ? "merit shop" : "shop " + shop;
    const int32_t budget = merit ? (int16_t)psx_mod_read_half(MERIT) : (int32_t)psx_mod_read_word(MONEY);
    uint32_t n = psx_mod_read_byte(box + 8);
    bool any = false;
    for (const ContentEntry* e : g_entries) {
        try {
            const ContentFields f = content_fields(*e);
            const ContentValue* at = content_field(f, merit ? "merit_price" : "sold_at");
            if (!at || (merit ? at->as_integer() <= 0
                              : !at->is_array() ||
                                    std::none_of(at->as_array().begin(), at->as_array().end(),
                                                 [&](const ContentValue& k) { return k.as_string().str == shop; })))
                continue;
        } catch (const std::exception& ex) {
            slot_log_once(where + ": " + e->key + " not listed: " + ex.what());
            continue;
        }
        if (n >= 128) {
            slot_log_once(where + ": the list holds 128 rows: " + e->key +
                          " and the pack items after it are not listed");
            break;
        }
        std::string why;
        const int v = content_items_bind(e->key, &why);
        if (v < 0) {
            slot_log_once(where + ": " + e->key + " not listed: " + unprefixed(why));
            continue;
        }
        const uint32_t para = A + CONTENT_OFF_ITEM_PARA + (uint32_t)v * CONTENT_STRIDE_ITEM_PARA;
        const int32_t price = merit ? psx_mod_read_half(para + 0x18) : (int32_t)psx_mod_read_word(para + 0x14);
        const uint8_t flag = list_flag((uint8_t)v, price, budget);
        psx_mod_write_byte(buf + 2 * n, (uint8_t)v);
        psx_mod_write_byte(buf + 2 * n + 1, flag);
        psx_mod_write_byte(box + 8, (uint8_t)++n);
        any |= flag != 0;
    }
    return any;
}

/* The pack screen on view (a pool row bound to one), or nullptr. */
const ContentEntry* screen_now() {
    const uint16_t row = psx_mod_read_half(SCREEN_ROW);
    return row >= 239 && row <= 252 ? content_map_entry(row) : nullptr;
}

int pstat_now(int n) {
    const uint32_t st = psx_mod_read_word(SCRIPT_STATE_PTR);
    return ram(st) ? psx_mod_read_byte(st + PSTATS + (uint32_t)n) : 0;
}

/* openShop's Buy pane is up (its list or an amount box over it): ITEM_MENU_TYPE 0 with the routine waiting in state 1
 * and no keeper line or choice (SCRIPT_TEXTBOX_MODE 0 or 3; src/main/script_common.c:1618-1725, script_textbox.c:969).
 * Every way from Buy to Sell passes the Buy/Sell/Quit choice (mode 2), and Buy fills its list again (state 4). */
bool buy_pane() {
    constexpr uint32_t SCRIPT_STATE_2 = 0x80134FFAu, SCRIPT_TEXTBOX_MODE = 0x80135008u, ITEM_MENU_TYPE = 0x80135011u;
    const uint8_t mode = psx_mod_read_byte(SCRIPT_TEXTBOX_MODE);
    return !psx_mod_read_byte(ITEM_MENU_TYPE) && psx_mod_read_byte(SCRIPT_STATE_2) == 1 && (mode == 0 || mode == 3);
}

/* A good's value now without binding: a stock key's id, a pack item's bound value; -1 for neither. */
int good_now(const std::string& key) {
    static const std::string pre = "stock:item/";
    if (!key.compare(0, pre.size(), pre)) {
        const auto& names = g_reg->stock.items;
        const auto it = std::find(names.begin(), names.end(), key.substr(pre.size()));
        return it == names.end() ? -1 : (int)(it - names.begin());
    }
    const uint32_t i = entry_index_of(key);
    return i ? slot_of(g_items, i) : -1;
}

/* The price the registry writes value v's ITEM_PARA row from: a bound pack item's `price` (fill_item), a stock row's
 * as content_items_fill wrote it (g_stock_price); -1 for a value nothing binds or before the fill. Never a guest table
 * read now: the arena word may be a shop's, and the stock table is dead once filled. */
int32_t source_price(int v) {
    if (v < 0 || v > 254) return -1;
    if (v >= (int)CONTENT_N_ITEM_STOCK) {
        const ContentEntry* e = content_items_entry((uint8_t)v);
        try {
            return e ? (int32_t)content_field(content_fields(*e), "price")->as_integer() : -1;
        } catch (const std::exception&) {
            return -1;
        }
    }
    return g_stock_priced ? g_stock_price[v] : -1;
}

uint32_t price_word(int v) { return A + CONTENT_OFF_ITEM_PARA + (uint32_t)v * CONTENT_STRIDE_ITEM_PARA + 0x14; }

/* The [[shop]] SHOP_PSTAT names on the pack screen on view (docs/CONTENT.md, "Shops on pack screens"): false when none
 * is open there. */
bool open_pack_shop(MapShop* out, std::string* key) {
    const int k = pstat_now(SHOP_PSTAT);
    const ContentEntry* e = k > 0 ? screen_now() : nullptr;
    if (!e) return false;
    const std::vector<MapShop> shops = content_map_shops(*e);
    if ((size_t)k > shops.size()) return false;
    *out = shops[(size_t)k - 1];
    *key = e->key;
    return true;
}

/* An open pack shop's list: the rows the original wrote (the `found` gate's item 0) replaced by the shop's goods in
 * order, each bound now (a pack item that cannot bind is skipped with one line) and its arena price word set to the
 * good's price first, so the price column, the amount box and the purchase all charge it (docs/GAME.md 17.11). Flags by
 * list_flag. -1: no pack shop is open; else 1 when some row has flag 1. */
int pack_shop_rows() {
    MapShop s;
    std::string screen;
    if (!g_reg || !open_pack_shop(&s, &screen)) return -1;
    const uint32_t box = psx_mod_read_word(ITEM_MENU_LEFT);
    const uint32_t buf = ram(box) ? psx_mod_read_word(box) : 0;
    if (!ram(buf)) return -1;
    const int32_t budget = (int32_t)psx_mod_read_word(MONEY);
    uint32_t n = 0;
    bool any = false;
    for (const auto& [key, price] : s.goods) {
        std::string why;
        const int v = key.compare(0, 6, "stock:") ? content_items_bind(key, &why) : good_now(key);
        if (v < 0) {
            slot_log_once("shop " + s.name + " of " + screen + ": " + key + " not listed: " +
                          (why.empty() ? "not a stock item" : unprefixed(why)));
            continue;
        }
        const int32_t p = price ? price : source_price(v);
        if (p < 0) continue;  /* nothing prices it: unlisted rather than sold at a stale word */
        psx_mod_write_word(price_word(v), (uint32_t)p);
        const uint8_t flag = list_flag((uint8_t)v, p, budget);
        psx_mod_write_byte(buf + 2 * n, (uint8_t)v);
        psx_mod_write_byte(buf + 2 * n + 1, flag);
        ++n;
        any |= flag != 0;
    }
    psx_mod_write_byte(box + 8, (uint8_t)n);
    return any ? 1 : 0;
}

/* shopFillBuyItemList() (src/main/script_common.c:695-762; openShop's Buy, and again after every purchase): the
 * original first (the stock rows, from the open shop's triggers 0x180-0x1FF); on a pack screen with a shop open, the
 * list is the shop's (pack_shop_rows); else the open shop's pack rows follow (content_shop_key; no key, no rows), their
 * flags ORed into its "can buy anything". */
int ov_shop_buy(struct CPUState* cpu) {
    func_override_call_original(cpu);
    if (!g_ready) return 1;
    if (const int r = pack_shop_rows(); r >= 0) return cpu->gpr[2] = (uint32_t)r, 1;
    if (g_entries.empty()) return 1;
    const std::string shop = content_shop_key_now();
    if (!shop.empty() && pack_rows(ITEM_MENU_LEFT, shop)) cpu->gpr[2] = 1;
    return 1;
}

/* shopFillMeritItemList() (src/shop/script_menu.c:1479-1530; openMeritShop state 5): the original first (every stock
 * row with a merit price), then every pack item with one, their flags ORed into its result likewise. */
int ov_shop_merit(struct CPUState* cpu) {
    func_override_call_original(cpu);
    if (g_ready && !g_entries.empty() && pack_rows(ITEM_MENU_RIGHT, "")) cpu->gpr[2] = 1;
    return 1;
}

/* pickupItem(index) (src/main/item.c:2639-2650): giveItem(type, 1) and, given, deleteDroppedItem. The slot is read
 * first (the original empties it), then the original runs; an item given (v0 != 0) may be a pack screen's once pickup,
 * whose flag content_map_picked_up sets. Stock keeps no flag for a field item (docs/GAME.md 4.6). */
int ov_pickup_item(struct CPUState* cpu) {
    const int16_t i = (int16_t)cpu->gpr[4];
    const uint32_t at = DROPPED_ITEMS + 16 * (uint32_t)i;
    const bool slot = i >= 0 && i < 11;
    const uint8_t v = slot ? psx_mod_read_byte(at + 8) : 0xFF;
    const int16_t cx = slot ? (int16_t)psx_mod_read_half(at + 12) : -1, cy = slot ? (int16_t)psx_mod_read_half(at + 14) : -1;
    func_override_call_original(cpu);
    if (cpu->gpr[2] != 0 && v != 0xFF) content_map_picked_up(v, cx, cy);
    return 1;
}
}  // namespace

void content_shops_restore(bool always) {
    if (!g_ready || !g_reg) return;
    const auto put_back = [](int v) {
        const int32_t p = source_price(v);
        if (p >= 0 && psx_mod_read_word(price_word(v)) != (uint32_t)p) psx_mod_write_word(price_word(v), (uint32_t)p);
    };
    if (always) {  /* every row: a shop left by a warp priced goods of the screen before */
        for (int v = 0; v <= 254; ++v) put_back(v);
        return;
    }
    const ContentEntry* e = !pstat_now(SHOP_PSTAT) || !buy_pane() ? screen_now() : nullptr;
    if (!e || !e->data.is_table() || !e->data.as_table().count("shop")) return;
    for (const MapShop& s : content_map_shops(*e))
        for (const auto& g : s.goods) put_back(good_now(g.first));
}

std::string content_shop_key(uint16_t row, int pstat24) {
    const std::vector<std::string>& s = content_stock_shops();  /* the table's order: market_manager, betamon,
                                                                    item_shop, then the four secret stalls */
    const int i = row == 131                 ? 0
                  : row >= 180 && row <= 203 ? 1
                  : row == 216               ? 2
                  : row == 217 && pstat24 >= 0 && pstat24 < 4 ? 3 + pstat24
                                                              : -1;
    return i < 0 ? "" : "stock:shop/" + s[(size_t)i];
}

std::string content_shop_key_now() {
    const uint32_t st = psx_mod_read_word(SCRIPT_STATE_PTR);
    return content_shop_key(psx_mod_read_half(SCREEN_ROW), ram(st) ? psx_mod_read_byte(st + PSTATS + 24) : -1);
}

bool content_items_refuse(uint8_t v, std::string* why) {
    const ContentEntry* e = content_items_entry(v);
    if (!e) return false;  /* unbound: the use override claims it and does nothing */
    std::vector<ItemEffect> fx;
    try {
        fx = content_item_effects(*e);
    } catch (const std::exception&) {
        return false;  /* the use override logs it */
    }
    for (const ItemEffect& x : fx) {
        if (x.type == EffectType::Food && x.refuse_when_full && !(psx_mod_read_word(PARA) & 4))
            return *why = "the partner is full (refuse_when_full)", true;
        if (x.type == EffectType::Evolve && !(*why = evolve_refusal(*e, x)).empty()) return true;
        if (x.type == EffectType::Teach && !(*why = teach_why(x)).empty()) return *why = "teach: " + *why, true;
    }
    return false;
}

/* The stock handlers' work (recon 1; src/main/item.c) on the partner, effect by effect in file order. In battle stat,
 * food, evolve and teach do nothing, and the floating numbers and BTL_ calls run only there. */
void content_effects_run(struct CPUState* cpu, const ContentEntry& e, bool battle) {
    std::vector<ItemEffect> fx;
    try {
        fx = content_item_effects(e);
    } catch (const std::exception& ex) {
        return plan_log("ERROR: item " + e.key + ": its effects do not read: " + ex.what());
    }
    static const char* const TYPES[] = {"heal", "cure", "revive", "stat", "food", "evolve", "set_var", "teach"};
    Guest g(cpu);
    const int32_t partner = (int32_t)psx_mod_read_word(ENTITY_TABLE + 4);
    const auto text = [&](int32_t value, int icon) { g.call(ADD_ENTITY_TEXT, {partner, 0, 0xB, value, icon}); };
    bool fed = false;  /* a food effect with hunger: partnerHandleFoodFeed's work once, after them all, as the stock
                          call follows the handler (two such effects get one hunger test, on their summed energy) */
    bool evolved = false;  /* the loader refuses food with evolve; this backstop keeps the hunger work (an animation,
                              setFoodTimer) off a partner already set to evolve */
    for (size_t n = 0; n < fx.size(); ++n) {
        const ItemEffect& x = fx[n];
        const bool alive = psx_mod_read_half(CUR_HP) != 0;
        switch (x.type) {
        case EffectType::Heal:  /* handleHPHealingItem / handleMPHealingItem / handleDoubleFloppy */
            if (!alive) break;
            if (x.hp) add_limit(CUR_HP, x.hp, (int16_t)psx_mod_read_half(BASE_HP));
            if (x.mp) add_limit(CUR_MP, x.mp, (int16_t)psx_mod_read_half(BASE_MP));
            if (battle && x.hp) text(x.hp, 1);
            if (battle && x.mp) text(x.mp, 2);
            g.call(ADD_HEALING_PARTICLE, {partner, std::max(x.hp, x.mp) >= 5000 ? 1 : 0});  /* HEAL_EFFECT_VARIANT */
            break;
        case EffectType::Cure: {  /* handleStatusItems 8 (Various) and handleMedicineHealing at 100% */
            if (!alive) break;
            if (x.status && battle) g.call(BTL_HEAL_STATUS, {1});
            uint32_t c = psx_mod_read_word(PARA);
            const uint32_t was = c;
            if (x.injury && (c & 0x20)) c &= ~0x20u, psx_mod_write_half(INJURY_TIMER, 0);
            if (x.sickness && (c & 0x40))
                c &= ~0x40u, psx_mod_write_half(SICK_TIMER, 0), psx_mod_write_half(AREA_TIMER, 0);
            if (c != was) psx_mod_write_word(PARA, c), g.call(ADD_HEALING_PARTICLE, {partner, 0});
            break;
        }
        case EffectType::Revive: {  /* handleRestore 0xB (half) and 0xC (full) */
            if (battle) g.call(BTL_REMOVE_DEATH_COUNTDOWN, {});
            if (!alive) g.call(START_ANIMATION, {partner, 0x2C});
            const int32_t amount = x.full ? 9999 : (int16_t)psx_mod_read_half(BASE_HP) / 2;
            if (x.full && battle) g.call(BTL_HEAL_STATUS, {0});
            add_limit(CUR_HP, amount, (int16_t)psx_mod_read_half(BASE_HP));
            if (battle) text(amount, 1);
            g.call(ADD_HEALING_PARTICLE, {partner, 1});
            break;
        }
        case EffectType::Stat: {  /* handleChips: base stats only, the current HP and MP untouched */
            if (battle) break;
            const int32_t add[4] = {x.off, x.def, x.speed, x.brain};
            for (uint32_t i = 0; i < 4; ++i)
                if (add[i]) add_limit(BASE_OFF + 2 * i, add[i], 999);
            if (x.hp_max) add_limit(BASE_HP, x.hp_max, 9999);
            if (x.mp_max) add_limit(BASE_MP, x.mp_max, 9999);
            break;
        }
        case EffectType::Food:  /* handleFood's epilogue */
            if (battle) break;
            food(x);
            fed |= x.hunger;
            break;
        case EffectType::Evolve: {  /* handleEvoItems: the target the refusal bound, pending, then the scene */
            if (battle) break;
            std::string why;
            const int v = evolve_target(x.into, &why);
            if (v < 0) {
                plan_log("ERROR: item " + e.key + ": effect " + std::to_string(n) + " (" + TYPES[(int)x.type] +
                         ") not applied: its target " + x.into + " cannot be bound: " + unprefixed(why));
                psx_mod_counter_add("content.item.effect_failed", 1);
                break;
            }
            content_slot_ref((uint8_t)v, 1);  /* the pending EVOLUTION_TARGET, until the next sweep counts it */
            psx_mod_write_half(EVOLUTION_TARGET, (uint16_t)v);
            psx_mod_write_byte(HAS_USED_EVOITEM, 1);
            g.call(REMOVE_TAMER_ITEM, {});
            g.call(CLOSE_INVENTORY_BOXES, {});
            g.call(TAMER_SET_STATE, {6});
            g.call(PARTNER_SET_STATE, {0xD});
            evolved = true;
            break;
        }
        case EffectType::SetVar: {
            /* the pack's own variable: the overriding pack's when another pack's override set the effect list */
            const auto ov = e.overrides.find("effect");
            const std::string& var_pack = ov != e.overrides.end() ? ov->second.pack : e.pack;
            int32_t v = 0;
            content_var_get(var_pack, x.var, &v);  /* unset: 0 */
            if (x.has_add)
                v = (int32_t)std::clamp<int64_t>((int64_t)v + x.value, INT32_MIN, INT32_MAX);
            else
                v = x.value;
            std::string why;
            if (!content_var_set(var_pack, x.var, v, &why)) {
                plan_log("item " + e.key + ": effect " + std::to_string(n) + " (" + TYPES[(int)x.type] +
                         ") not applied: " + why);
                psx_mod_counter_add("content.item.effect_failed", 1);
            }
            break;
        }
        case EffectType::Teach:  /* the refusal let it through; a second teach of the move in one item does not teach */
            if (battle) break;
            if (dw_move_teach(x.move.c_str()) == DW_TEACH_TAUGHT) {
                plan_log("taught " + x.move + " (item " + e.key + ")");
                break;
            }
            plan_log("item " + e.key + ": effect " + std::to_string(n) + " (" + TYPES[(int)x.type] + ") not applied: " +
                     teach_why(x));
            psx_mod_counter_add("content.item.effect_failed", 1);
            break;
        }
    }
    if (fed && !evolved) hunger(g, partner);
}

/* The stock description block (content_items.h): row id holds stock item id's overridden description. 0: none. */
uint32_t g_desc;

/* Every [override."stock:item/<name>"] field the loader accepted, over the stock row just copied (fill_item's layout;
 * sort is the real index, food 2). A description goes into g_desc's row id, and ITEM_DESCS[id] points at it. icon and
 * effect are not applied (a stock item keeps its own icon and handler: dw_content.cpp's report says so). */
void stock_overrides() {
    if (g_desc) clear(g_desc, CONTENT_N_ITEM_STOCK * CONTENT_STRIDE_ITEM_DESC_TEXT);
    if (!g_reg) return;
    static const std::string pre = "stock:item/";
    const auto& names = g_reg->stock.items;
    for (const auto& [key, e] : g_reg->entries) {
        if (e.pack != "stock" || e.overrides.empty() || key.compare(0, pre.size(), pre)) continue;
        const auto it = std::find(names.begin(), names.end(), key.substr(pre.size()));
        const uint32_t id = (uint32_t)(it - names.begin());
        if (it == names.end() || id >= CONTENT_N_ITEM_STOCK) continue;  /* the report refuses it: no catalog row */
        const uint32_t para = A + CONTENT_OFF_ITEM_PARA + id * CONTENT_STRIDE_ITEM_PARA;
        for (const auto& [f, ov] : e.overrides) {
            try {
                const ContentValue& v = ov.value;
                if (f == "name" || f == "description") {
                    const bool name = f == "name";
                    uint8_t b[CONTENT_STRIDE_ITEM_DESC_TEXT] = {0};
                    ContentError err;
                    if (content_text_to_game(v.as_string().str.c_str(), b, name ? 20 : sizeof b, &err) < 0) {
                        plan_log("ERROR: " + key + " " + f + " not applied: " + err.message);
                        continue;
                    }
                    if (name) {
                        for (uint32_t i = 0; i < 20; ++i) psx_mod_write_byte(para + i, b[i]);
                    } else if (g_desc) {
                        const uint32_t text = g_desc + id * CONTENT_STRIDE_ITEM_DESC_TEXT;
                        for (uint32_t i = 0; i < sizeof b; ++i) psx_mod_write_byte(text + i, b[i]);
                        psx_mod_write_word(A + CONTENT_OFF_ITEM_DESCS + id * 4, text);
                    } else {
                        plan_log("ERROR: " + key + " description not applied: no stock description block");
                    }
                } else if (f == "price") {
                    psx_mod_write_word(para + 0x14, (uint32_t)v.as_integer());
                } else if (f == "merit_price") {
                    psx_mod_write_half(para + 0x18, (uint16_t)v.as_integer());
                } else if (f == "sort") {
                    const int s = sort_index(v.as_string().str);
                    if (s >= 0) psx_mod_write_half(para + 0x1A, (uint16_t)s);
                } else if (f == "use") {
                    psx_mod_write_byte(para + GATE, gate_of(v.as_string().str));
                } else if (f == "droppable") {
                    psx_mod_write_byte(para + 0x1D, v.as_boolean() ? 1 : 0);
                }
            } catch (const std::exception& ex) {
                plan_log("ERROR: " + key + " " + f + " not applied: " + ex.what());
            }
        }
    }
}

void content_items_fill() {
#define STOCK_ROWS(T) copy(A + CONTENT_OFF_##T, CONTENT_SRC_##T, CONTENT_N_ITEM_STOCK * CONTENT_STRIDE_##T)
    STOCK_ROWS(ITEM_PARA);
    STOCK_ROWS(ITEM_DESCS);
    STOCK_ROWS(ITEM_CLUT);
    STOCK_ROWS(ITEM_FUNCTIONS);
#undef STOCK_ROWS
    stock_overrides();
    for (uint32_t id = 0; id < CONTENT_N_ITEM_STOCK; ++id)
        g_stock_price[id] = (int32_t)psx_mod_read_word(A + CONTENT_OFF_ITEM_PARA + id * CONTENT_STRIDE_ITEM_PARA + 0x14);
    g_stock_priced = true;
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
    if (g_ready) {  /* a value the guest still names (a savestate of another pack set) stays reserved, never rebound to
                       another item: the next save strips it with its ERROR. ponytail: reserved until the next fill */
        g_held.assign(256, false);
        scan_items([](uint32_t v, const char*, bool) { if (v < 256) g_held[v] = true; });
        slot_reset(g_items, g_held);
    }
}

void content_items_activate(const StockCatalog*, const ContentRegistry* reg) {
    g_ready = false;
    g_entries.clear();
    g_items.entries.clear();
    g_used_logged.clear();
    g_refuse_logged.clear();
    g_reg = reg;
    g_icons.clear();
    g_icon_logged.clear();
    if (!reg) return;
    for (const auto& [key, e] : reg->entries)
        if (e.type && !std::strcmp(e.type->type, "item") && e.pack != "stock") g_entries.push_back(&e);
    g_items = {"item", A + CONTENT_OFF_ITEM_SLOT_TABLE, CONTENT_N_ITEM_STOCK, CONTENT_N_ITEM_SLOTS, g_entries,
               fill_item, scan_items};
    g_ready = true;
}

void content_items_map_loaded() {
    g_refuse_logged.clear();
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

constexpr uint32_t P_BAG = 0x40C;  /* the payload's inventory (docs/GAME.md 9.1) */

std::vector<std::string> content_items_strip(uint32_t payload, std::vector<std::string>* errors) {
    std::vector<std::string> out;
    const uint32_t bag = payload + P_BAG;
    for (uint32_t i = 0; i < 30; ++i) {  /* every slot, past the size too: the card must never hold one */
        const uint8_t v = psx_mod_read_byte(bag + i);
        if (v < CONTENT_N_ITEM_STOCK || v == 0xFF) continue;
        const uint32_t n = std::min<uint32_t>(psx_mod_read_byte(bag + 30 + i), 99);
        psx_mod_write_byte(bag + i, 0xFF);
        psx_mod_write_byte(bag + 30 + i, 0);
        psx_mod_write_byte(bag + 60 + i, 0xFF);
        const ContentEntry* e = content_items_entry(v);
        if (!e) {
            const std::string m = "bag slot " + std::to_string(i) + " holds item value " + std::to_string(v) +
                                  ", which nothing binds: the card holds an empty slot there and the record nothing";
            plan_log("ERROR: " + m);
            if (errors) errors->push_back(m);
            psx_mod_counter_add("content.save.item_unbound", 1);
            continue;
        }
        if (n) out.push_back(std::to_string(i) + " " + e->key + " " + std::to_string(n));
    }
    return out;
}

bool content_items_restore(uint32_t payload, const std::string& line, std::string* why, std::string* left) {
    std::istringstream in(line);
    int slot = -1;
    uint32_t n = 0;
    std::string key;
    in >> slot >> key >> n;  /* content_record_parse validated the line */
    if (left) *left = line;
    if (!content_items_known(key)) return *why = "no such pack item in this session", false;
    const int v = content_items_bind(key, why);
    if (v < 0) return *why = "it cannot be given a slot: " + *why, false;
    uint32_t added = 0;
    const int at = bag_put(payload + P_BAG, (uint8_t)v, n, slot, &added);
    if (at == -2) return *why = "the bag's stack of it holds 99", false;
    if (at < 0) return *why = "the bag has no free slot", false;
    if (added == n) {
        if (left) left->clear();
        return true;
    }
    if (left) *left = std::to_string(slot) + " " + key + " " + std::to_string(n - added);
    return *why = "its stack in bag slot " + std::to_string(at) + " took " + std::to_string(added) + " (99 at most)",
           false;
}

void content_items_icons_activate() {
    g_desc = psx_mod_alloc_guest_memory(CONTENT_N_ITEM_STOCK * CONTENT_STRIDE_ITEM_DESC_TEXT, 16);
    if (!g_desc) plan_log("no stock description block: an overridden stock item description is not applied");
    g_block = psx_mod_alloc_gpu_dma_memory(BLOCK, 32);
    if (!g_block) plan_log("no GPU packet block: pack item icons are not drawn");
    std::vector<uint8_t> tim(0x4400);
    uint32_t size = 0;
    ContentTim t;
    g_stock_ok = psx_mod_read_disc_file("\\ETCDAT\\ITEM.TIM",tim.data(), (uint32_t)tim.size(), &size) &&
                 (tim.resize(size), content_tim4(tim, &t)) && t.clut_x == CLUT_X && t.clut_y == 488 &&
                 t.clut_rows > CLUT_Y - 488 && t.width == 256 && t.height == 128;
    if (!g_stock_ok) return plan_log("ITEM.TIM unreadable: pack item icons are not drawn");
    std::memcpy(g_stock_words, &tim[20 + 32 * (CLUT_Y - 488)], 32);
    for (uint32_t y = 0; y < 16; ++y)
        std::memcpy(g_stock_words + 32 + 8 * y, &tim[t.image + (CELL_Y + y) * 128 + (CELL_X - 320) * 2], 8);
}

#ifdef DW_TEST_HOOKS
std::string content_items_give(const std::string& key, int count) {
    if (count < 1 || count > 99) return " refused: the count must be 1-99";
    std::string why;
    const int v = content_items_bind(key, &why);
    if (v < 0) return " refused: " + why;
    uint32_t added = 0;
    const int i = bag_put(INVENTORY, (uint8_t)v, (uint32_t)count, -1, &added);
    if (i == -2) return " refused: the bag's stack of it holds 99";
    if (i < 0) return " refused: the bag has no free slot";
    return " -> " + std::to_string(v) + " in bag slot " + std::to_string(i) + ", " +
           std::to_string(psx_mod_read_byte(INVENTORY + 30 + (uint32_t)i));
}

std::string content_shop_open_text() {
    std::string out = "pstat " + std::to_string(SHOP_PSTAT) + " " + std::to_string(pstat_now(SHOP_PSTAT));
    MapShop s;
    std::string screen;
    if (g_ready && g_reg && open_pack_shop(&s, &screen)) {
        out += " shop " + s.name + " of " + screen;
        for (const auto& g : s.goods) {
            const int v = good_now(g.first);
            out += "\n" + g.first + " value " + std::to_string(v) + " price " +
                   (v < 0 ? std::string("-") : std::to_string((int32_t)psx_mod_read_word(price_word(v)))) + " own " +
                   std::to_string(source_price(v));
        }
    }
    return out + "\n";
}

std::string content_items_icon_test(const std::string& what) {
    const uint8_t* p = g_stock_ok ? g_stock_words : nullptr;
    if (what != "stock") {
        std::string why;
        const int v = content_items_bind(what, &why);
        if (v < 0) return " refused: " + why;
        p = icon_of((uint8_t)v);
    }
    if (!p) return " refused: no icon";
    uint16_t px[64], clut[16];
    for (uint32_t i = 0; i < 64; ++i) px[i] = (uint16_t)(p[32 + 2 * i] | p[33 + 2 * i] << 8);
    for (uint32_t i = 0; i < 16; ++i) clut[i] = (uint16_t)(p[2 * i] | p[2 * i + 1] << 8);
    psx_mod_vram_write(CELL_X, CELL_Y, 4, 16, px);
    psx_mod_vram_write(CLUT_X, CLUT_Y, 16, 1, clut);
    return " -> loaded";
}
#endif

PSX_MOD_CONSTRUCTOR(content_items_register) {
    /* Each function's first four words on the stock disc (both in the executable). */
    static const uint32_t g_use[] = {0x3C018015u, 0x27BDFFE0u, 0x842257F4u, 0x00000000u};
    static const uint32_t g_keeper[] = {0x8F82948Cu, 0x3C018014u, 0x24440054u, 0x8F82943Cu};
    psx_mod_register_function_override("dw.content:item_use", CONTENT_ITEM_HANDLER, ov_item_use, g_use, 4, 0);
    psx_mod_register_function_override("dw.content:item_keeper", FN_ITEM_KEEPER_FILL, ov_item_keeper, g_keeper, 4,
                                       FO_CREDIT_SELF);
    static const uint32_t g_refuse[] = {0x27BDFFD8u, 0xAFBF0024u, 0x3C018014u, 0xAFB40020u};
    psx_mod_register_function_override("dw.content:item_refuse", FN_REFUSE_ITEM, ov_item_refuse, g_refuse, 4,
                                       FO_CREDIT_SELF);
    static const uint32_t g_buy[] = {0x27BDFFD0u, 0xAFBF002Cu, 0xAFB60028u, 0xAFB50024u};
    static const uint32_t g_merit[] = {0x8F859440u, 0x3C018014u, 0x9026D4CEu, 0x8CA40000u};
    psx_mod_register_function_override("dw.content:shop_buy", FN_SHOP_BUY_FILL, ov_shop_buy, g_buy, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:shop_merit", FN_SHOP_MERIT_FILL, ov_shop_merit, g_merit, 4,
                                       FO_CREDIT_SELF);
    static const uint32_t g_pickup[] = {0x27BDFFE8u, 0x00804821u, 0x3C028014u, 0xAFBF0014u};
    psx_mod_register_function_override("dw.content:pickup_item", FN_PICKUP_ITEM, ov_pickup_item, g_pickup, 4,
                                       FO_CREDIT_SELF);
    static const uint32_t g_icon[] = {0x27BDFFD8u, 0xAFBF0020u, 0xAFB1001Cu, 0xAFB00018u};
    static const uint32_t g_draw_ot[] = {0x27BDFFE8u, 0xAFBF0010u, 0x8C840010u, 0x0C0252B3u};
    psx_mod_register_function_override("dw.content:item_icon", FN_SET_ITEM_TEXTURE, ov_item_icon, g_icon, 4, 0);
    psx_mod_register_function_override("dw.content:item_icon_ot", FN_GS_DRAW_OT, ov_draw_ot, g_draw_ot, 4,
                                       FO_CREDIT_SELF);
}
