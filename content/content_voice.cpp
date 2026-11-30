/* A pack Digimon's own voice (content_voice.h). */
#include "content_voice.h"
#include "content_assets.h"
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
#include <vector>

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t PENDING = A + CONTENT_OFF_VOICE_PENDING;  /* u8 [vab 0-9] */
constexpr uint32_t SOUND_BUFFERS = 0x8012BB74u;   /* {u8* buffer +0, i16 vabId +4, i8 isLoading +6} [10] */
constexpr uint32_t VBALL_CHUNKS = 71;            /* VBALL.VHB: 497 sectors, 7 a chunk [disc] */
constexpr uint32_t FIELD_CHUNK = 15;             /* every type outside 1-65 (src/main/sound.c:678-684) */

void log_error(const std::string& s) {
    std::printf("dw.content: ERROR: %s\n", s.c_str());
    std::fflush(stdout);
    psx_mod_counter_add("content.serve.failed", 1);
}

std::string base_name(uint32_t path) {
    std::string s;
    for (uint32_t i = 0; i < 64; ++i) {
        const char c = (char)psx_mod_read_byte(path + i);
        if (!c) break;
        s += c;
    }
    const size_t slash = s.rfind('\\');
    return slash == std::string::npos ? s : s.substr(slash + 1);
}

/* The file of bank `field` in bound slot v's [voice] table, or "" (unbound, a stock key, no table, no such bank). */
std::string voice_file(uint32_t v, bool field, const ContentEntry** entry) try {
    if (!dw_content_ready() || v < CONTENT_N_STOCK || v >= CONTENT_N_ROWS) return "";
    const ContentEntry* e = content_slot_entry((uint8_t)v);
    if (!e) return "";
    const ContentFields f = content_fields(*e);
    const ContentValue* voice = content_field(f, "voice");
    if (!voice || !voice->is_table()) return "";
    const auto it = voice->as_table().find(field ? "field" : "battle");
    if (it == voice->as_table().end() || !it->second.is_string()) return "";
    *entry = e;
    return it->second.as_string().str;
} catch (...) {
    return "";
}

/* Slot v's bytes for bank `field`, padded to the chunk the game reads; false (logged) when its file cannot be served. */
bool voice_bytes(uint32_t v, bool field, std::vector<uint8_t>* out) {
    const ContentEntry* e = nullptr;
    const std::string rel = voice_file(v, field, &e);
    if (!rel.empty() && content_voice_file_bytes(*e, rel, field, out)) return true;
    log_error("value " + std::to_string(v) + (e ? " (" + e->key + ")" : std::string()) + ": its " +
              (field ? "field" : "battle") + " voice '" + rel + "' could not be read or does not fit; that bank gets "
              "what a Digimon with no voice gets (battle chunk 0, field chunk 15)");
    return false;
}

/* Is this VBALL offset bound slot v's sentinel (VBALL_SOUND[v] = v, written by content_assets_fill)? */
int sentinel_slot(uint32_t offset) {
    if (offset % 7) return -1;
    const uint32_t v = offset / 7;
    if (v < CONTENT_N_STOCK || v >= CONTENT_N_ROWS || psx_mod_read_byte(A + CONTENT_OFF_VBALL_SOUND + v) != v)
        return -1;
    const ContentEntry* e = nullptr;
    return voice_file(v, false, &e).empty() ? -1 : (int)v;
}

void write_guest(uint32_t at, const std::vector<uint8_t>& b) {
    for (size_t i = 0; i < b.size(); ++i) psx_mod_write_byte(at + (uint32_t)i, b[i]);
}

/* addFileReadRequestSection(path, buffer, offset, sectors, isRunning, callback, param) (src/main/file_queue.c:264).
 * A VBALL read past the file (a sentinel) becomes chunk 0's, so the CD read stays in the file; the bank it fills
 * (isRunning = &SOUND_BUFFERS[vab].isLoading) is marked with the slot whose bytes it waits for, or cleared. */
int ov_queue(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.voice_queue");
    if (!dw_content_ready() || base_name(cpu->gpr[4]) != "VBALL.VHB") return 0;
    const uint32_t running = psx_mod_read_word(cpu->gpr[29] + 0x10) - (SOUND_BUFFERS + 6);
    const int vab = running % 8 == 0 && running / 8 < 10 ? (int)(running / 8) : -1;
    int slot = -1;
    if (cpu->gpr[6] >= VBALL_CHUNKS * 7) {
        slot = sentinel_slot(cpu->gpr[6]);
        if (slot < 0) log_error("a VBALL read at sector " + std::to_string(cpu->gpr[6]) + ", past the file, names no "
                                "slot's own voice; chunk 0 is read instead");
        cpu->gpr[6] = 0;
        DW_HOOK_COUNT("content.serve.voice_queue_rewrite");
    }
    if (vab >= 0) psx_mod_write_byte(PENDING + (uint32_t)vab, slot < 0 ? 0 : (uint8_t)slot);
    return 0;
} catch (...) {
    return 0;
}

/* The bank's buffer gets slot v's bytes (SOUND_BUFFERS[vab].buffer, what the stock code parses next). */
void serve_bank(uint32_t vab, bool field) {
    const uint8_t v = psx_mod_read_byte(PENDING + vab);
    if (!v) return;
    psx_mod_write_byte(PENDING + vab, 0);
    std::vector<uint8_t> b;
    if (!voice_bytes(v, field, &b)) return;
    write_guest(psx_mod_read_word(SOUND_BUFFERS + vab * 8), b);
    if (field) DW_HOOK_COUNT("content.serve.voice_field");
    else DW_HOOK_COUNT("content.serve.voice_battle");
}

/* loadSoundFinishCallback(vabId) (src/main/sound_async.c:99), the file queue's finish callback for a sound read: the
 * CD read is done and loadSoundCompleteCallback parses the buffer next. */
int ov_loaded(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.voice_loaded");
    if (dw_content_ready() && cpu->gpr[4] >= 4 && cpu->gpr[4] <= 7) serve_bank(cpu->gpr[4], false);
    return 0;
} catch (...) {
    return 0;
}

/* uploadSoundBuffer(vabId) (src/main/sound_async.c:170): after loadVLALL's read, waitForSoundBufferLoading(3). */
int ov_upload(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.voice_upload");
    if (dw_content_ready() && cpu->gpr[4] == 3) serve_bank(3, true);
    return 0;
} catch (...) {
    return 0;
}

#define FN_QUEUE_SECTION 0x800E3AF4u  /* addFileReadRequestSection */
#define FN_SOUND_LOADED 0x800E8C04u   /* loadSoundFinishCallback */
#define FN_SOUND_UPLOAD 0x800E8E4Cu   /* uploadSoundBuffer */
}  // namespace

void content_voice_field_request(uint32_t type) {
    if (!dw_content_ready()) return;
    const ContentEntry* e = nullptr;
    psx_mod_write_byte(PENDING + 3, voice_file(type, true, &e).empty() ? 0 : (uint8_t)type);
}

int content_voice_read_sectors(struct CPUState* cpu) try {
    if (!dw_content_ready()) return 0;
    const std::string name = base_name(cpu->gpr[4]);
    const uint32_t off = cpu->gpr[6], sectors = cpu->gpr[7];
    if (name == "VBALL.VHB" && off >= VBALL_CHUNKS * 7) {
        const int v = sectors == 7 ? sentinel_slot(off) : -1;
        std::vector<uint8_t> b;
        if (v >= 0 && voice_bytes((uint32_t)v, false, &b)) {
            write_guest(cpu->gpr[5], b);
            cpu->gpr[2] = 0;
            DW_HOOK_COUNT("content.serve.voice_battle");
            return 1;
        }
        if (v < 0) log_error("a VBALL read at sector " + std::to_string(off) + ", past the file, names no slot's own "
                             "voice; chunk 0 is read instead");
        cpu->gpr[6] = 0;  /* chunk 0, what a slot with no battle voice reads: the stock body runs */
        return 0;
    }
    if (name == "VLALL.VHB" && sectors == 15 && off == FIELD_CHUNK * 15) {
        const uint8_t v = psx_mod_read_byte(PENDING + 3);
        if (!v) return 0;
        psx_mod_write_byte(PENDING + 3, 0);
        std::vector<uint8_t> b;
        if (!voice_bytes(v, true, &b)) return 0;  /* chunk 15, what a slot with no field voice reads */
        write_guest(cpu->gpr[5], b);
        cpu->gpr[2] = 0;
        DW_HOOK_COUNT("content.serve.voice_field");
        return 1;
    }
    return 0;
} catch (...) {
    return 0;
}

PSX_MOD_CONSTRUCTOR(content_voice_register) {
    /* Each function's first four words on the stock disc's executable. */
    static const uint32_t g_queue[] = {0x27BDFFA8u, 0xAFBF003Cu, 0xAFB60038u, 0xAFB50034u};
    static const uint32_t g_loaded[] = {0x00802821u, 0x3C04800Fu, 0xAF809360u, 0x08038E49u};
    static const uint32_t g_upload[] = {0x27BDFFD8u, 0xAFBF0020u, 0xAFB3001Cu, 0xAFB20018u};
    psx_mod_register_function_override("dw.content:voice_queue", FN_QUEUE_SECTION, ov_queue, g_queue, 4, 0);
    psx_mod_register_function_override("dw.content:voice_loaded", FN_SOUND_LOADED, ov_loaded, g_loaded, 4, 0);
    psx_mod_register_function_override("dw.content:voice_upload", FN_SOUND_UPLOAD, ov_upload, g_upload, 4, 0);
}
