/* A new game's first partner (content_starter.h). */
#include "content_starter.h"
#include "content_slots.h"

#include "../dw_guest.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_evolution.h"
extern "C" {
#include "../dw_hook_count.h"
}

#include <cstdio>
#include <cstring>
#include <string>
#include <vector>

int dw_content_bind_key(const std::string& key, std::string* why);              /* dw_content.cpp */
bool dw_content_pack_info(const std::string& key, uint8_t name[21], int* level); /* dw_content.cpp */

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t ST = A + CONTENT_OFF_STARTER_STATE;  /* +0 pending, +1 value, +2 list open, +3 cursor, +4 top row,
                                                           +5 stats pending */
constexpr uint32_t MAIN_STATE = 0x80134EB4u;             /* 0 new game, 1 continue (src/main/main.c:3437) */
constexpr uint32_t PARTNER = 0x801557A8u;                /* PARTNER_ENTITY */
constexpr uint32_t BASE = PARTNER + 0x38;                /* Stats: off, def, speed, brain +0..6; moves[4] +0xC; hp, mp
                                                            +0x10, +0x12; currentHP, currentMP +0x14, +0x16 */
constexpr uint32_t LIFETIME = 0x80138460u + 0x48;        /* PARTNER_PARA.remainingLifetime */
constexpr uint32_t LEARN_MOVE = 0x800E5F14u;             /* learnMove(move) */
constexpr uint32_t GAME_STATE = 0x80134F0Au, IS_SCRIPT_PAUSED = 0x80134FF4u, CURRENT_SCREEN = 0x80134DA8u;
constexpr uint32_t TAMER_STATE = 0x80134C91u;             /* i8 (field_drive's free test) */

const StockCatalog* g_stock;
const ContentRegistry* g_reg;
std::vector<std::string> g_keys;  /* the pack starters by key, for the session (the registry is immutable) */

/* The starter list (Jijimon's second answer opens it when a pack declares a starter). */
constexpr uint32_t SCRIPT_STATE_2 = 0x80134FFAu;   /* newGameStateMachine's state (u16) */
constexpr uint32_t CHANGED = 0x80134EECu;          /* buttons pressed this frame */
constexpr uint32_t DDATA = A + CONTENT_OFF_DIGIMON_DATA;
constexpr uint32_t CLEAR_TEXT = 0x8010CBC4u, DRAW_STRING = 0x8010CF24u;  /* clearTextSubArea, drawString */
constexpr int ROWS = 6, ROW_H = 12, TEXT_V = 0xC0, TEXT_W = 120;  /* six rows (1.5's four starters and the stock two),
                                                                   * put in the text area in two columns of three, so
                                                                   * they stay in v 0xC0-0xE3 (the bottom rows of the
                                                                   * area did not draw) */
/* Where the stock dialogue box sits (screen x 32-290, y 42-100): renderBorderBox takes screen coordinates,
 * renderString coordinates from the screen's centre (160, 120), as in the menus. */
constexpr int BOX_X = 32, BOX_Y = 38, BOX_W = 258, BOX_H = ROWS * ROW_H + 10;
constexpr int LIST_X = BOX_X + 16 - 160, LIST_Y = BOX_Y + 5 - 120;
/* The answered selection's box stays open (state 8/9's next dialogue reuses it; closing it stalls the scene), so the
 * list is drawn over it, nearer in the ordering table. */
constexpr int Z_BOX = 1, Z_TEXT = 0;
constexpr int CONFIRM = 0x40;
constexpr uint32_t UP_KEY = 0x1000, DOWN_KEY = 0x4000;

void log_error(const std::string& s) {
    std::printf("dw.content: ERROR: %s\n", s.c_str());
    std::fflush(stdout);
}

/* The starter entry slot value v is bound to, or nullptr. */
const ContentEntry* starter_entry(uint32_t v) {
    if (v < CONTENT_N_STOCK || v >= CONTENT_N_ROWS) return nullptr;
    const ContentEntry* e = content_slot_entry((uint8_t)v);
    if (!e) return nullptr;
    return content_starter_move(content_fields(*e), g_stock, nullptr) == -2 ? nullptr : e;
}

/* The `stats` table's leaves (content_fields flattens a table field: "stats.hp"), in the order they are written:
 * Stats off, def, speed, brain +0..6, hp, mp +0x10, +0x12 (include/dw/entity.h:63-72). */
constexpr struct { const char* leaf; uint32_t at; } STATS[] = {
    {"stats.off", 0}, {"stats.def", 2}, {"stats.speed", 4}, {"stats.brains", 6}, {"stats.hp", 0x10}, {"stats.mp", 0x12}};

bool has_stats(const ContentFields& f) {
    for (const auto& x : STATS)
        if (content_field(f, x.leaf)) return true;
    return false;
}

/* initializePartner(type, posX, posY, posZ, rotX, rotY, rotZ) (src/main/partner_impl.c:450). A pending choice on a
 * new game (MAIN_STATE 0) puts its value in the type argument, the original runs, then the starter's move and
 * lifespan are written (nothing rewrites them later, GAME.md 3.2) and its stats are left for the VBlank after the
 * intro script (which writes the stock starting stats after this call). */
int ov_init(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.starter_init");
    const ContentEntry* e = nullptr;
    uint32_t v = 0;
    if (dw_content_ready() && psx_mod_read_byte(ST) && psx_mod_read_word(MAIN_STATE) == 0) {
        v = psx_mod_read_byte(ST + 1);
        e = starter_entry(v);
        if (!e) {
            psx_mod_write_byte(ST, 0);  /* setDigimonRaised takes the stock answer too */
            psx_mod_counter_add("content.starter.stale", 1);
            log_error("the chosen starter (value " + std::to_string(v) + ") is no starter now; the new game starts "
                      "with the stock answer's Digimon");
        } else {
            cpu->gpr[4] = v;
        }
    }
    func_override_call_original(cpu);
    if (!e) return 1;
    const ContentFields f = content_fields(*e);
    int slot = -1;
    const int move = content_starter_move(f, g_stock, &slot);
    if (move >= 0 && slot >= 0) {
        psx_mod_write_byte(BASE + 0xC, (uint8_t)(0x2E + slot));
        psx_mod_call_guest(cpu, LEARN_MOVE, cpu->gpr[31], (uint32_t)move, 0, 0, 0);
    }
    const ContentValue* life = content_field(f, "lifespan");
    if (life && life->is_integer()) psx_mod_write_half(LIFETIME, (uint16_t)life->as_integer());
    psx_mod_write_byte(ST + 5, has_stats(f) ? 1 : 0);
    psx_mod_counter_add("content.starter.applied", 1);
    return 1;
} catch (...) {
    return 1;
}

/* One row's name, in the game's encoding, into the guest scratch at `at` (20 bytes and a NUL). */
void row_name(int row, uint32_t at) {
    uint8_t name[21] = {0};
    int level = 0;
    if (row < 2) {
        for (uint32_t i = 0; i < 20; ++i) name[i] = psx_mod_read_byte(DDATA + (row ? 17u : 3u) * CONTENT_STRIDE_DIGIMON_DATA + i);
    } else {
        dw_content_pack_info(g_keys[(size_t)row - 2], name, &level);
    }
    for (uint32_t i = 0; i < 21; ++i) psx_mod_write_byte(at + i, name[i]);
}

/* The list, one frame: Up and Down move (wrapping) and scroll ROWS at a time, X chooses. Stock Agumon and Gabumon are
 * rows 0 and 1: choosing one sets the stock state for it (8 or 9). A pack starter is bound and chosen, and the state
 * stays the stock answer's, so pstat 0xFE keeps Jijimon's answer. Either way the original then runs (states 8/9 write
 * pstat 0xFE and go to 0x11). */
void tick_list(Guest& g) {
    const int n = 2 + (int)g_keys.size();
    int cur = psx_mod_read_byte(ST + 3), top = psx_mod_read_byte(ST + 4);
    const uint32_t in = psx_mod_read_word(CHANGED);
    if (in & UP_KEY) cur = (cur + n - 1) % n, g.sound(2);
    if (in & DOWN_KEY) cur = (cur + 1) % n, g.sound(2);
    if (cur < top) top = cur;
    if (cur >= top + ROWS) top = cur - ROWS + 1;
    psx_mod_write_byte(ST + 3, (uint8_t)cur);
    psx_mod_write_byte(ST + 4, (uint8_t)top);
    if (g.key(CONFIRM)) {
        const int answer = psx_mod_read_byte(ST + 6);
        std::string why;
        if (cur >= 2) {
            const int v = dw_content_bind_key(g_keys[(size_t)cur - 2], &why);
            if (v < 0 || !content_starter_choose((uint32_t)v, &why)) {
                log_error("the starter " + g_keys[(size_t)cur - 2] + " cannot be chosen: " + why);
                g.sound(0xB);
                return;
            }
        }
        psx_mod_write_half(SCRIPT_STATE_2, (uint16_t)(cur == 0 ? 8 : cur == 1 ? 9 : answer));
        psx_mod_write_byte(ST + 2, 0);
        psx_mod_write_byte(ST + 7, 1);  /* answered: the list does not open again in this scene */
        g.sound(3);
        return;
    }
    const uint32_t name = g.scratch + 0x40u;
    g.border(BOX_X, BOX_Y, BOX_W, BOX_H, 0xBEBEBE, 0x3C3C3C, 0x10, 0x28, 0x50, Z_BOX);
    g.call(CLEAR_TEXT, {(int32_t)g.rect(0, 0, TEXT_V, 256, (ROWS + 1) / 2 * ROW_H)});
    for (int r = 0; r < ROWS && top + r < n; ++r) {
        row_name(top + r, name);
        const int u = r / ((ROWS + 1) / 2) * 128, v = TEXT_V + r % ((ROWS + 1) / 2) * ROW_H;  /* u + TEXT_W <= 255 */
        g.call(DRAW_STRING, {(int32_t)name, u, v});
        g.string(top + r == cur ? 3 : 0, LIST_X, LIST_Y + r * ROW_H, TEXT_W, ROW_H, u, v, Z_TEXT, 0);
    }
}

/* newGameStateMachine() (src/shop/script_menu.c:1144), every frame of Jijimon's questions. With a pack starter, his
 * second answer (state 8 or 9, before the original writes pstat 0xFE) opens the list on that answer's Digimon. */
int ov_questions(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.starter_questions");
    if (dw_content_ready() && !g_keys.empty()) {
        const uint16_t st2 = psx_mod_read_half(SCRIPT_STATE_2);
        if (!psx_mod_read_byte(ST + 2) && !psx_mod_read_byte(ST + 7) && (st2 == 8 || st2 == 9)) {
            psx_mod_write_byte(ST + 2, 1);
            psx_mod_write_byte(ST + 3, (uint8_t)(st2 - 8));
            psx_mod_write_byte(ST + 4, 0);
            psx_mod_write_byte(ST + 6, (uint8_t)st2);
            DW_HOOK_COUNT("content.starter.list_opened");
        }
        if (psx_mod_read_byte(ST + 2)) {
            Guest g(cpu);
            tick_list(g);
            return 1;  /* the state waits at 8/9 while the list is open */
        }
    }
    func_override_call_original(cpu);
    return 1;
} catch (...) {
    func_override_call_original(cpu);
    return 1;
}

/* newGameScene() (src/main/main.c:3727): a new game's scene starts, so any earlier choice is dropped. */
int ov_scene(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.starter_scene");
    if (dw_content_ready())
        for (uint32_t i = 0; i < CONTENT_STRIDE_STARTER_STATE; ++i) psx_mod_write_byte(ST + i, 0);
    return 0;
}

#define FN_INIT_PARTNER 0x800A442Cu    /* initializePartner */
#define FN_NEW_GAME_STATES 0x8010C7ACu /* newGameStateMachine */
#define FN_NEW_GAME_SCENE 0x800EF1E0u  /* newGameScene */
}  // namespace

void content_starter_activate(const StockCatalog* stock, const ContentRegistry* reg) {
    g_stock = stock;
    g_reg = reg;
    g_keys.clear();
    if (!reg) return;
    for (const auto& [key, e] : reg->entries)  /* by key; stock Digimon made starters by an override: not yet */
        if (e.pack != "stock" && e.type && !std::strcmp(e.type->type, "digimon") &&
            content_starter_move(content_fields(e), stock, nullptr) != -2)
            g_keys.push_back(key);
}

extern "C" uint32_t content_starter_redirect(uint32_t type) {
    if (!dw_content_ready() || !psx_mod_read_byte(ST) || psx_mod_read_word(MAIN_STATE) != 0) return type;
    psx_mod_write_byte(ST, 0);
    return psx_mod_read_byte(ST + 1);
}

bool content_starter_choose(uint32_t value, std::string* why) {
    if (value && !starter_entry(value)) return *why = "value " + std::to_string(value) + " is no starter", false;
    psx_mod_write_byte(ST, value ? 1 : 0);
    psx_mod_write_byte(ST + 1, (uint8_t)value);
    return true;
}

void content_starter_vblank() try {
    if (!dw_content_ready()) return;
    const uint8_t pending = psx_mod_read_byte(ST + 5);
    if (!pending) return;
    /* 1: the intro has not started; its script runs on screen 238 (the opening) and writes the stock starting stats
     * there (GAME.md 3.2), and between initializePartner and that script the field can look idle (map loading) */
    if (pending == 1) {
        if (psx_mod_read_byte(CURRENT_SCREEN) == 238) psx_mod_write_byte(ST + 5, 2);
        return;
    }
    const uint32_t v = psx_mod_read_word(PARTNER);
    const bool free = (int8_t)psx_mod_read_byte(GAME_STATE) == 0 && psx_mod_read_word(IS_SCRIPT_PAUSED) == 1 &&
                      psx_mod_read_byte(TAMER_STATE) == 0 && psx_mod_read_byte(CURRENT_SCREEN) != 238;
    if (!free) return;
    psx_mod_write_byte(ST + 5, 0);
    const ContentEntry* e = starter_entry(v);
    if (!e) return;
    const ContentFields f = content_fields(*e);
    for (const auto& x : STATS) {
        const ContentValue* n = content_field(f, x.leaf);
        if (n && n->is_integer()) psx_mod_write_half(BASE + x.at, (uint16_t)n->as_integer());
    }
    const ContentValue* hp = content_field(f, "stats.hp");
    const ContentValue* mp = content_field(f, "stats.mp");
    if (hp && hp->is_integer()) psx_mod_write_half(BASE + 0x14, (uint16_t)hp->as_integer());  /* currentHP */
    if (mp && mp->is_integer()) psx_mod_write_half(BASE + 0x16, (uint16_t)mp->as_integer());  /* currentMP */
    psx_mod_counter_add("content.starter.stats", 1);
} catch (...) {
}

PSX_MOD_CONSTRUCTOR(content_starter_register) {
    /* Each function's first four words on the stock disc's executable. */
    static const uint32_t g_init[] = {0x27BDFFD0u, 0xAFBF002Cu, 0xAFB60028u, 0xAFB50024u};
    static const uint32_t g_questions[] = {0x978294CEu, 0x27BDFFE8u, 0x2C410020u, 0x102000DBu};
    static const uint32_t g_scene[] = {0x27BDFFE8u, 0xAFBF0014u, 0xAFB00010u, 0x00008021u};
    psx_mod_register_function_override("dw.content:starter_init", FN_INIT_PARTNER, ov_init, g_init, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:starter_questions", FN_NEW_GAME_STATES, ov_questions, g_questions,
                                       4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:starter_scene", FN_NEW_GAME_SCENE, ov_scene, g_scene, 4, 0);
}
