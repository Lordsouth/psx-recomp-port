/* dw_moves.cpp -- the Tech screen paged, its move list, and the learned moves past the card's 64 bits (Part 2:
 * docs/superpowers/specs/2026-11-24-chart-and-move-pages-design.md section 4; docs/GAME.md 16.3; docs/INTERNALS.md
 * 3.6, "The move pages").
 *
 * WHAT THIS IS. Function overrides under dw.content (always on with dw.core, never under 1.5) for the Tech screen's
 * tickDigimonMenu, getEquippedSlot, equipMove, renderDigimonMovesSelected and renderDigimonMoveBox and for hasMove and
 * learnMove (src/main/game_menu.c:1705, :2260, :2298, :3060, :3183; src/main/utils2.c:311-331). Each draws through
 * the game's own 2D routines, called as guest functions. Each declines when dw.content is inert this session, and
 * wherever the stock body is already right, so the stock body runs there as it is:
 *   - hasMove and learnMove take only the ids past 63 (the arena's set below); every other id, 0-63 with learnMove's
 *     paired bits (0x2C/0x30, 0x37/0x39) and anything stock does with a stray id, is the stock body's.
 *   - tickDigimonMenu takes the screen only when there is a page 2; getEquippedSlot and renderDigimonMovesSelected
 *     only on pages 2+ or the page label.
 *   - equipMove and renderDigimonMoveBox read the partner's move list, a DIGIMON_DATA row, so they take every call
 *     (dw.core leaves their bodies unpatched: gen_content_core.py EXCLUDE): page 1 repeats the stock body's calls in
 *     stock order over the arena's row, so with no packs and the roster off the frames are the stock ones
 *     (tools/verify_moves.py parity).
 *   - drawDigimonMovesText and renderDigimonMovesView (:4048, :2752) are wraps: a partner with a [finisher] table
 *     has its own finisher's name and numbers lent for the call (Part 3 Phase B), and a pack move equipped at rest
 *     its numbers and name (Part 9 Phase A; moves_scope below); any other call declines.
 *
 * THE MOVE LIST (dw_moves.h). The stock techniques 0x00-0x39 by key (the registry's stock catalog), then the moves
 * a later part adds, from index 64 (DW_MOVE_FIRST_EXTRA): 0x3A-0x3F hold no move, so learnedMoves' bits 58-63 stay
 * what the card says and never name a pack's move. The packs' moves (content_moves.h) are added there in key order;
 * with none there is one page.
 *
 * PACK MOVES ON PAGES 2+ (Part 9 Phase A, spec section 3-4; dw_moves.h says what is recorded): equipMove equips a
 * learned one the partner can learn into the first slot free across both pages, recording it in the arena's
 * MOVE_EQUIP with the slot's byte left 0xFF; getEquippedSlot answers its slot, so X unequips it; page 1's equip skips
 * a slot it holds; the grid's Cancel counts it. The Techset line gets its name drawn into the text area (equipMove,
 * drawDigimonMovesText's wrap) and its numbers through a lend for renderDigimonMovesView's call (ov_moves_view); the
 * TECH DATA panel on pages 2+ is renderDigimonMovesSelected's override, which draws the move's numbers itself.
 *
 * THE PAGES (GAME.md 16.3, 1.5's second Tech page): page 1 is the stock grid. Pages 2+ exist only when the list holds
 * a move past 0x39: the same 8x7 grid, a move on the row of its element (its icon), filling that row's columns in list
 * order, eight to a page row, more on the next page. With a page 2 a "PAGE n" label sits under the "Techs" heading:
 * Left from column 1 selects it (the cursor parks at 1.5's (-71, 166), off the grid, where the stock view draws its
 * frame off screen, and the row it came from is kept), Right goes back to that row, X turns forward and wraps. The
 * label's text is the 5x7 set written in code (dw_guest.h; no game data), drawn with renderString in the heading's
 * yellow, blinking white while selected. A move on pages 2+ draws its element's icon when learned and the stock grey
 * box while it has no battle data or the partner cannot learn it; equipping one is then refused with the stock
 * refusal sound. The page returns
 * to 1 where drawDigimonMovesText puts the cursor back at (0, 0).
 *
 * LEARNED MOVES. Bits 0-63 stay in learnedMoves[2] (PARTNER_ENTITY + 0x58), saved on the card as stock saves them.
 * A move past 63 is a bit of the arena's LEARNED_EXTRA (gen_content_core.py): bit i is index 64 + i, one bit for every
 * entry a launch can load. A save writes the set's keys into its content-record entry (moves_learned, one string per
 * pack: content_saves.cpp), a load sets them again, and a key this session cannot set is kept by the record. The set
 * is cleared at the fill and at every load or new game; savestates, rewind and netplay carry it, and the page.
 *
 * Who else reads learnedMoves (docs/INTERNALS.md 3.6 has the table): the evolution tech count (Ruling M4) adds the
 * popcount of LEARNED_EXTRA to the bits 0-63: getNumMasteredMoves is wrapped here and dw_evolution.c's native choosers
 * call dw_moves_extra_count. loadSavegame/writeSavegame copy the 16 bytes; unlearnMove (dw.vanilla.qol's tech-wipe fix
 * patches it) is only ever given an id below 0x3A. Those two are not changed.
 *
 * CYCLES. The screen's guest calls charge their own; its override bodies are credited as free (FO_CREDIT_SELF), as
 * the chart's are. hasMove and learnMove on an id past 63 are charged their stock bodies' straight-line length. */
#include "dw_moves.h"

#include "content/content_assets.h"
#include "content/content_finisher.h"
#include "content/content_move_lend.h"
#include "content/content_moves.h"
#include "content/content_registry.h"
#include "content/content_saves.h"
#include "content/content_slots.h"
#include "content/content_text.h"
#include "content/dw_content_layout.inc"
#include "dw_guest.h"

#include <algorithm>
#include <atomic>
#include <climits>
#include <cstdio>
#include <cstring>
#include <map>
#include <mutex>
#include <set>
#include <sstream>
#include <string>
#include <vector>

const ContentRegistry* dw_content_registry();  /* dw_content.cpp: null while dw.content is inert */

/* The replaced functions (#defines: gen_content_core.hooked_functions reads them). */
#define FN_TECH_TICK 0x800B8F54u      /* tickDigimonMenu */
#define FN_TECH_SLOT 0x800BA4D4u      /* getEquippedSlot */
#define FN_TECH_EQUIP 0x800BA654u     /* equipMove */
#define FN_TECH_SELECTED 0x800BF4FCu  /* renderDigimonMovesSelected */
#define FN_TECH_BOX 0x800BFCB4u       /* renderDigimonMoveBox */
#define FN_HAS_MOVE 0x800E5EB4u       /* hasMove */
#define FN_LEARN_MOVE 0x800E5F14u     /* learnMove */
#define FN_MOVES_TEXT 0x800BF20Cu     /* drawDigimonMovesText (wrapped) */
#define FN_MOVES_VIEW 0x800BC2E0u     /* renderDigimonMovesView (wrapped) */
#define FN_BATTLE_LEARNING 0x800ED3B4u /* battleMoveLearning */
#define FN_MASTERED 0x800E3510u       /* getNumMasteredMoves (wrapped) */
#define FN_REGISTER 0x801135F4u       /* registerBattleData (wrapped) */
#define BATTLE_REGISTRATION_SLOT 0x80135060u  /* i32: the Save Machine's chosen registration */

namespace {
/* ---- the game (USA executable; decomp config/us/symbols.txt) ------------------------------------------------- */
constexpr uint32_t RENDER_SEPARATORS = 0x800B8360u, RENDER_BOX = 0x800BE85Cu, TECH_FROM_ANIM = 0x800E6000u,
                   HAS_MOVE_SCRIPT = 0x80106D1Cu /* _hasMove: the script's call of hasMove */,
                   CLEAR_TEXT = 0x8010CBC4u, DRAW_STRING = 0x8010CF24u;
constexpr uint32_t TRI = 0x80134D30u, MENU = 0x80134D34u, SUB = 0x80134D35u, TAB = 0x80134D36u,
                   MOVE_Y = 0x80134D38u, MOVE_X = 0x80134D3Au, CHANGED = 0x80134EECu, PLAYTIME = 0x80134F00u,
                   EQUIPPED = 0x80134234u, ENTITY_TABLE = 0x8012F344u, MOVE_DATA = 0x8012623Cu,
                   MOVE_NAMES = 0x80126054u, INFO_LINES_LEFT = 0x80124064u, INFO_LINES_RIGHT = 0x80124118u,
                   TAMER_ON_SCREEN = 0x801557A1u, PARTNER_ON_SCREEN = 0x801557DDu,
                   RENDER_NUMBER = 0x800E5444u, ORIGINAL_TYPE = 0x800D9A3Cu /* getOriginalType */;
constexpr uint32_t PARTNER = 0x801557A8u, BASE_MOVES = PARTNER + 0x44u, LEARNED = PARTNER + 0x58u;
constexpr int CONFIRM = 0x40, CANCEL = 0x10, SQUARE = 0x80;
constexpr uint32_t LEFT = 0x8000, RIGHT = 0x2000, UP = 0x1000, DOWN = 0x4000;
constexpr int GRID_X = 0x73, GRID_Y = 0x6F;  /* column 1, row 1 of MOVE_SELECT_BOX */
constexpr int LABEL_X = -71, LABEL_Y = 166;  /* the page label's cursor (GAME.md 16.3, 1.5's) */
constexpr int LABEL_U = 192, LABEL_V = 176, LABEL_W = 48, LABEL_H = 8;  /* its text in the text area, the chart's spot */
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t DDATA = A + CONTENT_OFF_DIGIMON_DATA, EXTRA = A + CONTENT_OFF_LEARNED_EXTRA;
constexpr uint32_t ST_PAGE = A + CONTENT_OFF_MOVE_STATE, ST_ROW = ST_PAGE + 2;  /* u16 page, i16 the row left */
constexpr uint32_t EQUIP = A + CONTENT_OFF_MOVE_EQUIP;  /* three {u16 move index, 0 none; u8 species; u8 pad}; bytes
                                                         * 12-15 are content_saves.cpp's (KEPT_EQUIP: the last load's
                                                         * kept lines and fill), never written here */
constexpr uint32_t LEND = A + CONTENT_OFF_MOVE_LEND;    /* row 0 {u8 count}; rows 1-16 {.., fighter +6, equip slot +7} */
constexpr uint32_t EXTRA_BITS = CONTENT_ROWS_LEARNED_EXTRA * 8;
static_assert(EXTRA_BITS >= (uint32_t)CONTENT_LAUNCH_MAX_PACKS * CONTENT_PACK_MAX_FOLDERS,
              "a learned bit for every entry a launch can load");
static_assert((DW_MOVE_FIRST_EXTRA + EXTRA_BITS) / 56 + 2 <= 0xFFFF, "a page number fits MOVE_STATE's u16");
constexpr int32_t HAS_CYCLES = 16, LEARN_CYCLES = 24;  /* the stock bodies' straight-line lengths, roughly */

std::atomic<bool> g_off{false};  /* the oracle's switch: every override declines, so the stock bodies run */

bool ready() { return !g_off && dw_content_registry() != nullptr; }

/* ---- the move list ------------------------------------------------------------------------------------------- */
struct List {
    std::vector<std::string> keys, names;
    std::vector<DwMove> moves;           /* by index; a hole (0x3A-0x3F) has a null key */
    std::map<uint32_t, uint32_t> cell;   /* pages 2+: (page * 7 + row) * 8 + column -> index */
    std::vector<int> page;               /* by index: 0 for the stock grid's */
    std::vector<ContentMove> packs;      /* the pack moves, from DW_MOVE_FIRST_EXTRA (the test fakes follow them) */
    int pages = 1;
    uint64_t sig = ~0ull;
};
std::mutex g_list_mu;
List g_list;
#ifdef DW_TEST_HOOKS
std::vector<std::pair<std::string, std::string>> g_test_moves;  /* dw_move_add_test's fakes (key, name), by g_list_mu */
#endif

/* The stock grid's screen row of a technique (renderDigimonMoveBox's ranges), the element its icon is. 0x30 shares
 * 0x2C's cell on the battle row (game_menu.c:3216-3219: x 4, y 1). */
int stock_row(int id) {
    return id < 8 ? 0 : id < 0x10 ? 2 : id < 0x18 ? 4 : id < 0x20 ? 5 : id < 0x28 ? 3 : id <= 0x30 ? 1 : 6;
}

/* Built per activation (the registry is fixed until the next): the stock techniques, then the added moves past 63 laid
 * out on pages 2+. ponytail: rebuilt under a lock and read by reference; a rebuild only happens at an activation, when
 * no Tech screen is up. Under DW_TEST_HOOKS, dw_move_add_test also rebuilds it at a VBlank, so the debug thread's
 * `content moves` could read it mid-rebuild: test builds only; copy the list out under the lock if that ever bites. */
const List& list() {
    std::lock_guard<std::mutex> lock(g_list_mu);
    const ContentRegistry* reg = dw_content_registry();
    uint64_t sig = 0;
    for (uint32_t i = 0; i < 8; ++i) sig = sig << 8 | psx_mod_read_byte(A + CONTENT_OFF_REGISTRY_HASH + i);
#ifdef DW_TEST_HOOKS
    sig ^= (uint64_t)g_test_moves.size() * 0x9E3779B97F4A7C15ull;  /* a fake added: rebuild */
#endif
    if (!reg || sig == g_list.sig) return g_list;
    List l;
    l.sig = sig;
    for (uint32_t i = 0; i < DW_MOVE_STOCK; ++i) {
        l.names.push_back(i < reg->stock.moves.size() ? reg->stock.moves[i] : std::string());
        l.keys.push_back(l.names.back().empty() ? std::string() : "stock:move/" + l.names.back());
    }
    /* The pack moves from DW_MOVE_FIRST_EXTRA, in key order (the registry's map), icon = element. Every added move
     * must push its `icons` entry too: the loop below reads icons[i - DW_MOVE_FIRST_EXTRA] for every index past the
     * stock grid. The loader already checked each folder, so one that does not resolve here is skipped. */
    std::vector<uint16_t> icons;  /* from DW_MOVE_FIRST_EXTRA */
    for (const auto& [key, e] : reg->entries) {
        if (e.pack == "stock" || std::string(e.type->type) != "move" || l.packs.size() >= EXTRA_BITS) continue;
        const ContentFields f = content_fields(e);
        ContentMove mv;
        std::string field, why;
        const ContentValue* name = content_field(f, "name");
        if (!name || content_move_resolve(f, reg->stock, &mv, &field, &why, key) != 1) continue;
        l.keys.resize(std::max<size_t>(l.keys.size(), DW_MOVE_FIRST_EXTRA)), l.names.resize(l.keys.size());
        l.keys.push_back(key), l.names.push_back(name->as_string().str), icons.push_back(mv.element);
        l.packs.push_back(std::move(mv));
    }
#ifdef DW_TEST_HOOKS
    if (!g_test_moves.empty())
        l.keys.resize(std::max<size_t>(l.keys.size(), DW_MOVE_FIRST_EXTRA)), l.names.resize(l.keys.size());
    for (const auto& [key, name] : g_test_moves)
        l.keys.push_back(key), l.names.push_back(name), icons.push_back((uint16_t)(icons.size() % 7));
#endif
    l.moves.resize(l.keys.size());
    l.page.assign(l.keys.size(), 0);
    for (size_t i = 0; i < l.keys.size(); ++i)
        if (i < DW_MOVE_STOCK || i >= DW_MOVE_FIRST_EXTRA)
            l.moves[i] = {l.keys[i].c_str(), l.names[i].c_str(),
                          (uint16_t)(i < DW_MOVE_STOCK ? stock_row((int)i) : icons[i - DW_MOVE_FIRST_EXTRA]),
                          (uint8_t)(i < DW_MOVE_STOCK || i - DW_MOVE_FIRST_EXTRA < l.packs.size())};
    int used[7] = {0};
    for (uint32_t i = DW_MOVE_FIRST_EXTRA; i < l.moves.size(); ++i) {
        const int row = std::min<int>(l.moves[i].icon, 6), k = used[row]++;
        l.page[i] = 1 + k / 8;
        l.cell[((uint32_t)l.page[i] * 7 + (uint32_t)row) * 8 + (uint32_t)(k % 8)] = i;
        l.pages = std::max(l.pages, l.page[i] + 1);
    }
    g_list = std::move(l);
    for (size_t i = 0; i < g_list.moves.size(); ++i)  /* the strings moved with the list: point at its own */
        if (g_list.moves[i].key) g_list.moves[i].key = g_list.keys[i].c_str(), g_list.moves[i].name = g_list.names[i].c_str();
    return g_list;
}

int page_of(const List& l) {
    const int p = psx_mod_read_half(ST_PAGE);
    return p < l.pages ? p : 0;
}

bool on_label(const List& l) { return l.pages > 1 && rd16(MOVE_X) == LABEL_X && rd16(MOVE_Y) == LABEL_Y; }

/* The cursor's cell: column 0-7 and screen row 0-6 (only on the grid). */
int cursor_col() { return (rd16(MOVE_X) - GRID_X) / 0x12; }
int cursor_row() { return (rd16(MOVE_Y) - GRID_Y) / 0xF; }

/* The index of the move in a page-2+ cell, or -1. */
int move_at(const List& l, int page, int col, int row) {
    if (col < 0 || col > 7 || row < 0 || row > 6) return -1;
    const auto it = l.cell.find(((uint32_t)page * 7 + (uint32_t)row) * 8 + (uint32_t)col);
    return it == l.cell.end() ? -1 : (int)it->second;
}

bool extra_bit(uint32_t index) {
    const uint32_t i = index - DW_MOVE_FIRST_EXTRA;
    return psx_mod_read_byte(EXTRA + i / 8) >> (i & 7) & 1;
}

/* hasMove as stock answers it (0-63) or the arena's set (past 63). */
bool learned(uint32_t index) {
    if (index < DW_MOVE_FIRST_EXTRA) return psx_mod_read_word(LEARNED + index / 32 * 4) >> (index % 32) & 1;
    return index < DW_MOVE_FIRST_EXTRA + EXTRA_BITS && extra_bit(index);
}

void box(Guest& g, int x, int y, int w, int h, int r, int gr, int b, int flags, int z) {
    g.call(RENDER_BOX, {(int16_t)x, (int16_t)y, (int16_t)w, (int16_t)h, (uint8_t)r, (uint8_t)gr, (uint8_t)b,
                        (uint8_t)flags, z});
}

void count(const char* name) { psx_mod_counter_add(name, 1); }

/* ---- pack moves: the at-rest records, the learner rule ---------------------------------------------------------- */
const ContentMove* pack_of(const List& l, int index) {
    const size_t i = (size_t)index - DW_MOVE_FIRST_EXTRA;
    return index >= (int)DW_MOVE_FIRST_EXTRA && i < l.packs.size() ? &l.packs[i] : nullptr;
}

/* A fight's lend (MOVE_LEND, Task 4's) holds equip slot `slot` of fighter 0, the partner. */
bool lend_holds(int slot) {
    const uint32_t n = std::min<uint32_t>(psx_mod_read_byte(LEND), CONTENT_ROWS_MOVE_LEND - 1);
    for (uint32_t r = 1; r <= n; ++r)
        if (psx_mod_read_byte(LEND + r * 16 + 6) == 0 && psx_mod_read_byte(LEND + r * 16 + 7) == slot) return true;
    return false;
}

/* MOVE_EQUIP[slot]'s move index while the entry counts (Ruling M8, and the lend ruling), else 0. Reads only. */
int equip_live(const List& l, int slot) {
    const uint32_t e = EQUIP + 4u * (uint32_t)slot;
    const int index = psx_mod_read_half(e);
    if (!pack_of(l, index) || psx_mod_read_byte(e + 2) != (uint8_t)psx_mod_read_word(PARTNER)) return 0;
    return psx_mod_read_byte(BASE_MOVES + (uint32_t)slot) == 0xFF || lend_holds(slot) ? index : 0;
}

void equip_set(int slot, int index, int species) {
    const uint32_t e = EQUIP + 4u * (uint32_t)slot;
    if (psx_mod_read_word(e) != (uint32_t)(index | species << 16)) psx_mod_write_word(e, (uint32_t)(index | species << 16));
}

/* The learner rule for the partner now (its live row, the effect type `type`, its key when a pack Digimon; INT_MIN:
 * the type the rule derives, as a slot value's is). It can read an .efe file, so the answer is kept until the
 * partner, its row or the list changes. */
bool can_learn(const List& l, int index, int type) {
    const ContentMove* mv = pack_of(l, index);
    const ContentRegistry* reg = dw_content_registry();
    if (!mv || !reg) return false;
    const uint32_t t = psx_mod_read_word(PARTNER);
    uint8_t row[16];
    for (uint32_t i = 0; i < 16; ++i) row[i] = psx_mod_read_byte(DDATA + t * 0x34u + 35u + i);
    static std::map<std::string, bool> cache;  /* emulation thread only */
    static uint64_t sig = 0;
    if (sig != l.sig) cache.clear(), sig = l.sig;
    const std::string k = std::to_string(index) + " " + std::to_string(t) + " " + std::to_string(type) + " " +
                          std::string((const char*)row, 16);
    const auto it = cache.find(k);
    if (it != cache.end()) return it->second;
    const ContentEntry* e = t >= CONTENT_N_STOCK && t < CONTENT_N_ROWS ? content_slot_entry((uint8_t)t) : nullptr;
    return cache[k] = content_move_learnable(*reg, reg->stock, *mv, (int)t, row, type, e ? e->key.c_str() : nullptr,
                                             content_moves_kept((int)t));
}
/* The same with the guest's getOriginalType answer for the partner. */
bool can_learn(Guest& g, const List& l, int index) {
    return can_learn(l, index, (int)g.call(ORIGINAL_TYPE, {(int32_t)psx_mod_read_word(PARTNER)}));
}

/* A name as drawString takes it, written at the call's scratch past its RECTs; its address. */
uint32_t game_name(Guest& g, const char* name) {
    uint8_t b[21] = {0};
    ContentError err;
    content_text_to_game(name, b, 20, &err);
    const uint32_t at = g.scratch + 0x40;
    for (uint32_t i = 0; i < 21; ++i) psx_mod_write_byte(at + i, b[i]);
    return at;
}

/* The Techset's line for slot s in the text area (equipMove's own clear and draw). */
void draw_slot_name(Guest& g, int slot, const char* name) {
    g.call(CLEAR_TEXT, {(int32_t)g.rect(0, 0, slot * 12 + 0x18, 0x84, 0xC)});
    g.call(DRAW_STRING, {(int32_t)game_name(g, name), 0, slot * 12 + 0x18});
}

/* The per-call lend (renderDigimonMovesView): each live slot s gets the lowest pool number L no equipped slot names,
 * MOVE_DATA[L] = its row and EQUIPPED_MOVES[s] = L, so the stock Techset loop draws its numbers. The pool is the
 * fight lend's (global constraints): 0x00-0x39 less the buffs, Counter and the paired ids. The Techset lines are drawn
 * first in the call; every nested reader that could see L on page 1 (renderDigimonMovesSelected's stock body,
 * renderDigimonMoveBox, drawDigimonMovesText) calls unlend() first, and the scope's end does too. Host state that
 * lives only inside one call. */
struct Lent {
    int n = 0;
    uint8_t L[3], slot[3], row[3][16];
} g_lent;

void unlend() {
    for (int i = 0; i < g_lent.n; ++i) {
        for (uint32_t k = 0; k < 16; ++k) psx_mod_write_byte(MOVE_DATA + 16u * g_lent.L[i] + k, g_lent.row[i][k]);
        psx_mod_write_byte(EQUIPPED + g_lent.slot[i], 0xFF);
    }
    g_lent.n = 0;
}

/* Only in MENU_STATE 1-6, where the Techset loop runs: drawDigimonMovesText (state 0) has set EQUIPPED_MOVES[0..2]
 * from the partner's slots by then and equipMove keeps them, so they name every equipped technique. */
void lend_for_call(const List& l) {
    if (psx_mod_read_byte(LEND) || rd8(MENU) < 1 || rd8(MENU) > 6) return;  /* a fight's lend is live: never both */
    if (!equip_live(l, 0) && !equip_live(l, 1) && !equip_live(l, 2)) return;
    bool used[0x3A] = {};
    for (int m : {0x15, 0x1E, 0x22, 0x29, 0x2A, 0x2D, 0x2C, 0x30, 0x37, 0x39}) used[m] = true;
    for (uint32_t i = 0; i < 4; ++i)
        if (psx_mod_read_byte(EQUIPPED + i) < 0x3A) used[psx_mod_read_byte(EQUIPPED + i)] = true;
    for (int s = 0; s < 3; ++s) {
        const ContentMove* mv = pack_of(l, equip_live(l, s));
        int L = 0;
        while (L < 0x3A && used[L]) ++L;
        if (!mv || L == 0x3A) continue;
        used[L] = true;
        Lent& r = g_lent;
        r.L[r.n] = (uint8_t)L, r.slot[r.n] = (uint8_t)s;
        for (uint32_t k = 0; k < 16; ++k) {
            r.row[r.n][k] = psx_mod_read_byte(MOVE_DATA + 16u * L + k);
            psx_mod_write_byte(MOVE_DATA + 16u * L + k, mv->row[k]);
        }
        psx_mod_write_byte(EQUIPPED + (uint32_t)s, (uint8_t)L);
        ++r.n;
    }
    if (g_lent.n) count("content.moves.pack_scope");
}

/* ---- hasMove, learnMove (utils2.c:311-331) ------------------------------------------------------------------- */
/* An id these take: past 63 with a move there. Any other (0-63, or one no move holds, such as evl.c's learnMove(0xFF)
 * for a Digimon none of whose list moves is of its element) runs the stock body, so it never sets a bit for a move
 * added later. */
bool owned(int32_t n) {
    return n >= (int32_t)DW_MOVE_FIRST_EXTRA && n < (int32_t)(DW_MOVE_FIRST_EXTRA + EXTRA_BITS) && dw_move_get((uint32_t)n);
}

int ov_has(CPUState* cpu) {
    if (!ready()) return 0;
    count("content.moves.has");
    const int32_t n = (int32_t)cpu->gpr[4];
    if (!owned(n)) return 0;  /* stock */
    cpu->gpr[2] = extra_bit((uint32_t)n);
    return 1;
}

int ov_learn(CPUState* cpu) {
    if (!ready()) return 0;
    count("content.moves.learn");
    const int32_t n = (int32_t)cpu->gpr[4];
    if (!owned(n)) return 0;  /* stock */
    const uint32_t i = (uint32_t)n - DW_MOVE_FIRST_EXTRA;
    psx_mod_write_byte(EXTRA + i / 8, (uint8_t)(psx_mod_read_byte(EXTRA + i / 8) | 1u << (i & 7)));
    return 1;
}

/* ---- getEquippedSlot, equipMove (game_menu.c:2260-2378) ------------------------------------------------------ */
int ov_slot(CPUState* cpu) {
    if (!ready()) return 0;
    count("content.moves.slot");
    const List& l = list();
    if (!(l.pages > 1 && (page_of(l) > 0 || on_label(l)))) return 0;  /* page 1: the stock body */
    const int m = on_label(l) ? -1 : move_at(l, page_of(l), cursor_col(), cursor_row());
    cpu->gpr[2] = 0xFFFFFFFFu;  /* the slot holding the cell's pack move, else -1 */
    for (int s = 0; s < 3 && m >= 0; ++s)
        if (dw_move_equipped(s) == m) cpu->gpr[2] = (uint32_t)s;
    return 1;
}

int ov_equip(CPUState* cpu) {
    if (!ready()) return 0;
    count("content.moves.equip");
    const List& l = list();
    Guest g(cpu);
    if (l.pages > 1 && (page_of(l) > 0 || on_label(l))) {
        /* A pack move, learned, that the partner can learn by the rule takes the first slot that holds neither a
         * stock move nor a live pack move: its byte stays 0xFF and MOVE_EQUIP records it. Anything else (a test fake
         * with no battle data, not learned, not learnable, no slot free) is refused with the stock refusal sound. */
        const int m = on_label(l) ? -1 : move_at(l, page_of(l), cursor_col(), cursor_row());
        int slot = -1;
        if (m >= 0 && pack_of(l, m) && learned((uint32_t)m) && can_learn(g, l, m))
            for (int s = 0; s < 3 && slot < 0; ++s)
                if (psx_mod_read_byte(EQUIPPED + (uint32_t)s) == 0xFF &&
                    psx_mod_read_byte(BASE_MOVES + (uint32_t)s) == 0xFF && !dw_move_equipped(s))
                    slot = s;
        if (slot < 0) {
            g.sound(4);
            return 1;
        }
        equip_set(slot, m, (int)(uint8_t)psx_mod_read_word(PARTNER));
        draw_slot_name(g, slot, l.moves[(size_t)m].name);
        g.sound(3);
        return 1;
    }
    /* Page 1: the stock body (US), the partner's move list from the arena's row. */
    uint8_t column = (uint8_t)((rd16(MOVE_X) - GRID_X) / 18), row = (uint8_t)((rd16(MOVE_Y) - GRID_Y) / 15);
    static const uint8_t ROW[7] = {0, 5, 1, 4, 2, 3, 6};
    if (row >= 1 && row <= 5) row = ROW[row];
    uint8_t move = (uint8_t)(column + row * 8);
    if (row == 6) ++move;
    if (g.call(FN_HAS_MOVE, {move}) == 0) {
        g.sound(4);
        return 1;
    }
    const uint32_t list_at = DDATA + psx_mod_read_word(PARTNER) * 0x34u + 35u;  /* DigimonPara.moves[16] */
    int anim;
    for (anim = 0; anim < 16; ++anim) {
        const uint8_t m = psx_mod_read_byte(list_at + (uint32_t)anim);
        if (move == 0x2C) {
            if (m == 0x2C) break;
            if (m == 0x30) {
                move = 0x30;
                break;
            }
        }
        if (move == 0x37) {
            if (m == 0x37) break;
            if (m == 0x39) {
                move = 0x39;
                break;
            }
        }
        if (move == m) break;
        if (anim == 15) {
            g.sound(4);
            return 1;
        }
    }
    int slot;
    for (slot = 0; slot < 3; ++slot) {
        if (psx_mod_read_byte(EQUIPPED + (uint32_t)slot) == 0xFF && !dw_move_equipped(slot)) break;  /* one budget */
        if (slot == 2) {
            g.sound(4);
            return 1;
        }
    }
    psx_mod_write_byte(EQUIPPED + (uint32_t)slot, move);
    psx_mod_write_byte(BASE_MOVES + (uint32_t)slot, (uint8_t)(anim + 0x2E));
    g.call(CLEAR_TEXT, {(int32_t)g.rect(0, 0, slot * 12 + 0x18, 0x84, 0xC)});
    g.call(DRAW_STRING, {(int32_t)psx_mod_read_word(MOVE_NAMES + 4u * move), 0, slot * 12 + 0x18});
    g.sound(3);
    return 1;
}

/* ---- renderDigimonMovesSelected (game_menu.c:3060-3180): the TECH DATA panel --------------------------------- */
int ov_selected(CPUState* cpu) {
    if (!ready()) return 0;
    unlend();  /* the stock panel below must never see a per-call lend's row (ov_moves_view) */
    count("content.moves.selected");
    const List& l = list();
    const int page = page_of(l);
    if (!(l.pages > 1 && (page > 0 || on_label(l)))) return 0;  /* page 1: the stock body */
    Guest g(cpu);
    const int p = (int16_t)cpu->gpr[4];
    g.call(RENDER_SEPARATORS, {(int32_t)(p == 0 ? INFO_LINES_LEFT : INFO_LINES_RIGHT), 0x12, 4});
    g.rect_ft4(p * 0x9D - 0x91, 1, 4, 4, 0x78, 0x90, 5, 0x7B06, 4);
    g.rect_ft4(p * 0x9D - 0x10, 1, 4, 4, 0x7C, 0x90, 5, 0x7B06, 4);
    g.rect_ft4(p * 0xCB - 0x91, 0x5C, 4, 4, 0x78, 0x94, 5, 0x7B06, 4);
    g.rect_ft4(p * 0xCB - 0x3E, 0x5C, 4, 4, 0x7C, 0x94, 5, 0x7B06, 4);
    if (p == 0) g.rect_ft4(-0x10, 0x15, 4, 4, 0x7C, 0x94, 5, 0x7B06, 4);
    else g.rect_ft4(0xC, 0x15, 4, 4, 0x78, 0x94, 5, 0x7B06, 4);
    box(g, p * 0x9D - 0x8F, 3, 0x80, 0x13, 0x32, 0x32, 0x80, 0, 4);
    box(g, p * 0xCB - 0x8F, 0x18, 0x57, 0x45, 0x32, 0x32, 0x80, 0, 4);
    g.rect_ft4(p * 0x9D - 0x8C, -2, 0x25, 7, 0x11, 0xB0, 5, 0x7B06, 3);
    g.rect_ft4(p * 0xCB - 0x8C, 0x1D, 0x17, 7, 0x5C, 0xA2, 5, 0x7B06, 3);
    g.rect_ft4(p * 0xCB - 0x8C, 0x2E, 0xB, 7, 0x74, 0xA2, 5, 0x7B06, 3);
    g.rect_ft4(p * 0xCB - 0x8C, 0x3F, 0x13, 7, 0x4C, 0xA9, 5, 0x7B06, 3);
    g.rect_ft4(p * 0xCB - 0x8C, 0x50, 0x10, 7, 0, 0xB0, 5, 0x7B06, 3);
    for (int i = 0; i < 4; ++i) g.rect_ft4(p * 0xCB - 0x71, i * 0x11 + 0x1B, 0xA, 0xA, 0x8A, 0x8C, 5, 0x7B06, 3);
    const int m = on_label(l) ? -1 : move_at(l, page, cursor_col(), cursor_row());
    if (m < 0 || !learned((uint32_t)m)) return 1;
    /* Its name, in the game's text as drawString takes it; a pack move's numbers as the stock body draws a row's (US):
     * power, MP (mpCost * 3), range, status. A test fake has none. */
    g.call(CLEAR_TEXT, {(int32_t)g.rect(0, 0, 0x84, 0x78, 0xC)});
    g.call(DRAW_STRING, {(int32_t)game_name(g, l.moves[(size_t)m].name), 0, 0x84});
    g.string(0, p * 0x9D - 0x8A, 9, 0x78, 0xC, 0, 0x84, 3, 1);
    const ContentMove* mv = pack_of(l, m);
    if (!mv) return 1;
    const int x = p * 0xCB - 0x64;
    g.call(RENDER_NUMBER, {0, x, 0x1B, 3, (int16_t)(mv->row[4] | mv->row[5] << 8), 3});
    g.call(RENDER_NUMBER, {0, x, 0x2C, 3, mv->row[6] * 3, 3});
    g.string(0, x, 0x3E, 0x24, 0xC, (mv->row[8] - 1) * 0x24, 0x78, 3, 1);
    static const int16_t STATUS[4][2] = {{0x1A, 0x84}, {0x1C, 0xA0}, {0x20, 0xBC}, {0x1E, 0xDB}};  /* width, u */
    if (mv->row[10] >= 1 && mv->row[10] <= 4)
        g.string(0, x, 0x4F, STATUS[mv->row[10] - 1][0], 0xC, STATUS[mv->row[10] - 1][1], 0x6C, 3, 1);
    return 1;
}

/* ---- renderDigimonMoveBox (game_menu.c:3183-3315): the grid's marks and icons -------------------------------- */
int clut_of(int special) {  /* the stock switch; a special past 6 keeps fire's */
    return special == 2 || special == 3 || special == 4 ? 0x7A46 : special == 5 ? 0x7A86 : 0x7A06;
}

/* The page label (only with a page 2): "PAGE n" under the "Techs" heading, its text shortened until it fits, never
 * clipped (a u16's widest number takes 29 px). */
void label(Guest& g, const List& l, int page) {
    const std::string n = std::to_string(page + 1);
    std::string t = "PAGE " + n;
    if (glyph_width(t) > LABEL_W) t = "PG " + n;
    glyph_lines(&t, 1, LABEL_U, LABEL_V, LABEL_W, LABEL_H);
    const int color = on_label(l) && psx_mod_read_half(PLAYTIME) % 0x14 < 10 ? 0 : 3;  /* white, the heading's yellow */
    g.string(color, -0x8E, -1, LABEL_W, LABEL_H, LABEL_U, LABEL_V, 5, 1);
}

void stock_box(Guest& g) {
    for (uint32_t i = 0; i < 3; ++i) {
        const uint8_t e = psx_mod_read_byte(EQUIPPED + i);
        if (e >= 0x3A) continue;
        int x = e % 8, y = e < 8 ? 0 : e < 0x10 ? 2 : e < 0x18 ? 4 : e < 0x20 ? 5 : e < 0x28 ? 3 : e < 0x30 ? 1 : 6;
        if (e >= 0x30) x = (e - 1) % 8;
        if (e == 0x30) x = 4, y = 1;
        if (e == 0x39) x = 6, y = 6;
        box(g, x * 0x12 - 0x2A, y * 0xF - 7, 0xC, 0xC, 200, 0, 0x28, 1, 4);
    }
    const uint32_t type = psx_mod_read_word(psx_mod_read_word(ENTITY_TABLE + 4));  /* ENTITY_TABLE[1]->type */
    int16_t moves[17];
    for (uint32_t i = 0; i < 16; ++i) moves[i] = psx_mod_read_byte(DDATA + type * 0x34u + 35u + i);
    std::sort(moves, moves + 16);  /* sortArray: ascending */
    moves[16] = -1;  /* ponytail: stock reads past its 16 here only for 16 techs below 0x39, which no row holds */
    int i = 0;
    for (int row = 0; row < 7; ++row)
        for (int col = 0; col < 8; ++col) {
            int id = row * 8 + col;
            if (id >= 0x30) ++id;
            if (id == 0x2C)
                for (int j = 0; j < 16; ++j) {
                    if (moves[j] == 0x2C || moves[j] == 0x30) break;
                    if (j == 15) box(g, 0x1E, 8, 0xC, 0xC, 0x68, 0x68, 0x68, 3, 4);
                }
            if (id == 0x37)
                for (int j = 0; j < 16; ++j) {
                    if (moves[j] == 0x37 || moves[j] == 0x39) break;
                    if (j == 15) box(g, 0x42, 0x53, 0xC, 0xC, 0x68, 0x68, 0x68, 3, 4);
                }
            if (id == moves[i]) {
                ++i;
            } else if (id != 0x2C && id != 0x37 && id != 0x30 && id != 0x39) {
                box(g, col * 0x12 - 0x2A, stock_row(id) * 0xF - 7, 0xC, 0xC, 0x68, 0x68, 0x68, 3, 4);
            }
            if ((int32_t)g.call(FN_HAS_MOVE, {id}) == 1) {
                const int special = psx_mod_read_byte(MOVE_DATA + 16u * (uint32_t)id + 9u);
                const int blink = psx_mod_read_half(PLAYTIME) % 0x14 < 10 ? 0 : 0xC;
                g.rect_ft4(col * 0x12 - 0x2A, special * 0xF - 7, 0xC, 0xC, blink + special * 0x18 + 0x24, 0x80, 5,
                           clut_of(special), 4);
            }
        }
}

int ov_box(CPUState* cpu) {
    if (!ready()) return 0;
    unlend();  /* the stock grid reads MOVE_DATA and EQUIPPED_MOVES (ov_moves_view) */
    count("content.moves.box");
    const List& l = list();
    Guest g(cpu);
    const int page = page_of(l);
    if (page == 0) {
        stock_box(g);
    } else {  /* pages 2+: an equipped move's mark, a move's grey box while the partner cannot equip it (no battle
               * data, or the learner rule says no), its icon once learned */
        const int blink = psx_mod_read_half(PLAYTIME) % 0x14 < 10 ? 0 : 0xC;
        for (int s = 0; s < 3; ++s) {
            const int m = dw_move_equipped(s);
            for (int row = 0; m && row < 7; ++row)
                for (int col = 0; col < 8; ++col)
                    if (move_at(l, page, col, row) == m) box(g, col * 0x12 - 0x2A, row * 0xF - 7, 0xC, 0xC, 200, 0, 0x28, 1, 4);
        }
        for (int row = 0; row < 7; ++row)
            for (int col = 0; col < 8; ++col) {
                const int m = move_at(l, page, col, row);
                if (m < 0) continue;
                const int special = std::min<int>(l.moves[(size_t)m].icon, 6);
                if (!l.moves[(size_t)m].battle_ok || !can_learn(g, l, m))
                    box(g, col * 0x12 - 0x2A, row * 0xF - 7, 0xC, 0xC, 0x68, 0x68, 0x68, 3, 4);
                if (learned((uint32_t)m))
                    g.rect_ft4(col * 0x12 - 0x2A, row * 0xF - 7, 0xC, 0xC, blink + special * 0x18 + 0x24, 0x80, 5,
                               clut_of(special), 4);
            }
    }
    if (l.pages > 1) label(g, l, page);
    return 1;
}

/* ---- tickDigimonMenu (game_menu.c:1705-1821), with a page 2 ------------------------------------------------- */
void tech_grid(Guest& g, const List& l) {
    const bool lab = on_label(l);
    if (g.key(CANCEL)) {  /* leave the grid only with a move that has power equipped */
        int i;
        for (i = 0; i < 3; ++i) {
            const uint8_t anim = psx_mod_read_byte(BASE_MOVES + (uint32_t)i);
            if (anim != 0xFF) {
                const uint32_t tech = g.call(TECH_FROM_ANIM, {(int32_t)PARTNER, anim}) & 0xFF;
                if (rd16(MOVE_DATA + 16u * tech + 4u) != 0) break;
            }
        }
        bool any = psx_mod_read_byte(BASE_MOVES) != 0xFF || psx_mod_read_byte(BASE_MOVES + 1) != 0xFF ||
                   psx_mod_read_byte(BASE_MOVES + 2) != 0xFF, power = i != 3;
        for (int s = 0; s < 3; ++s)  /* a live pack move counts as equipped, with its own power */
            if (const ContentMove* mv = pack_of(l, dw_move_equipped(s)))
                any = true, power = power || (mv->row[4] | mv->row[5]) != 0;
        if (any && power) wr8(MENU, 4);
        g.sound(4);
    } else if (g.key(SQUARE)) {
        wr8(MENU, 7);
        wr8(SUB, 0);
        g.sound(3);
    } else if (g.key(CONFIRM)) {
        if (lab) {
            wr16(ST_PAGE, (page_of(l) + 1) % l.pages);
            g.sound(3);
        } else {
            const int8_t slot = (int8_t)g.call(FN_TECH_SLOT, {});
            if (slot != -1) {
                psx_mod_write_byte(EQUIPPED + (uint32_t)slot, 0xFF);
                psx_mod_write_byte(BASE_MOVES + (uint32_t)slot, 0xFF);
                equip_set(slot, 0, 0);  /* else the 0xFF byte would revive an old record */
                g.sound(3);
            } else {
                g.call(FN_TECH_EQUIP, {});
            }
        }
    }
    const uint32_t in = psx_mod_read_word(CHANGED);
    if (lab) {  /* the label: Right goes back to column 1 on the row it was left from; nothing else moves */
        if (in & RIGHT) {
            wr16(MOVE_X, GRID_X), wr16(MOVE_Y, rd16(ST_ROW));
            g.sound(2);
        }
        return;
    }
    const int px = rd16(MOVE_X), py = rd16(MOVE_Y);
    if ((in & LEFT) && px == GRID_X) {  /* Left from column 1: the label */
        wr16(ST_ROW, py), wr16(MOVE_X, LABEL_X), wr16(MOVE_Y, LABEL_Y);
        g.sound(2);
        return;
    }
    int x = px, y = py;
    if (in & UP) y -= 0xF;
    if (in & DOWN) y += 0xF;
    if (in & LEFT) x -= 0x12;
    if (in & RIGHT) x += 0x12;
    if (x < 0x73) x = 0x73;
    if (x >= 0xF2) x = 0xF1;
    if (y < 0x6F) y = 0x6F;
    if (y >= 0xCA) y = 0xC9;
    wr16(MOVE_X, x), wr16(MOVE_Y, y);
    if (x != px || y != py) g.sound(2);
}

int ov_tick(CPUState* cpu) {
    if (!ready()) return 0;
    count("content.moves.tick");
    const List& l = list();
    if (l.pages <= 1) return 0;  /* one page: the stock body */
    Guest g(cpu);
    if (rd8(TAB) != 1 || rd8(MENU) == 1) {  /* the tab row: the stock body's branch, line for line */
        const uint32_t in = psx_mod_read_word(CHANGED);
        if ((in & RIGHT) && rd8(MENU) != 0) {
            wr8(TAB, rd8(TAB) + 1);
            if (rd8(TAB) >= 2) {
                wr8(TAB, 1);
            } else {
                wr8(MENU, 0), wr8(SUB, 0);
                g.sound(2);
            }
        }
        if ((in & LEFT) && rd8(MENU) != 0) {
            wr8(TAB, rd8(TAB) - 1);
            if (rd8(TAB) < 0) {
                wr8(TAB, 0);
            } else {
                wr8(MENU, 0), wr8(SUB, 0);
                g.sound(2);
            }
        }
        if (g.key(CANCEL)) {
            if (rd8(MENU) == 1) psx_mod_write_word(TRI, 4);
            g.sound(4);
        }
        if (rd8(TAB) == 1 && g.key(CONFIRM)) {
            if (rd8(MENU) == 1) wr8(MENU, 2);
            g.sound(3);
        }
    } else if (rd8(MENU) == 6) {
        tech_grid(g, l);
    } else if (rd8(MENU) == 8 && g.key(CANCEL)) {
        wr8(MENU, 9), wr8(SUB, 0);
        g.sound(4);
    }
    if (rd8(TAB) == 1 && (rd8(MENU) == 0 || rd8(MENU) == 9)) wr16(ST_PAGE, 0);  /* the cursor goes back to (0, 0) */
    wr8(TAMER_ON_SCREEN, 0);
    wr8(PARTNER_ON_SCREEN, 0);
    return 1;
}

/* ---- drawDigimonMovesText, renderDigimonMovesView (game_menu.c:4048, :2752): a pack finisher's row ------------ */
/* The Tech tab's finisher row is EQUIPPED_MOVES[3]: drawDigimonMovesText's sub-state 3 sets it from the partner's
 * finisher animation (entityGetTechFromAnim, the arena's move list) and draws MOVE_NAMES[it] into the text area;
 * renderDigimonMovesView's state 1 draws MOVE_DATA[it]'s power, range and status every frame. Outside fights a pack
 * finisher is its stand_in there (content_finisher.h), so the wrap lends the partner its own id L for the call
 * (Ruling R1): EQUIPPED_MOVES[3] holding the stand_in is L during it, the original runs, then L goes back to the
 * stand_in (sub-state 3's own write of L included) and the rows are restored. Nothing outlives the call, so savestates,
 * rewind and netplay see the rows at rest. A partner without a [finisher] table, or a lend already recorded (a fight's;
 * renderDigimonMovesView's scope around its own drawDigimonMovesText call), declines: the stock body runs untouched.
 * The menu opens only on the field (GAME_STATE 0, tamerTickWalkingState) and startBattle closes it first, so no fight
 * lend is live here today.
 *
 * Pack moves at rest (Part 9 Phase A): renderDigimonMovesView also lends each live MOVE_EQUIP slot a number for the
 * call (lend_for_call; skipped while a fight's MOVE_LEND is live), restored before the finisher's, so the stock Techset
 * loop draws its numbers. drawDigimonMovesText's sub-states 0-2 set EQUIPPED_MOVES[s] from a byte that is 0xFF for a
 * pack slot and draw nothing there, so its wrap draws the slot's name into the text area after the original, where the
 * Techset loop reads it. */
int moves_scope(CPUState* cpu, bool text) {
    if (!ready()) return 0;
    const List& l = list();
    Guest g(cpu);
    if (text) unlend();  /* nested in the view, after its Techset loop drew */
    const int sub = rd8(SUB), named = text && sub >= 0 && sub < 3 ? equip_live(l, sub) : 0;
    if (!text) lend_for_call(l);
    int stand_in = -1;
    const int L = content_finisher_lend_one((int)psx_mod_read_word(PARTNER), &stand_in);
    if (!L && !g_lent.n && !named) return 0;
    const uint32_t EQ3 = EQUIPPED + 3;
    if (L) {
        count("content.moves.finisher_scope");
        if (psx_mod_read_byte(EQ3) == stand_in) psx_mod_write_byte(EQ3, (uint8_t)L);
    }
    func_override_call_original(cpu);
    const uint32_t v0 = cpu->gpr[2];
    if (L && psx_mod_read_byte(EQ3) == L) psx_mod_write_byte(EQ3, (uint8_t)stand_in);
    unlend();  /* moves first, then finishers */
    if (L) content_finisher_restore();
    if (named) draw_slot_name(g, sub, l.moves[(size_t)named].name);
    cpu->gpr[2] = v0;
    return 1;
}

/* ---- getNumMasteredMoves (evolution.c:1038): the tech count, Ruling M4 ------------------------------------------ */
/* A wrap: with no pack move learned it declines and the stock body runs untouched; otherwise the original runs and the
 * learned pack moves are added to its count (the guest returns an int8_t: held at 127). */
int ov_mastered(CPUState* cpu) {
    if (!ready()) return 0;
    const int extra = dw_moves_extra_count();
    if (!extra) return 0;
    count("content.moves.tech_count");
    func_override_call_original(cpu);
    cpu->gpr[2] = (uint32_t)std::min(127, (int)(int8_t)cpu->gpr[2] + extra);
    return 1;
}

/* ---- registerBattleData (main_menu.c:5230): a registration keeps its pack moves (Part 9 Phase B, Ruling M7) ------ */
/* A wrap: the original writes SAVE_FILE copy 0's registration BATTLE_REGISTRATION_SLOT from the partner, its equipped
 * pack moves' slots 0xFF as they are at rest; then content_registration_made records them in REG_EQUIP and gives a
 * registration of pack moves alone Ruling M9's fill. The Save Machine's card write follows (content_saves.cpp). */
int ov_register(CPUState* cpu) {
    if (!ready()) return 0;
    func_override_call_original(cpu);
    content_registration_made(psx_mod_read_word(BATTLE_REGISTRATION_SLOT));
    return 1;
}

int ov_moves_text(CPUState* cpu) { return moves_scope(cpu, true); }
int ov_moves_view(CPUState* cpu) { return moves_scope(cpu, false); }

/* ---- battleMoveLearning (src/main/battle_ui.c:223-276): a won field battle teaches pack moves -------------------- */
/* BTL_handleVictorySequence calls it after BTL_deinitializeCombat's exit restore (src/btl/battle_main.c:749, :768),
 * which set MOVE_FOUGHT to the fight's lent numbers {L, move index} (content_move_lend.h). With MOVE_FOUGHT empty it
 * declines and the stock body runs (no pack move was lent: every no-pack fight). Otherwise it is the stock body over
 * usedMoves (the enemies' techniques, 0xFF-ended), with a fought L standing for its pack move:
 *   - a fought L is a candidate when its move is loaded this session (one that is not is skipped, never read as the
 *     stock move L), not learned, of the element of the partner's special j (the stock loop's first match, :243-248),
 *     learnable by the partner (the learner rule against its live row, at rest after the restore), and its learn[j]
 *     beats randomLimit(limit); a move fought as two Ls (two species lent it) is looked at once, at its first L;
 *   - any other entry is stock's: hasMove, the special j, the species row (DIGIMON_DATA where dw.core moved it, the
 *     arena), MOVE_LEARN_CHANCES[id][j] > randomLimit(limit).
 * limit is the immediate of `addiu a0, zero, imm` at 0x800ED528 (dw.vanilla.gameplay's tech-mastery rewrites it), 100
 * when that word is anything else. Every draw is the game's randomLimit, in usedMoves order, then one for the winner
 * as stock draws it: a stock winner gets learnMove and BTL_appendMoveLearnedText; a pack winner its learned bit
 * (dw_content_learn_key) and the box line, drawn with MOVE_NAMES[L] pointed at its name for the call. MOVE_FOUGHT is
 * then cleared. */
constexpr uint32_t RANDOM_LIMIT = 0x800A36D4u, LEARNED_TEXT = 0x80062D70u /* BTL_appendMoveLearnedText, BTL_REL */,
                   COMBAT_DATA_PTR = 0x80134D4Cu, USED_MOVES = 0x675u /* CombatData.player.usedMoves[12] */,
                   LEARN_CHANCES = 0x80125FA4u /* MOVE_LEARN_CHANCES[58][3] */, LIMIT_WORD = 0x800ED528u,
                   FOUGHT = A + CONTENT_OFF_MOVE_FOUGHT, LEARN_NAME = A + CONTENT_OFF_MOVE_LEND_NAMES;

int ov_battle_learning(CPUState* cpu) {
    if (!ready()) return 0;
    if (!psx_mod_read_byte(FOUGHT)) {
        count("content.move.learn_declined");
        return 0;
    }
    count("content.move.learn");
    const List& l = list();
    Guest g(cpu);
    const uint32_t w = psx_mod_read_word(LIMIT_WORD);
    const int32_t limit = (w >> 16) == 0x2404u ? (int16_t)(w & 0xFFFF) : 100;
    const uint32_t row = DDATA + psx_mod_read_word(psx_mod_read_word(ENTITY_TABLE + 4)) * 0x34u;  /* the partner's */
    const auto special = [&](int element) {
        for (uint32_t j = 0; j < 3; ++j)
            if (psx_mod_read_byte(row + 30 + j) == element) return (int)j;
        return -1;
    };
    struct Cand {
        int id;  /* the technique (stock), or L (pack) */
        const ContentMove* mv;
    };
    std::vector<Cand> cands;
    std::set<int> rolled;  /* one pack move fought as two Ls (two species lent it) rolls once and is one candidate */
    const uint32_t used = psx_mod_read_word(COMBAT_DATA_PTR) + USED_MOVES;
    for (uint32_t i = 0; i < 12; ++i) {
        const uint8_t id = psx_mod_read_byte(used + i);
        if (id == 0xFF) break;
        if (const int index = content_move_fought(id)) {
            if (!rolled.insert(index).second) continue;
            const ContentMove* mv = pack_of(l, index);
            const int j = mv ? special(mv->element) : -1;
            if (j < 0 || learned((uint32_t)index) || !can_learn(g, l, index)) continue;
            count("content.move.learn_roll");  /* a pack roll (verify_moves learn_gameplay counts them) */
            if (mv->learn[j] > (int32_t)g.call(RANDOM_LIMIT, {limit})) cands.push_back({id, mv});
            continue;
        }
        if (g.call(FN_HAS_MOVE, {id}) == 1) continue;
        const int j = special(psx_mod_read_byte(MOVE_DATA + 16u * id + 9));
        bool listed = false;
        for (uint32_t k = 0; k < 16; ++k) listed = listed || psx_mod_read_byte(row + 35 + k) == id;
        if (j < 0 || !listed) continue;
        if (psx_mod_read_byte(LEARN_CHANCES + 3u * id + (uint32_t)j) > (int32_t)g.call(RANDOM_LIMIT, {limit}))
            cands.push_back({id, nullptr});
    }
    if (!cands.empty()) {
        const Cand& win = cands[std::min<size_t>(g.call(RANDOM_LIMIT, {(int32_t)cands.size()}), cands.size() - 1)];
        if (!win.mv) {
            g.call(FN_LEARN_MOVE, {win.id});
            g.call(LEARNED_TEXT, {win.id});
        } else {
            dw_content_learn_key(win.mv->key);
            uint8_t nb[CONTENT_STRIDE_MOVE_LEND_NAMES] = {};  /* the records are cleared: their name rows are free */
            std::copy_n(win.mv->name_game.begin(), std::min<size_t>(win.mv->name_game.size(), sizeof nb - 1), nb);
            for (uint32_t i = 0; i < sizeof nb; ++i) psx_mod_write_byte(LEARN_NAME + i, nb[i]);
            const uint32_t at = MOVE_NAMES + 4u * (uint32_t)win.id, keep = psx_mod_read_word(at);
            psx_mod_write_word(at, LEARN_NAME);
            g.call(LEARNED_TEXT, {win.id});
            psx_mod_write_word(at, keep);
        }
    }
    content_move_fought_clear();
    return 1;
}

/* ---- the oracle (`content moves oracle`): the stock bodies against the replacements --------------------------- */
std::mutex g_oracle_mu;
int g_oracle_queued = 0;  /* 1: the whole oracle; 2: ids past 63 only (a test build with fakes, `moves past63`) */
std::string g_oracle_result = "none\n";

uint32_t gcall(CPUState* cpu, uint32_t fn, uint32_t a0) {
    return psx_mod_call_guest_uncharged(cpu, fn, cpu->gpr[31], a0, 0, 0, 0, 0, nullptr);
}
/* equipMove draws its name (clearTextSubArea, drawString wait on the GPU), so it runs in guest time: an uncharged call
 * advances no device and would wait for ever. */
uint32_t gcall_timed(CPUState* cpu, uint32_t fn, uint32_t a0) { return psx_mod_call_guest(cpu, fn, cpu->gpr[31], a0, 0, 0, 0); }

void put(uint32_t at, const uint8_t* b, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(at + i, b[i]);
}
std::string get(uint32_t at, uint32_t n) {
    std::string s;
    char h[4];
    for (uint32_t i = 0; i < n; ++i) std::snprintf(h, sizeof h, "%02x", psx_mod_read_byte(at + i)), s += h;
    return s;
}

std::string oracle(CPUState* cpu, bool past_only) {
    uint8_t keep_learned[32], keep_eq[4], keep_base[4], keep_xy[4];  /* 32: stock learnMove(n < 256) writes that far */
    for (uint32_t i = 0; i < 32; ++i) keep_learned[i] = psx_mod_read_byte(LEARNED + i);
    for (uint32_t i = 0; i < 4; ++i)
        keep_eq[i] = psx_mod_read_byte(EQUIPPED + i), keep_base[i] = psx_mod_read_byte(BASE_MOVES + i),
        keep_xy[i] = psx_mod_read_byte(MOVE_Y + i);
    std::vector<uint8_t> keep_extra(CONTENT_ROWS_LEARNED_EXTRA);
    for (uint32_t i = 0; i < CONTENT_ROWS_LEARNED_EXTRA; ++i) keep_extra[i] = psx_mod_read_byte(EXTRA + i);
    uint8_t pat[6][16];
    uint32_t seed = 0x2545F491u;
    for (int p = 0; p < 6; ++p)
        for (int i = 0; i < 16; ++i)
            pat[p][i] = p == 0 ? 0 : p == 1 ? 0xFF : p == 2 ? 0x55 : p == 3 ? 0xAA : (uint8_t)((seed = seed * 1664525u + 1013904223u) >> 24);
    uint32_t checks = 0, bad = 0;
    std::string lines;
    /* One case: the same setup, then the stock body (every override declines) and the replacement; equal results. */
    const auto both = [&](const char* what, int arg, auto setup, auto run) {
        std::string r[2];
        for (int half = 0; half < 2; ++half) {
            g_off = half == 0;
            setup();
            r[half] = run();
        }
        g_off = false;
        ++checks;
        if (r[0] != r[1] && ++bad <= 10) lines += std::string(what) + " " + std::to_string(arg) + ": stock " + r[0] +
                                                  " native " + r[1] + "\n";
    };
    for (int p = 0; p < (past_only ? 0 : 6); ++p)
        for (uint32_t n = 0; n < DW_MOVE_FIRST_EXTRA; ++n) {
            const auto setup = [&] { put(LEARNED, pat[p], 16); };
            both("hasMove (via _hasMove)", (int)n, setup, [&] { return std::to_string(gcall(cpu, HAS_MOVE_SCRIPT, n)); });
            both("learnMove", (int)n, setup, [&] {
                gcall(cpu, FN_LEARN_MOVE, n);
                return get(LEARNED, 16);
            });
        }
    static const uint8_t EQ[3][4] = {{0xFF, 0xFF, 0xFF, 0xFF}, {0x30, 0xFF, 0xFF, 0xFF}, {0x39, 0x00, 0x04, 0xFF}};
    std::vector<std::pair<int, int>> cells;
    for (int r = 0; r < 7; ++r)
        for (int c = 0; c < 8; ++c) cells.push_back({GRID_X + c * 0x12, GRID_Y + r * 0xF});
    cells.push_back({LABEL_X, LABEL_Y}), cells.push_back({0x72, 0x6E}), cells.push_back({0xF2, 0xCA});
    for (const auto& xy : past_only ? decltype(cells){} : cells)
        for (const auto& e : EQ) {
            const auto setup = [&] {
                wr16(MOVE_X, xy.first), wr16(MOVE_Y, xy.second);
                put(EQUIPPED, e, 4);
                static const uint8_t ALL[8] = {0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF, 0xFF};
                put(LEARNED, ALL, 8);
                const uint8_t none[3] = {0xFF, 0xFF, 0xFF};
                put(BASE_MOVES, none, 3);
            };
            both("getEquippedSlot", xy.first * 1000 + xy.second, setup,
                 [&] { return std::to_string((int8_t)gcall(cpu, FN_TECH_SLOT, 0)); });
            both("equipMove", xy.first * 1000 + xy.second, setup, [&] {
                gcall_timed(cpu, FN_TECH_EQUIP, 0);
                return get(EQUIPPED, 4) + " " + get(BASE_MOVES, 4);
            });
        }
    /* Ids past 63 no move holds (all of them without a pack's move or a test fake): the stock body, both halves
     * equal, so no arena bit is set (evl.c's learnMove(0xFF) included). */
    static const uint8_t ZERO[32] = {0};
    const auto clear = [&] {
        put(LEARNED, ZERO, 32);
        for (uint32_t i = 0; i < CONTENT_ROWS_LEARNED_EXTRA; ++i) psx_mod_write_byte(EXTRA + i, 0);
    };
    for (uint32_t n : {64u, 65u, 66u, 67u, 127u, 200u, 255u})
        if (!dw_move_get(n))
            both("past 63, no move there: hasMove, learnMove, hasMove", (int)n, clear, [&] {
                const uint32_t before = gcall(cpu, FN_HAS_MOVE, n);
                gcall(cpu, FN_LEARN_MOVE, n);
                uint32_t extra = 0;
                for (uint32_t i = 0; i < CONTENT_ROWS_LEARNED_EXTRA; ++i) extra |= psx_mod_read_byte(EXTRA + i);
                return std::to_string(before) + " " + std::to_string(gcall(cpu, FN_HAS_MOVE, n)) + " " +
                       get(LEARNED, 32) + " arena " + std::to_string(extra);
            });
    /* Ids past 63 a move holds: the arena's set, never the 16 bytes (stock would write unk1, unk2 and on). */
    for (uint32_t n : {64u, 65u, 66u, 127u, 200u, DW_MOVE_FIRST_EXTRA + EXTRA_BITS - 1}) {
        if (!dw_move_get(n)) continue;
        clear();
        const uint32_t before = gcall(cpu, FN_HAS_MOVE, n);
        gcall(cpu, FN_LEARN_MOVE, n);
        const uint32_t after = gcall(cpu, FN_HAS_MOVE, n), next = gcall(cpu, FN_HAS_MOVE, n + 1);
        const uint32_t script = n < 256 ? gcall(cpu, HAS_MOVE_SCRIPT, n) : 1;
        ++checks;
        if ((before != 0 || after != 1 || next != 0 || script != 1 || get(LEARNED, 16) != std::string(32, '0') ||
             !extra_bit(n)) && ++bad <= 10)
            lines += "past 63: " + std::to_string(n) + " has " + std::to_string(before) + "->" + std::to_string(after) +
                     " next " + std::to_string(next) + " script " + std::to_string(script) + " bytes " +
                     get(LEARNED, 16) + "\n";
    }
    put(LEARNED, keep_learned, 32);
    put(EQUIPPED, keep_eq, 4);
    put(BASE_MOVES, keep_base, 4);
    put(MOVE_Y, keep_xy, 4);
    put(EXTRA, keep_extra.data(), CONTENT_ROWS_LEARNED_EXTRA);
    return "done " + std::to_string(checks) + " mismatches " + std::to_string(bad) + "\n" + lines;
}
}  // namespace

/* ---- dw_moves.h ------------------------------------------------------------------------------------------------ */
uint32_t dw_move_count(void) { return dw_content_registry() ? (uint32_t)list().moves.size() : 0; }

const DwMove* dw_move_get(uint32_t index) {
    if (!dw_content_registry()) return nullptr;
    const List& l = list();
    return index < l.moves.size() && l.moves[index].key ? &l.moves[index] : nullptr;
}

const ContentMove* dw_move_pack(uint32_t index) {
    return dw_content_registry() ? pack_of(list(), (int)index) : nullptr;
}

int dw_moves_extra_count(void) {
    if (!ready()) return 0;
    int n = 0;
    for (uint32_t i = 0; i < CONTENT_ROWS_LEARNED_EXTRA; ++i) n += __builtin_popcount(psx_mod_read_byte(EXTRA + i));
    return n;
}

int dw_move_equipped(int slot) {
    if (slot < 0 || slot > 2 || !dw_content_registry()) return 0;
    const int m = equip_live(list(), slot);
    if (!m && psx_mod_read_word(EQUIP + 4u * (uint32_t)slot) && !psx_mod_read_byte(LEND))
        equip_set(slot, 0, 0);  /* void: cleared (never while a fight's lend is live) */
    return m;
}

void dw_move_equip_clear(void) {
    for (int s = 0; s < 3; ++s) equip_set(s, 0, 0);
}

#ifdef DW_TEST_HOOKS
uint32_t dw_move_add_test(const char* key, const char* name) {
    if (!dw_content_registry() || !key || !name) return 0;
    const std::string k = key, n = name;
    const size_t at = k.find(":move/");
    if (at == 0 || at == std::string::npos || k.size() == at + 6 || k.size() > CONTENT_KEY_MAX ||
        k.find_first_of(" \t\r\n") != std::string::npos || !k.compare(0, at + 1, "stock:") || n.empty() || n.size() > 20)
        return 0;
    {
        std::lock_guard<std::mutex> lock(g_list_mu);
        if (g_test_moves.size() >= EXTRA_BITS ||
            std::any_of(g_test_moves.begin(), g_test_moves.end(), [&](const auto& m) { return m.first == k; }))
            return 0;
        g_test_moves.push_back({k, n});
    }
    return (uint32_t)list().moves.size() - 1;  /* rebuilt here, on the emulation thread */
}
#endif

/* ---- content_saves.cpp's side (content_saves.h) ------------------------------------------------------------- */
std::vector<std::string> dw_content_learned_keys() {
    std::vector<std::string> out;
    if (!dw_content_registry()) return out;
    const List& l = list();
    for (uint32_t i = DW_MOVE_FIRST_EXTRA; i < l.moves.size(); ++i)
        if (l.moves[i].key && extra_bit(i)) out.push_back(l.keys[i]);
    return out;
}

bool dw_content_learn_key(const std::string& key) {
    if (!dw_content_registry()) return false;
    const List& l = list();
    for (uint32_t i = DW_MOVE_FIRST_EXTRA; i < l.moves.size(); ++i)
        if (l.keys[i] == key) {
            const uint32_t b = i - DW_MOVE_FIRST_EXTRA;
            psx_mod_write_byte(EXTRA + b / 8, (uint8_t)(psx_mod_read_byte(EXTRA + b / 8) | 1u << (b & 7)));
            return true;
        }
    return false;
}

/* No guest call here (a refusal test and a script statement have none to hand): the learner rule gets the rows
 * getOriginalType reads (content_guest_effect_type: the arena's ORIGINAL_TYPES for a stock species, a preloaded mod's
 * patch included; a slot value's type derived as getOriginalType's override answers it), as a record's load and Versus
 * do (content_saves.cpp), so a move the Tech screen and battle learning allow is allowed here too. */
int dw_move_teach_check(const char* key) {
    if (!key || !dw_content_registry()) return DW_TEACH_UNKNOWN;
    const List& l = list();
    const int type = content_guest_effect_type(psx_mod_read_word(PARTNER));
    for (uint32_t i = DW_MOVE_FIRST_EXTRA; i < l.moves.size(); ++i)
        if (l.keys[i] == key && pack_of(l, (int)i))
            return learned(i) ? DW_TEACH_KNOWN : can_learn(l, (int)i, type) ? DW_TEACH_TAUGHT : DW_TEACH_NOT_LEARNER;
    return DW_TEACH_UNKNOWN;
}

int dw_move_teach(const char* key) {
    const int r = dw_move_teach_check(key);
    if (r == DW_TEACH_TAUGHT) dw_content_learn_key(key);
    return r;
}

void dw_content_learned_clear() {
    for (uint32_t i = 0; i < CONTENT_ROWS_LEARNED_EXTRA; ++i) psx_mod_write_byte(EXTRA + i, 0);
    dw_move_equip_clear();  /* the at-rest equips are that save's too */
}

/* ---- the debug side (dw_content.cpp's `content moves`) -------------------------------------------------------- */
/* tickConditions' entry (dw_content.cpp evo_tick), the emulation thread: a queued oracle runs there. */
void dw_moves_tick(CPUState* cpu) {
    for (int s = 0; s < 3; ++s) dw_move_equipped(s);  /* a record an evolution or a script voided is cleared here */
    bool past_only;
    {
        std::lock_guard<std::mutex> lock(g_oracle_mu);
        if (!g_oracle_queued) return;
        past_only = g_oracle_queued == 2;
        g_oracle_queued = 0;
    }
    const std::string r = oracle(cpu, past_only);
    std::lock_guard<std::mutex> lock(g_oracle_mu);
    g_oracle_result = r;
}

/* `content moves`: "moves count <n> pages <p> page <page> label <0|1> learned <bits set past 63>"; `moves oracle`
 * queues the oracle for tickConditions' next entry (`moves past63`: its ids past 63 only); `moves result`:
 * "none", "pending" or its result. */
std::string dw_moves_command(const std::string& verb) {
    if (!dw_content_registry()) return "moves: dw.content is inert this session\n";
    std::lock_guard<std::mutex> lock(g_oracle_mu);
    if (verb == "oracle" || verb == "past63") {
        g_oracle_queued = verb == "oracle" ? 1 : 2;
        g_oracle_result = "pending\n";
        return "queued\n";
    }
    if (verb == "result") return g_oracle_result;
    if (verb == "equipped") {  /* dw_move_equipped's answers, read only (this is the debug thread) */
        std::string r = "equipped";
        for (int s = 0; s < 3; ++s) r += " " + std::to_string(equip_live(list(), s));
        return r + "\n";
    }
    const List& l = list();
    uint32_t set = 0;
    for (uint32_t i = 0; i < CONTENT_ROWS_LEARNED_EXTRA; ++i)
        for (uint8_t b = psx_mod_read_byte(EXTRA + i); b; b &= (uint8_t)(b - 1)) ++set;
    return "moves count " + std::to_string(l.moves.size()) + " pages " + std::to_string(l.pages) + " page " +
           std::to_string(page_of(l)) + " label " + std::to_string(on_label(l) ? 1 : 0) + " learned " +
           std::to_string(set) + "\n";
}

PSX_MOD_CONSTRUCTOR(dw_moves_register) {
    /* The first four words of each function on the stock disc (dw.core patches none of them: gen_content_core.py
     * EXCLUDE takes equipMove's and renderDigimonMoveBox's DIGIMON_DATA sites). */
    static const uint32_t g_tick[] = {0x27BDFFE8u, 0x8382920Au, 0xAFBF0014u, 0xAFB00010u};
    static const uint32_t g_slot[] = {0x8782920Eu, 0x24010001u, 0x2043FF8Du, 0x3C0238E3u};
    static const uint32_t g_equip[] = {0x8782920Eu, 0x27BDFFD8u, 0x2043FF8Du, 0x3C0238E3u};
    static const uint32_t g_selected[] = {0x27BDFFB8u, 0xAFBF003Cu, 0xAFB40038u, 0xAFB30034u};
    static const uint32_t g_box[] = {0x27BDFF88u, 0xAFBF004Cu, 0xAFBE0048u, 0xAFB70044u};
    static const uint32_t g_has[] = {0x04810003u, 0x0004C943u, 0x2482001Fu, 0x0002C943u};
    static const uint32_t g_learn[] = {0x2401002Cu, 0x10810004u, 0x00000000u, 0x24010030u};
    psx_mod_register_function_override("dw.content:tech_tick", FN_TECH_TICK, ov_tick, g_tick, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:tech_slot", FN_TECH_SLOT, ov_slot, g_slot, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:tech_equip", FN_TECH_EQUIP, ov_equip, g_equip, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:tech_selected", FN_TECH_SELECTED, ov_selected, g_selected, 4,
                                       FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:tech_box", FN_TECH_BOX, ov_box, g_box, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:has_move", FN_HAS_MOVE, ov_has, g_has, 4, HAS_CYCLES);
    psx_mod_register_function_override("dw.content:learn_move", FN_LEARN_MOVE, ov_learn, g_learn, 4, LEARN_CYCLES);
    /* Wraps (the original runs through func_override_call_original): FO_CREDIT_SELF. */
    static const uint32_t g_moves_text[] = {0x27BDFFE0u, 0xAFBF0010u, 0x278287BCu, 0x84450000u};
    static const uint32_t g_moves_view[] = {0x27BDFFC0u, 0xAFBF003Cu, 0xAFB40038u, 0xAFB30034u};
    psx_mod_register_function_override("dw.content:moves_text", FN_MOVES_TEXT, ov_moves_text, g_moves_text, 4,
                                       FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:moves_view", FN_MOVES_VIEW, ov_moves_view, g_moves_view, 4,
                                       FO_CREDIT_SELF);
    /* getNumMasteredMoves: a wrap (func_override_call_original); its prologue is stock's. */
    static const uint32_t g_mastered[] = {0x00001021u, 0x00002021u, 0x10000015u, 0x00003821u};
    psx_mod_register_function_override("dw.content:tech_count", FN_MASTERED, ov_mastered, g_mastered, 4,
                                       FO_CREDIT_SELF);
    /* registerBattleData: a wrap; its stock prologue (no mod patches its body: tools/check_mod_collisions.py). */
    static const uint32_t g_register[] = {0x8F829534u, 0x27BDFFE8u, 0x00021980u, 0x3C028013u};
    psx_mod_register_function_override("dw.content:register_battle", FN_REGISTER, ov_register, g_register, 4,
                                       FO_CREDIT_SELF);
    /* battleMoveLearning: its stock prologue (dw.core and dw.vanilla.gameplay patch words further in, which the
     * replacement reads: tools/check_mod_collisions.py ALLOW). Not gated on pack moves: a savestate can carry a lend
     * into a session without them. Its guest calls charge their own cycles. */
    static const uint32_t g_learning[] = {0x27BDFFC8u, 0xAFBF0024u, 0xAFB40020u, 0xAFB3001Cu};
    psx_mod_register_function_override("dw.content:move_learning", FN_BATTLE_LEARNING, ov_battle_learning, g_learning,
                                       4, FO_CREDIT_SELF);
}
