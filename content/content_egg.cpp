/* A rebirth's egg (content_egg.h). */
#include "content_egg.h"
#include "content_icons.h"
#include "content_slots.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

#include "../dw_guest.h"
#include "dw_content_layout.inc"
#include "../dw_evolution.h"
extern "C" {
#include "../dw_hook_count.h"
}

#include <cstdio>
#include <filesystem>
#include <cstring>
#include <string>
#include <vector>

int dw_content_bind_key(const std::string& key, std::string* why);              /* dw_content.cpp */
bool dw_content_pack_info(const std::string& key, uint8_t name[21], int* level); /* dw_content.cpp */

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t ST = A + CONTENT_OFF_EGG_STATE;  /* +0 forced, +1 forced index, +2 pending (1 the pick,
                                                       2 its lifespan after the rebirth), +3 value, +4 shape;
                                                       +5 box open, +6 cursor, +7 top (the egg box, content_egg.h);
                                                       +8 the picked pack egg's index + 1 (its texture) */
constexpr uint32_t BABY_TABLE = 0x80134BACu;        /* REINCARNATE_BABY_TYPE, i16[4] */
constexpr int16_t STOCK_BABIES[4] = {1, 15, 29, 43};
constexpr uint32_t SEQ = 0x80087868u;               /* DOOA_REINCARNATION_SEQ: eggSlot +0xE (include/dw/dooa.h) */
constexpr uint32_t LIVES = 0x801557A8u + 0x7C;      /* PARTNER_ENTITY.lives */
constexpr uint32_t LIFETIME = 0x80138460u + 0x48;   /* PARTNER_PARA.remainingLifetime */
constexpr uint32_t PARTNER_STATE = 0x80134C5Bu;     /* u8: 8 partnerTickDying, 14 partnerTickDying2 */
constexpr uint32_t GAME_STATE = 0x80134F0Au, IS_SCRIPT_PAUSED = 0x80134FF4u, TAMER_STATE = 0x80134C91u;
constexpr uint32_t PARTNER_TYPE = 0x801557A8u;      /* PARTNER_ENTITY's type (its first word) */
constexpr uint32_t RAND = 0x8009127Cu, SET_REINCARNATE_STATS = 0x800A5444u;
constexpr int16_t BOTAMON_STATS[6] = {90, 110, 10, 11, 9, 10};  /* hp, mp, off, def, speed, brains (partner_impl.c:777) */

/* The egg box (DOO2_REL.BIN; GAME.md 8.8), while pack eggs exist: every egg, four icons at a time. */
constexpr uint32_t UI_BOX_STATE3 = 0x8013D390u + 3 * 0x24 + 0x12;  /* UI_BOX_DATA[3].state (include/dw/ui.h) */
constexpr uint32_t BOX_CLOSE_RECT = 0x80134BA4u;                   /* MAIN_D_80134BA4, the RECT the box closes to */
constexpr uint32_t ICON_SPRITE = 0x80071A9Cu, CURSOR_SPRITE = 0x80071AC0u;  /* GsSPRITE: x +4, u +0xE, v +0xF,
                                                                               cx +0x10, cy +0x12 */
/* A pack egg's looks in VRAM (docs/CONTENT.md "egg"). Icon slot s (0-3, the egg's index mod 4): pixels (576 + 8s, 336)
 * 8 x 32, CLUT (608, 336 + s), inside the block x 576-650, y 256-435 that is the menu's scratch (INTERNALS 3.6; 1.5's
 * own TAMA.TIM reaches y 399), drawn as u 32s, v 80 of the icon sprite's tpage (576, 256). The hatching egg's texture:
 * TAMA's art (576, 256) 24 x 80 and its shape's CLUT row (128, 488 + shape), which every rebirth's TAMA.TIM reloads. */
constexpr uint32_t ICON_SLOT_X = 576, ICON_SLOT_Y = 336, ICON_CLUT_X = 608, TAMA_X = 576, TAMA_Y = 256;
constexpr uint32_t TAMA_CLUT_X = 128, TAMA_CLUT_Y = 488;
constexpr uint32_t EGG_ICONS = 0x80134BA0u;                        /* u8[4]: each stock egg's icon */
constexpr uint32_t ACTIVE_OT = 0x80134ED0u;                        /* ACTIVE_ORDERING_TABLE (GsOT*) */
constexpr uint32_t GS_SORT_SPRITE = 0x80096F90u, REMOVE_BOX = 0x800C31FCu;
constexpr uint32_t CHANGED = 0x80134EECu;                          /* buttons pressed this frame */
constexpr uint32_t SPARKLE = SEQ + 0x3C;                           /* DOOA_REINCARNATION_SEQ.sparkleIndex */
constexpr uint32_t LEFT_KEY = 0x8000, RIGHT_KEY = 0x2000;
constexpr uint32_t CONFIRM = 0x40;
constexpr uint32_t DDATA = A + CONTENT_OFF_DIGIMON_DATA;
constexpr uint32_t CLEAR_TEXT = 0x8010CBC4u, DRAW_STRING = 0x8010CF24u;  /* clearTextSubArea, drawString */
constexpr int NAME_V = 0xC0, NAME_W = 120, NAME_X = 100 - 160, NAME_Y = 111 - 120;  /* under the icons, in the box */

const StockCatalog* g_stock;
std::vector<std::string> g_eggs;   /* the pack eggs by key (the registry is immutable for the session) */
std::vector<int> g_shapes;         /* each one's egg shape */
struct EggLook {                   /* a pack egg's texture and icon, read at activation (empty when it has none) */
    std::vector<uint16_t> tex_px, tex_clut, icon_px, icon_clut;
};
std::vector<EggLook> g_looks;      /* one per pack egg */

void log_error(const std::string& s) {
    std::printf("dw.content: ERROR: %s\n", s.c_str());
    std::fflush(stdout);
}

const ContentValue* table_field(const ContentValue* v, const char* k) {
    if (!v || !v->is_table()) return nullptr;
    const auto it = v->as_table().find(k);
    return it == v->as_table().end() ? nullptr : &it->second;
}

/* Puts the table back to stock, writing only the rows that differ (a no-op on stock). */
void table_restore() {
    for (uint32_t i = 0; i < 4; ++i)
        if ((int16_t)psx_mod_read_half(BABY_TABLE + 2 * i) != STOCK_BABIES[i])
            psx_mod_write_half(BABY_TABLE + 2 * i, (uint16_t)STOCK_BABIES[i]);
}

/* Egg `index` of the rebirth's list (0-3 the stock eggs, then the pack eggs by key) is the one that hatches: eggSlot
 * becomes its shape, and a pack egg's baby (bound by key; while +2 is 1 dw_content.cpp's scan_refs holds it, the +1 here
 * covers the frames before the next sweep) takes its shape's row of the table. False (logged) when the index names no egg or its key cannot be bound. */
bool apply_pick(uint32_t index) {
    table_restore();
    psx_mod_write_byte(ST + 2, 0);
    if (index < 4) {
        psx_mod_write_half(SEQ + 0xE, (uint16_t)index);
        return true;
    }
    if (index - 4 >= g_eggs.size()) {
        psx_mod_counter_add("content.egg.stale", 1);
        log_error("egg " + std::to_string(index) + " is no egg now; the stock pick hatches");
        return false;
    }
    std::string why;
    const std::string& key = g_eggs[index - 4];
    const int v = dw_content_bind_key(key, &why);
    if (v < 0) {
        psx_mod_counter_add("content.egg.stale", 1);
        log_error("the egg " + key + " cannot hatch: " + why + "; the stock pick hatches");
        return false;
    }
    const int shape = g_shapes[index - 4];
    content_slot_ref((uint8_t)v, 1);
    psx_mod_write_half(BABY_TABLE + 2u * (uint32_t)shape, (uint16_t)v);
    psx_mod_write_half(SEQ + 0xE, (uint16_t)shape);
    psx_mod_write_byte(ST + 2, 1);
    psx_mod_write_byte(ST + 3, (uint8_t)v);
    psx_mod_write_byte(ST + 4, (uint8_t)shape);
    psx_mod_write_byte(ST + 8, (uint8_t)(index - 3));  /* which pack egg, + 1 (0: none, as a state from before
                                                           Phase C has it): its texture at the rebirth's start */
    psx_mod_counter_add("content.egg.picked", 1);
    return true;
}

constexpr size_t MAX_PACK_EGGS = 252;  /* 4 + 252 indices fit EGG_STATE's bytes */

int n_eggs() { return 4 + (int)g_eggs.size(); }

/* The box's state is usable: pack eggs here and a cursor and window inside this session's list (a state brought from
 * other packs may carry neither); else the box state is dropped and stock runs. */
bool box_ok() {
    const int n = n_eggs(), cur = psx_mod_read_byte(ST + 6), top = psx_mod_read_byte(ST + 7);
    if (!g_eggs.empty() && cur < n && top <= cur && top + 4 <= n) return true;
    psx_mod_write_byte(ST + 5, 0);
    return false;
}
int shape_of(int index) { return index < 4 ? index : g_shapes[(size_t)index - 4]; }

/* DOO2_openEggBox() (src/doo2/doo2.c:721): MAPHEAD routine 0x1D (src/main/script_interp.c:1765). With pack eggs, the
 * stock box opens as it is and the list starts on the first egg. */
int ov_open(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.egg_open");
    if (!dw_content_ready() || g_eggs.empty()) return 0;
    func_override_call_original(cpu);
    psx_mod_write_byte(ST + 5, 1);
    psx_mod_write_byte(ST + 6, 0);
    psx_mod_write_byte(ST + 7, 0);
    return 1;
} catch (...) {
    return 1;
}

/* DOO2_tickEggInput() (src/doo2/doo2.c:739): routine 29, every frame of the box (script_interp.c:483); it returns 1
 * once the box has closed. With pack eggs: Left and Right move over every egg and wrap, the window of four scrolls,
 * eggSlot follows the egg's shape, and X picks it (apply_pick) and closes the box as stock does. */
int ov_input(struct CPUState* cpu) {
    DW_HOOK_COUNT("content.hook.egg_input");
    bool acted = false;
    try {
    const uint8_t box = psx_mod_read_byte(ST + 5);
    if (!dw_content_ready() || !box || !box_ok()) return 0;
    cpu->gpr[2] = 0;
    if ((int16_t)psx_mod_read_half(SPARKLE) != 0) return 1;
    if ((int16_t)psx_mod_read_half(UI_BOX_STATE3) == 0) {
        psx_mod_write_byte(ST + 5, 0);
        cpu->gpr[2] = 1;
        return 1;
    }
    if (box == 2) return 1;  /* picked: the box is closing */
    acted = true;            /* from here a throw must not let stock run the same frame */
    Guest g(cpu);
    const int n = n_eggs();
    int cur = psx_mod_read_byte(ST + 6), top = psx_mod_read_byte(ST + 7);
    const uint32_t in = psx_mod_read_word(CHANGED);
    if (in & RIGHT_KEY) cur = (cur + 1) % n, g.sound(2);
    if (in & LEFT_KEY) cur = (cur + n - 1) % n, g.sound(2);
    if (cur < top) top = cur;
    if (cur >= top + 4) top = cur - 3;
    psx_mod_write_byte(ST + 6, (uint8_t)cur);
    psx_mod_write_byte(ST + 7, (uint8_t)top);
    psx_mod_write_half(SEQ + 0xE, (uint16_t)shape_of(cur));
    if (in & CONFIRM) {      /* an edge, as stock's (doo2.c:763): an X held while the box opened does not pick */
        apply_pick((uint32_t)cur);
        const uint32_t rect = g.rect(0, 0, 0, 0, 0);
        for (uint32_t i = 0; i < 8; i += 2) psx_mod_write_half(rect + i, psx_mod_read_half(BOX_CLOSE_RECT + i));
        g.call(REMOVE_BOX, {3, (int32_t)rect});
        g.sound(3);
        psx_mod_write_byte(ST + 5, 2);
    }
    return 1;
    } catch (...) {
        if (acted) psx_mod_write_byte(ST + 5, 2);
        return acted ? 1 : 0;
    }
}

/* One egg's Digimon name, in the game's encoding, into the guest at `at`. */
void egg_name(int index, uint32_t at) {
    uint8_t name[21] = {0};
    int level = 0;
    if (index < 4) {
        for (uint32_t i = 0; i < 20; ++i)
            name[i] = psx_mod_read_byte(DDATA + (uint32_t)STOCK_BABIES[index] * CONTENT_STRIDE_DIGIMON_DATA + i);
    } else {
        dw_content_pack_info(g_eggs[(size_t)index - 4], name, &level);
    }
    for (uint32_t i = 0; i < 21; ++i) psx_mod_write_byte(at + i, name[i]);
}

/* DOO2_renderEggIcons() (src/doo2/doo2.c:335): the box's render callback. With pack eggs: the window's four eggs,
 * each its own icon (`[egg] icon`, from VRAM slot index mod 4) or its shape's (EGG_ICONS[shape], CLUT row 492 + shape),
 * the cursor over the picked one, and the picked egg's Digimon named under them (two pack eggs can share a shape). */
int ov_icons(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.egg_icons");
    if (!dw_content_ready() || !psx_mod_read_byte(ST + 5) || !box_ok()) return 0;
    Guest g(cpu);
    const int n = n_eggs(), cur = psx_mod_read_byte(ST + 6), top = psx_mod_read_byte(ST + 7);
    const uint32_t ot = psx_mod_read_word(ACTIVE_OT);
    for (int k = 0; k < 4 && top + k < n; ++k) {
        const int idx = top + k, shape = shape_of(idx);
        const EggLook* look = idx >= 4 && !g_looks[(size_t)idx - 4].icon_px.empty() ? &g_looks[(size_t)idx - 4] : nullptr;
        psx_mod_write_half(ICON_SPRITE + 4, (uint16_t)(k * 36 - 54));
        if (look) {  /* written every frame it is drawn: a savestate or another menu's use of the block cannot stale it */
            const uint32_t s = (uint32_t)idx % 4;
            psx_mod_vram_write(ICON_SLOT_X + 8 * s, ICON_SLOT_Y, 8, 32, look->icon_px.data());
            psx_mod_vram_write(ICON_CLUT_X, ICON_SLOT_Y + s, 16, 1, look->icon_clut.data());
            psx_mod_write_byte(ICON_SPRITE + 0xE, (uint8_t)(32 * s));
            psx_mod_write_byte(ICON_SPRITE + 0xF, (uint8_t)(ICON_SLOT_Y - TAMA_Y));
            psx_mod_write_half(ICON_SPRITE + 0x10, (uint16_t)ICON_CLUT_X);
            psx_mod_write_half(ICON_SPRITE + 0x12, (uint16_t)(ICON_SLOT_Y + s));
        } else {
            psx_mod_write_byte(ICON_SPRITE + 0xE, (uint8_t)(psx_mod_read_byte(EGG_ICONS + (uint32_t)shape) * 32 + 96));
            psx_mod_write_byte(ICON_SPRITE + 0xF, 0);
            psx_mod_write_half(ICON_SPRITE + 0x10, (uint16_t)TAMA_CLUT_X);
            psx_mod_write_half(ICON_SPRITE + 0x12, (uint16_t)(492 + shape));
        }
        g.call(GS_SORT_SPRITE, {(int32_t)ICON_SPRITE, (int32_t)ot, 1});
    }
    psx_mod_write_byte(ICON_SPRITE + 0xF, 0);  /* stock's v and cx back: a frame drawn by stock finds its sprite */
    psx_mod_write_half(ICON_SPRITE + 0x10, (uint16_t)TAMA_CLUT_X);
    psx_mod_write_half(CURSOR_SPRITE + 4, (uint16_t)((cur - top) * 36 - 54));
    g.call(GS_SORT_SPRITE, {(int32_t)CURSOR_SPRITE, (int32_t)ot, 1});
    const uint32_t name = g.scratch + 0x40u;
    egg_name(cur, name);
    g.call(CLEAR_TEXT, {(int32_t)g.rect(0, 0, NAME_V, NAME_W, 12)});
    g.call(DRAW_STRING, {(int32_t)name, 0, NAME_V});
    g.string(3, NAME_X, NAME_Y, NAME_W, 12, 0, NAME_V, 0, 0);
    cpu->gpr[2] = 0;
    return 1;
} catch (...) {
    return 0;
}

/* DOOA_getSequenceState(unused, isInitialized) (src/dooa/dooa.c:1745). Its first call (isInitialized 0) is the
 * rebirth's start, on both routes after any egg box (GAME.md 8.8) and before the hatch reads the table: out of lives
 * it picks eggSlot = rand() % 4. With pack eggs, a forced egg (`content slot egg`) or, out of lives, one more rand()
 * over every egg decides here; a natural death's box has already picked. */
int ov_random(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.egg_random");
    if (!dw_content_ready() || (int16_t)cpu->gpr[5] != 0) return 0;
    func_override_call_original(cpu);
    if (psx_mod_read_byte(ST)) {
        psx_mod_write_byte(ST, 0);
        apply_pick(psx_mod_read_byte(ST + 1));
    } else if (!g_eggs.empty() && (int8_t)psx_mod_read_byte(LIVES) == 0) {
        const uint32_t r = psx_mod_call_guest(cpu, RAND, cpu->gpr[31], 0, 0, 0, 0);
        apply_pick(r % (uint32_t)(4 + g_eggs.size()));
        psx_mod_counter_add("content.egg.drawn", 1);
    }
    /* the pick is final here on both routes, and TAMA.TIM loaded in the dissolve before it: a pack egg's texture */
    const uint32_t i = psx_mod_read_byte(ST + 8) - 1u;  /* 0 wraps past g_looks: none */
    if (psx_mod_read_byte(ST + 2) == 1 && i < g_looks.size() && !g_looks[i].tex_px.empty()) {
        psx_mod_vram_write(TAMA_X, TAMA_Y, 24, 80, g_looks[i].tex_px.data());
        psx_mod_vram_write(TAMA_CLUT_X, TAMA_CLUT_Y + psx_mod_read_byte(ST + 4), 16, 1, g_looks[i].tex_clut.data());
    }
    return 1;
} catch (...) {
    return 1;  /* the original ran first */
}

/* initializeReincarnatedPartner(type, ...) (src/main/partner_impl.c:758): the rebirth's partner is made. For a picked
 * pack egg's baby, then: setReincarnateStats with its stats or Botamon's (the natural-death inheritance and
 * IS_NATURAL_DEATH stay stock's), its lifespan; and the table goes back to stock on every rebirth. */
int ov_rebirth(struct CPUState* cpu) {
    DW_HOOK_COUNT("content.hook.egg_rebirth");
    bool called = false;
    try {
        const uint32_t type = cpu->gpr[4];
        func_override_call_original(cpu);
        called = true;
        if (!dw_content_ready()) return 1;
        const uint32_t v = psx_mod_read_byte(ST + 3);
        if (psx_mod_read_byte(ST + 2) == 1 && type == v) {
            psx_mod_write_byte(ST + 2, 0);
            const ContentEntry* e = content_slot_entry((uint8_t)v);
            const ContentFields f = e ? content_fields(*e) : ContentFields{};
            static const char* const LEAF[6] = {"stats.hp", "stats.mp", "stats.off", "stats.def", "stats.speed",
                                                "stats.brains"};
            int16_t st[6];
            for (int i = 0; i < 6; ++i) {
                const ContentValue* n = content_field(f, LEAF[i]);
                st[i] = n && n->is_integer() ? (int16_t)n->as_integer() : BOTAMON_STATS[i];
            }
            Guest(cpu).call(SET_REINCARNATE_STATS, {st[0], st[1], st[2], st[3], st[4], st[5]});
            const ContentValue* life = content_field(f, "lifespan");
            if (life && life->is_integer()) {
                psx_mod_write_half(LIFETIME, (uint16_t)life->as_integer());
                psx_mod_write_byte(ST + 2, 2);  /* the sequence's end writes 360 over it: content_egg_vblank */
            }
            content_slot_ref((uint8_t)v, -1);
            psx_mod_counter_add("content.egg.hatched", 1);
        }
        table_restore();
    } catch (...) {
        if (!called) func_override_call_original(cpu);
        try {
            table_restore();
        } catch (...) {
        }
    }
    return 1;
}

#define FN_EGG_OPEN 0x8007189Cu       /* DOO2_openEggBox (DOO2_REL.BIN) */
#define FN_EGG_INPUT 0x80071934u      /* DOO2_tickEggInput (DOO2_REL.BIN) */
#define FN_EGG_ICONS 0x800708B0u      /* DOO2_renderEggIcons (DOO2_REL.BIN) */
#define FN_EGG_RANDOM 0x80084810u     /* DOOA_getSequenceState (DOOA_REL.BIN) */
#define FN_EGG_REBIRTH 0x800A5198u    /* initializeReincarnatedPartner */
}  // namespace

/* The death sequence ends by writing remainingLifetime 360 (partner.c:674 and :811, after the rebirth): once the partner
 * has left both dying states and the field is free, the hatched egg's lifespan goes back in. */
void content_egg_vblank() try {
    if (!dw_content_ready() || psx_mod_read_byte(ST + 2) != 2) return;
    const uint8_t state = psx_mod_read_byte(PARTNER_STATE);
    if (state == 8 || state == 14) return;
    if ((int8_t)psx_mod_read_byte(GAME_STATE) != 0 || psx_mod_read_word(IS_SCRIPT_PAUSED) != 1 ||
        psx_mod_read_byte(TAMER_STATE) != 0)
        return;
    psx_mod_write_byte(ST + 2, 0);
    const uint8_t v = psx_mod_read_byte(ST + 3);
    if (psx_mod_read_word(PARTNER_TYPE) != v) return;
    const ContentEntry* e = content_slot_entry(v);
    const ContentValue* life = e ? content_field(content_fields(*e), "lifespan") : nullptr;
    if (life && life->is_integer()) psx_mod_write_half(LIFETIME, (uint16_t)life->as_integer());
} catch (...) {
}

void content_egg_reset() try {
    table_restore();
    for (uint32_t i = 0; i < CONTENT_STRIDE_EGG_STATE; ++i) psx_mod_write_byte(ST + i, 0);
} catch (...) {
}

void content_egg_activate(const StockCatalog* stock, const ContentRegistry* reg) {
    g_stock = stock;
    g_eggs.clear();
    g_shapes.clear();
    g_looks.clear();
    if (!reg) return;
    for (const auto& [key, e] : reg->entries) {  /* by key; stock Digimon made eggs by an override: not yet */
        if (e.pack == "stock" || !e.type || std::strcmp(e.type->type, "digimon")) continue;
        const ContentFields f = content_fields(e);
        const ContentValue* egg = content_field(f, "egg");
        if (!egg || (egg->is_boolean() && !egg->as_boolean()) || (!egg->is_boolean() && !egg->is_table())) continue;
        const ContentValue* shape = table_field(egg, "shape");
        if (g_eggs.size() == MAX_PACK_EGGS) {  /* ponytail: u8 indices in EGG_STATE; u16 fields if lists grow */
            log_error("more than " + std::to_string(MAX_PACK_EGGS) + " pack eggs: " + key + " and the rest are not eggs");
            break;
        }
        g_eggs.push_back(key);
        g_shapes.push_back(shape && shape->is_integer() ? (int)shape->as_integer() : 0);
        EggLook look;  /* the files were checked at load (content_registry.cpp); one that changed since is skipped */
        const std::string dir = content_asset_folder(*reg, e, "egg");
        for (const bool tex : {true, false}) {
            const ContentValue* f = table_field(egg, tex ? "texture" : "icon");
            if (!f || !f->is_string() || dir.empty()) continue;
            const uint32_t w = tex ? 96 : 32, h = tex ? 80 : 32;
            const std::vector<uint8_t> b = content_file_head(
                std::filesystem::u8path(dir) / std::filesystem::u8path(f->as_string().str),
                tex ? CONTENT_EGG_TEXTURE_TIM : CONTENT_EGG_ICON_TIM);
            if (!content_tim4_problem(b.data(), b.size(), w, h).empty()) {
                log_error(key + "'s egg " + (tex ? "texture" : "icon") + " changed since the packs were checked; its "
                          "shape's stock one is drawn");
                continue;
            }
            std::vector<uint16_t> clut(16), px(w * h / 4);
            for (size_t k = 0; k < clut.size(); ++k) clut[k] = (uint16_t)(b[20 + 2 * k] | b[21 + 2 * k] << 8);
            for (size_t k = 0; k < px.size(); ++k) px[k] = (uint16_t)(b[64 + 2 * k] | b[65 + 2 * k] << 8);
            (tex ? look.tex_clut : look.icon_clut) = std::move(clut);
            (tex ? look.tex_px : look.icon_px) = std::move(px);
        }
        g_looks.push_back(std::move(look));
    }
}

bool content_egg_force(const std::string& key, std::string* why) {
    if (key == "off") {
        psx_mod_write_byte(ST, 0);
        return true;
    }
    for (size_t i = 0; i < g_eggs.size(); ++i)
        if (g_eggs[i] == key) {
            psx_mod_write_byte(ST, 1);
            psx_mod_write_byte(ST + 1, (uint8_t)(4 + i));
            return true;
        }
    return *why = key + " is no pack egg", false;
}

PSX_MOD_CONSTRUCTOR(content_egg_register) {
    /* Each function's first four words on the stock disc, in its overlay or the executable; no other overlay loaded
     * at the same address holds them (checked over every *_REL.BIN). */
    static const uint32_t g_open[] = {0x27BDFFD0u, 0xAFBF0020u, 0x2782906Cu, 0x84450000u};
    static const uint32_t g_input[] = {0x27BDFFE0u, 0xAFBF0014u, 0xAFB00010u, 0x27829078u};
    static const uint32_t g_icons[] = {0x27BDFFD0u, 0xAFBF0020u, 0xAFB3001Cu, 0xAFB20018u};
    static const uint32_t g_random[] = {0x27BDFFE8u, 0xAFBF0014u, 0xAFB00010u, 0x3C018008u};
    static const uint32_t g_rebirth[] = {0x27BDFFC8u, 0xAFBF0034u, 0xAFB60030u, 0xAFB5002Cu};
    psx_mod_register_function_override("dw.content:egg_open", FN_EGG_OPEN, ov_open, g_open, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:egg_input", FN_EGG_INPUT, ov_input, g_input, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:egg_icons", FN_EGG_ICONS, ov_icons, g_icons, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:egg_random", FN_EGG_RANDOM, ov_random, g_random, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:egg_rebirth", FN_EGG_REBIRTH, ov_rebirth, g_rebirth, 4,
                                       FO_CREDIT_SELF);
}
