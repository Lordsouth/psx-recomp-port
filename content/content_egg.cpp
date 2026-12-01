/* A rebirth's egg (content_egg.h). */
#include "content_egg.h"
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
#include <cstring>
#include <string>
#include <vector>

int dw_content_bind_key(const std::string& key, std::string* why);  /* dw_content.cpp */

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t ST = A + CONTENT_OFF_EGG_STATE;  /* +0 forced, +1 forced index, +2 pending, +3 value, +4 shape;
                                                       +5 box open, +6 cursor, +7 top (the egg box, content_egg.h) */
constexpr uint32_t BABY_TABLE = 0x80134BACu;        /* REINCARNATE_BABY_TYPE, i16[4] */
constexpr int16_t STOCK_BABIES[4] = {1, 15, 29, 43};
constexpr uint32_t SEQ = 0x80087868u;               /* DOOA_REINCARNATION_SEQ: eggSlot +0xE (include/dw/dooa.h) */
constexpr uint32_t LIVES = 0x801557A8u + 0x7C;      /* PARTNER_ENTITY.lives */
constexpr uint32_t LIFETIME = 0x80138460u + 0x48;   /* PARTNER_PARA.remainingLifetime */
constexpr uint32_t RAND = 0x8009127Cu, SET_REINCARNATE_STATS = 0x800A5444u;
constexpr int16_t BOTAMON_STATS[6] = {90, 110, 10, 11, 9, 10};  /* hp, mp, off, def, speed, brains (partner_impl.c:777) */

const StockCatalog* g_stock;
std::vector<std::string> g_eggs;   /* the pack eggs by key (the registry is immutable for the session) */
std::vector<int> g_shapes;         /* each one's egg shape */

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
 * becomes its shape, and a pack egg's baby (bound by key, a reference held until the rebirth has run) takes its
 * shape's row of the table. False (logged) when the index names no egg or its key cannot be bound. */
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
    psx_mod_counter_add("content.egg.picked", 1);
    return true;
}

/* DOO2_openEggBox() (src/doo2/doo2.c:721): MAPHEAD routine 0x1D (src/main/script_interp.c:1765). */
int ov_open(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.egg_open");
    return 0;
}

/* DOO2_tickEggInput() (src/doo2/doo2.c:739): routine 29, every frame of the box (script_interp.c:483). */
int ov_input(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.egg_input");
    return 0;
}

/* DOO2_renderEggIcons() (src/doo2/doo2.c:335): the box's render callback. */
int ov_icons(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.egg_icons");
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
        if (psx_mod_read_byte(ST + 2) && type == v) {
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
            if (life && life->is_integer()) psx_mod_write_half(LIFETIME, (uint16_t)life->as_integer());
            content_slot_ref((uint8_t)v, -1);
            psx_mod_counter_add("content.egg.hatched", 1);
        }
        table_restore();
    } catch (...) {
        if (!called) func_override_call_original(cpu);
    }
    return 1;
}

#define FN_EGG_OPEN 0x8007189Cu       /* DOO2_openEggBox (DOO2_REL.BIN) */
#define FN_EGG_INPUT 0x80071934u      /* DOO2_tickEggInput (DOO2_REL.BIN) */
#define FN_EGG_ICONS 0x800708B0u      /* DOO2_renderEggIcons (DOO2_REL.BIN) */
#define FN_EGG_RANDOM 0x80084810u     /* DOOA_getSequenceState (DOOA_REL.BIN) */
#define FN_EGG_REBIRTH 0x800A5198u    /* initializeReincarnatedPartner */
}  // namespace

void content_egg_activate(const StockCatalog* stock, const ContentRegistry* reg) {
    g_stock = stock;
    g_eggs.clear();
    g_shapes.clear();
    if (!reg) return;
    for (const auto& [key, e] : reg->entries) {  /* by key; stock Digimon made eggs by an override: not yet */
        if (e.pack == "stock" || !e.type || std::strcmp(e.type->type, "digimon")) continue;
        const ContentFields f = content_fields(e);
        const ContentValue* egg = content_field(f, "egg");
        if (!egg || (egg->is_boolean() && !egg->as_boolean()) || (!egg->is_boolean() && !egg->is_table())) continue;
        const ContentValue* shape = table_field(egg, "shape");
        g_eggs.push_back(key);
        g_shapes.push_back(shape && shape->is_integer() ? (int)shape->as_integer() : 0);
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
    psx_mod_register_function_override("dw.content:egg_open", FN_EGG_OPEN, ov_open, g_open, 4, 0);
    psx_mod_register_function_override("dw.content:egg_input", FN_EGG_INPUT, ov_input, g_input, 4, 0);
    psx_mod_register_function_override("dw.content:egg_icons", FN_EGG_ICONS, ov_icons, g_icons, 4, 0);
    psx_mod_register_function_override("dw.content:egg_random", FN_EGG_RANDOM, ov_random, g_random, 4, FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:egg_rebirth", FN_EGG_REBIRTH, ov_rebirth, g_rebirth, 4,
                                       FO_CREDIT_SELF);
}
