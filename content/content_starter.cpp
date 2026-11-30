/* A new game's first partner (content_starter.h). */
#include "content_starter.h"
#include "content_slots.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_evolution.h"
extern "C" {
#include "../dw_hook_count.h"
}

#include <cstdio>
#include <string>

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

/* newGameStateMachine() (src/shop/script_menu.c:1144), every frame of Jijimon's questions. */
int ov_questions(struct CPUState* cpu) {
    DW_HOOK_COUNT("content.hook.starter_questions");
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

void content_starter_activate(const StockCatalog* stock) { g_stock = stock; }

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
