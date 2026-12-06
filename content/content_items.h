/* The four item tables at 255 rows (docs/INTERNALS.md 3.6; Part 7). ITEM_PARA, ITEM_DESCS, ITEM_CLUT_DATA and
 * ITEM_FUNCTIONS live in the arena, where dw.core's retargets send every site (tools/gen_content_core.py): rows 0-127
 * are the stock rows, rows 128-254 the pack items' slots. EVOLUTION_ITEM_TARGET stays stock. Emulation thread only,
 * but for content_items_activate (the main thread, at activation).
 *
 * Pack items take rotating slots (content_slots.h): a second SlotTable, "item", over values 128-254, bound when the
 * game needs one (the give verb, a save's restore, a Digimon's drop_item at its fill) and freed at the map-load sweep
 * once nothing names it. The places that name an item are the bag, the item in hand, dropped items, chests, the shop
 * and Item Keeper menus (docs/GAME.md 17.6) and the dropItem of every stock Digimon row and of each bound Digimon
 * slot's row (so a stock override's pack drop pins its value for the session). Overrides keep a pack item out of stock
 * paths that would misuse it: handleDoubleFloppy, every slot row's handler, claims every call with an id >= 128 and
 * runs its effects (content_effects_run);
 * itemKeeperFillItemList's wrap takes the move flag off every bag entry >= 128, so the Item Keeper cannot write one into
 * his 128 counters; partnerWillRefuseItem's wrap adds the pack refusal rule (content_items_refuse). */
#pragma once
#include "content_registry.h"
#include "content_stock.h"

#include <cstdint>
#include <string>
#include <vector>

/* Every slot row's handler: handleDoubleFloppy, which holds no core word (a declining override claims ids >= 128). */
#define CONTENT_ITEM_HANDLER 0x800C4950u

/* fill()'s part (dw_content.cpp; its zero loop stops at REGISTRY_HASH, so these blocks are cleared only here): rows
 * 0-127 copied from the stock tables in guest RAM, then each stock item override written over them (name, description,
 * price, merit_price, use, droppable, sort; a description into the stock description block's row, which ITEM_DESCS
 * then points at; the block cleared first); every row 128-254 an empty item that no menu offers to use (a zero
 * ITEM_PARA row with gate 0xFF), its description its own empty ITEM_DESC_TEXT row (never 0), CLUT 0 and the handler;
 * the text rows and ITEM_SLOT_TABLE cleared, and the item slot table reset (nothing bound) when it is active. */
void content_items_fill();

/* At activation (dw_content.cpp): the pack items in key order are the item table's entries. nullptr: inert (no table,
 * every bind refused). The entries point into reg, so this is called with nullptr before reg changes. */
void content_items_activate(const StockCatalog* stock, const ContentRegistry* reg);

/* At every map load (dw_content.cpp's ov_map_loaded): the item table's sweep, its lines to the plan log. */
void content_items_map_loaded();

/* At activation (dw_content.cpp, once the arena is allocated): the stock description block (128 rows of 48 B, row =
 * stock id, psx_mod_alloc_guest_memory right after the arena), the GPU packet block pack item icons draw through
 * (psx_mod_alloc_gpu_dma_memory), both every session, so savestates of sessions with and without packs have one
 * layout, and
 * ITEM.TIM's words of the borrowed cell and CLUT row (psx_mod_read_disc_file), which each icon's restore uploads.
 *
 * Pack item icons (docs/GAME.md 17.2): VRAM has no free cell, so each draw borrows Giga Hand's (item 125) cell and
 * CLUT row for the length of its one primitive. An override on setItemTexture names the borrowed cell for an id
 * 128-254 and records the prim; one on GsDrawOt splices each recorded prim, before the ordering table goes to the GPU,
 * into three nodes: upload the icon, draw, upload the stock words back. An unbound value, a file that broke since
 * loading, or an icon past 64 in a frame is not drawn (a transparent cell), logged once; so is one with no packet block
 * or past 256 recorded prims in a frame (its tag length zeroed in setItemTexture). */
void content_items_icons_activate();

/* A pack item's effects (content_effects.h) on the partner, in file order, from handleDoubleFloppy's override (the
 * emulation thread, guest calls through cpu). battle: GAME_STATE 1, where stat, food and evolve do nothing. A failed
 * effect (a set_var refused) logs "item <key>: effect <n> (<type>) not applied: <why>", counts
 * content.item.effect_failed and the rest still run. */
struct CPUState;
void content_effects_run(struct CPUState* cpu, const ContentEntry& e, bool battle);

/* The pack rule of the partnerWillRefuseItem wrap (dw.content:item_refuse) for pack value v, which the stock test
 * accepted: true refuses it (the item stays in the bag), with *why for the "refused <key>: <why>" line the wrap logs
 * once a key a map. Refused: a food with refuse_when_full while the hungry bit (PARTNER_PARA.condition & 4) is clear;
 * an evolve whose `from` lacks the partner's key, or with no `from` a target not one level above the partner (the
 * DIGIMON_DATA level bytes; an unbound pack target's registry level), or a target that is the partner, or one that
 * cannot be bound (an ERROR naming the item and the target). Only an accepted evolve target is bound, here, so the
 * handler's bind right after gives the same value. An unbound value is never refused. */
bool content_items_refuse(uint8_t v, std::string* why);

/* The stock shops (docs/CONTENT.md's shop keys; recon acquire-recon.md 1.5): the key of the shop a buy list opens on
 * map row `row` (CURRENT_SCREEN_ID) with pstat 24 = pstat24 (ROOM07's stall; -1 unknown), or "" for none: row 131
 * stock:shop/market_manager, rows 180-203 betamon, 216 item_shop, 217 the stall by pstat 24 0-3 (secret_numemon,
 * secret_mojyamon, secret_mamemon, secret_devimon). Any other row (the developer menu's shop on 204 and 218) has none.
 * Test builds print it for the live row and pstat 24 with `content shop key` ("none" for "").
 *
 * Two call-original wraps list pack items: dw.content:shop_buy on shopFillBuyItemList appends, after the stock rows,
 * every pack item whose sold_at names the open shop's key, and dw.content:shop_merit on shopFillMeritItemList every pack
 * item with a merit_price; in key order, each bound as it is listed, flagged by the stock rule (a merit row 0 also when
 * a stack of it holds 99), at most 128 rows. A bind that fails skips its row with "shop <key>: <item> not listed:
 * <why>" ("merit shop: ..."); an unbought listed value is freed at the next sweep, a bought stack is a bag reference. */
std::string content_shop_key(uint16_t row, int pstat24);
/* The open shop's key read from the live game (CURRENT_SCREEN_ID and pstat 24 of the ScriptState): what the shop wraps
 * use, and the test builds' `content shop key` verb. */
std::string content_shop_key_now();

/* ScriptState* (0x80134FB8) and where its pstats start (smth[212], cards[33], triggers[100]: include/dw/script.h:158-164). */
constexpr uint32_t SCRIPT_STATE_PTR = 0x80134FB8u, PSTATS = 212 + 33 + 100;

/* Shops on pack screens (docs/CONTENT.md, "Shops on pack screens"): with SHOP_PSTAT k + 1 on a pool row, the
 * shop_buy wrap lists that screen's k-th [[shop]]'s goods instead of the stock rows, binding each pack good, and sets
 * each listed value's arena price word to the good's price (no pack rows by sold_at there: a pool row has no shop
 * key). content_shops_restore, unless the Buy pane of a shop SHOP_PSTAT names is up (dw.content's VBlank and save-state
 * load), writes every goods value's price word on the screen on view back from the price the registry writes it from
 * (a bound pack item's `price`, a stock override's, the stock table the fill copies), never the arena word, and binds
 * nothing; a word already right is left alone. So Sell, reached only through the Buy/Sell/Quit choice, pays half the
 * item's own price; Buy fills (and prices) its list again. always (the map-load sweep): every stock row and every bound
 * pack value, whatever SHOP_PSTAT holds, so a shop left by a warp keeps no price. */
void content_shops_restore(bool always = false);

/* A pack item key bound to a slot: its value 128-254, or -1 with *why. */
int content_items_bind(const std::string& key, std::string* why);
/* The pack item value v holds now, or nullptr. */
const ContentEntry* content_items_entry(uint8_t v);
/* key is a pack item of this session. */
bool content_items_known(const std::string& key);

/* A save's payload (docs/GAME.md 9.1; its bag at +0x40C, INVENTORY's layout) as the card will hold it, at
 * content_save_remap: every bag stack of a value 128-254 becomes an empty slot as removeItem leaves one (type 0xFF,
 * amount 0, name 0xFF), so a stock game never reads a pack item. Returns each stack's record line, "<bag slot> <key>
 * <count>" (a stack of 0, as the pickup's room test leaves one, has none; a count over 99 is 99). A value nothing binds
 * is stripped too, with an ERROR (plan log, and into *errors when given) and no line. */
std::vector<std::string> content_items_strip(uint32_t payload, std::vector<std::string>* errors = nullptr);
/* A record line back into a payload's bag at loadSavegame, before the game copies it (content_load_restore): the key
 * bound, then onto the bag's stack of that value if there is one (to at most 99: giveItem keeps one stack a type and
 * removeItem empties every match), else into the line's slot when it is free, else the first free slot below the
 * bag's size, with the first name cell no slot uses. True when all of it went in; false with *why (an unknown key, a
 * bind refused, no room) and *left the line still to keep: the whole line, or what a capped stack did not take. */
bool content_items_restore(uint32_t payload, const std::string& line, std::string* why, std::string* left = nullptr);

#ifdef DW_TEST_HOOKS
/* `content item give <key> <count>` (test builds), made at the VBlank: key bound, then the bag written by giveItem's
 * rule (src/main/item.c:2562-2614): an existing stack of the value grows to at most 99; else the first free slot below
 * the bag's size takes it with the first name cell no slot uses. count 1-99. Returns the log line's tail:
 * " -> <value> in bag slot <slot>, <amount>" or " refused: <why>" (the bind failed, a full stack, no free slot). */
std::string content_items_give(const std::string& key, int count);
/* `content item icon <key|stock>` (test builds), made at the VBlank: VRAM's borrowed cell and CLUT row written with
 * the (bound) pack item's icon, or ITEM.TIM's words, and left there, so a stock Giga Hand draws them (verify_items.py
 * icon's field reference). Returns " -> loaded" or " refused: <why>". */
std::string content_items_icon_test(const std::string& what);
/* `content shop open` (test builds): "pstat 46 <n>", and with a pack shop open " shop <name> of <screen key>" and a line
 * a good: "<key> value <v> price <the arena word> own <the registry's source price>". */
std::string content_shop_open_text();
#endif
