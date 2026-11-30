/* A new game's first partner (content_starter.h). */
#include "content_starter.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

extern "C" {
#include "../dw_hook_count.h"
}

namespace {
/* initializePartner(type, posX, posY, posZ, rotX, rotY, rotZ) (src/main/partner_impl.c:450). */
int ov_init(struct CPUState* cpu) {
    DW_HOOK_COUNT("content.hook.starter_init");
    func_override_call_original(cpu);
    return 1;
}

/* newGameStateMachine() (src/shop/script_menu.c:1144), every frame of Jijimon's questions. */
int ov_questions(struct CPUState* cpu) {
    DW_HOOK_COUNT("content.hook.starter_questions");
    func_override_call_original(cpu);
    return 1;
}

/* newGameScene() (src/main/main.c:3727): a new game's scene starts. */
int ov_scene(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.starter_scene");
    return 0;
}

#define FN_INIT_PARTNER 0x800A442Cu    /* initializePartner */
#define FN_NEW_GAME_STATES 0x8010C7ACu /* newGameStateMachine */
#define FN_NEW_GAME_SCENE 0x800EF1E0u  /* newGameScene */
}  // namespace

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
