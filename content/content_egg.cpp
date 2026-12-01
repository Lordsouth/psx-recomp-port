/* A rebirth's egg (content_egg.h). */
#include "content_egg.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

extern "C" {
#include "../dw_hook_count.h"
}

namespace {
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

/* DOOA_getSequenceState(unused, isInitialized) (src/dooa/dooa.c:1745): out of lives it picks eggSlot = rand() % 4. */
int ov_random(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.egg_random");
    return 0;
}

/* initializeReincarnatedPartner(type, ...) (src/main/partner_impl.c:758): the rebirth's partner is made. */
int ov_rebirth(struct CPUState* cpu) {
    DW_HOOK_COUNT("content.hook.egg_rebirth");
    func_override_call_original(cpu);
    return 1;
}

#define FN_EGG_OPEN 0x8007189Cu       /* DOO2_openEggBox (DOO2_REL.BIN) */
#define FN_EGG_INPUT 0x80071934u      /* DOO2_tickEggInput (DOO2_REL.BIN) */
#define FN_EGG_ICONS 0x800708B0u      /* DOO2_renderEggIcons (DOO2_REL.BIN) */
#define FN_EGG_RANDOM 0x80084810u     /* DOOA_getSequenceState (DOOA_REL.BIN) */
#define FN_EGG_REBIRTH 0x800A5198u    /* initializeReincarnatedPartner */
}  // namespace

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
    psx_mod_register_function_override("dw.content:egg_random", FN_EGG_RANDOM, ov_random, g_random, 4, 0);
    psx_mod_register_function_override("dw.content:egg_rebirth", FN_EGG_REBIRTH, ov_rebirth, g_rebirth, 4,
                                       FO_CREDIT_SELF);
}
