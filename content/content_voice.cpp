/* A pack Digimon's own voice (content_voice.h). */
#include "content_voice.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

extern "C" {
#include "../dw_hook_count.h"
}

namespace {
/* addFileReadRequestSection(path, buffer, offset, sectors, isRunning, callback, param) (src/main/file_queue.c:264). */
int ov_queue(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.voice_queue");
    return 0;
}

/* loadSoundFinishCallback(vabId) (src/main/sound_async.c:99), the file queue's finish callback for a sound read. */
int ov_loaded(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.voice_loaded");
    return 0;
}

/* uploadSoundBuffer(vabId) (src/main/sound_async.c:170). */
int ov_upload(struct CPUState*) {
    DW_HOOK_COUNT("content.hook.voice_upload");
    return 0;
}

#define FN_QUEUE_SECTION 0x800E3AF4u  /* addFileReadRequestSection */
#define FN_SOUND_LOADED 0x800E8C04u   /* loadSoundFinishCallback */
#define FN_SOUND_UPLOAD 0x800E8E4Cu   /* uploadSoundBuffer */
}  // namespace

PSX_MOD_CONSTRUCTOR(content_voice_register) {
    /* Each function's first four words on the stock disc's executable. */
    static const uint32_t g_queue[] = {0x27BDFFA8u, 0xAFBF003Cu, 0xAFB60038u, 0xAFB50034u};
    static const uint32_t g_loaded[] = {0x00802821u, 0x3C04800Fu, 0xAF809360u, 0x08038E49u};
    static const uint32_t g_upload[] = {0x27BDFFD8u, 0xAFBF0020u, 0xAFB3001Cu, 0xAFB20018u};
    psx_mod_register_function_override("dw.content:voice_queue", FN_QUEUE_SECTION, ov_queue, g_queue, 4, 0);
    psx_mod_register_function_override("dw.content:voice_loaded", FN_SOUND_LOADED, ov_loaded, g_loaded, 4, 0);
    psx_mod_register_function_override("dw.content:voice_upload", FN_SOUND_UPLOAD, ov_upload, g_upload, 4, 0);
}
