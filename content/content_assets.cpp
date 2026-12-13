/* What a bound slot species needs to be drawn and named (content_assets.h; docs/INTERNALS.md 3.6, "Models, textures
 * and voices").
 *
 * WHERE THE READS ARE ANSWERED (decomp src/main/model.c, file.c, file_queue.c). The game builds a species' model path
 * as "CHDAT\MMD<type/30>\<name>.MMD", name from MMD_NAMES[type], and its texture as 9 sectors of ALLTIM.TIM at
 * type * 9:
 *   - loadMMD (NPC, partner, Tamer): loadDigimonTexture -> readFileSectors; lookupFileSize, then readFile;
 *   - loadMMDAsync (the evolution scene, the egg): readFileSectors, then addFileReadRequestPath, whose queue finds the
 *     file by its ISO path (CdSearchFile), and lookupFileSize for the size applyMMD copies;
 *   - applyMMD reads nothing for the partner (it copies what loadMMDAsync read); its NPC branch reads .TMD/.MTN
 *     files no caller asks for (both callers pass 3).
 * So the overrides sit on those four callees, which no core patch touches, rather than on the four loaders, which
 * carry the core's MMD_NAMES retargets and ceilings. Every one declines unless the read is a bound slot species':
 *   - a model path whose folder digit is 6-8 (only types 180-254 give one) and whose name is a bound value's name row
 *     in that range (the stock lender's name for a stock:model key, "P<value>" for a pack file);
 *   - ALLTIM.TIM, 9 sectors at value * 9, value bound.
 * The read is instant. The async request's one completion flag, *isRunning, is cleared as the queue clears it after
 * the CD read (tickFileReadQueue), and nothing is queued. A request with a completion callback is declined: no caller
 * makes one for a model.
 *
 * The bytes: a stock:model key reads the lender's MMD from the disc (psx_mod_read_disc_file, its own ISO path), a
 * stock:texture key the lender's ALLTIM row (9 sectors at its extent), a file the pack's file. */
#include "content_assets.h"
#include "content_maps.h"
#include "content_slots.h"
#include "content_voice.h"

#include "cpu_state.h"
#include "func_override.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_evolution.h"
extern "C" {
#include "../dw_hook_count.h"
}

#include <algorithm>
#include <cctype>
#include <climits>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <map>

namespace {
namespace fs = std::filesystem;

constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t ROW = CONTENT_TEXTURE_ROW;     /* one ALLTIM row (content_registry.h) */
constexpr uint32_t MODEL_MAX = CONTENT_MODEL_MAX;  /* the partner buffer */
constexpr uint32_t MAP_DIGIMON_TABLE = 0x8013CB50u;  /* MapDigimonEntity[8], 0xC4 B, int16 typeId at +0 */
const std::string STOCK_MODEL = "stock:model/", STOCK_TEXTURE = "stock:texture/", STOCK_VOICE = "stock:voice/";

const StockCatalog* g_stock;
const ContentRegistry* g_reg;
int32_t g_place_from = -1, g_place_to = -1;  /* debug only (content_assets_place) */
int32_t g_house_from = -1, g_house_to = -1;  /* content_assets_house_place */

void log_line(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

void fill_bytes(uint32_t at, uint8_t b, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(at + i, b);
}

void copy_guest(uint32_t dst, uint32_t src, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i) psx_mod_write_byte(dst + i, psx_mod_read_byte(src + i));
}

void write_guest(uint32_t at, const std::vector<uint8_t>& b) {
    size_t i = 0;
    if (!(at & 3))
        for (; i + 4 <= b.size(); i += 4)
            psx_mod_write_word(at + (uint32_t)i, b[i] | b[i + 1] << 8 | b[i + 2] << 16 | (uint32_t)b[i + 3] << 24);
    for (; i < b.size(); ++i) psx_mod_write_byte(at + (uint32_t)i, b[i]);
}

std::string guest_str(uint32_t at, size_t max) {
    std::string s;
    for (size_t i = 0; i < max; ++i) {
        const char c = (char)psx_mod_read_byte(at + (uint32_t)i);
        if (!c) break;
        s += c;
    }
    return s;
}

bool is(const ContentValue* v, const std::string& prefix) {
    return v && v->is_string() && !v->as_string().str.compare(0, prefix.size(), prefix);
}

/* A stock Digimon's id by its key name (stock:texture/<name>, stock:voice/<name>), or -1. */
int stock_digimon(const std::string& name) {
    if (!g_stock) return -1;
    for (size_t i = 0; i < g_stock->digimon.size(); ++i)
        if (g_stock->digimon[i] == name) return (int)i;
    return -1;
}

/* The stock Digimon whose MMD is `name` (stock:model/<name>, the lowercase base name), the lowest id; -1 if none. */
int model_donor(const std::string& name) {
    for (uint32_t id = 0; id < CONTENT_N_STOCK; ++id) {
        const uint32_t p = psx_mod_read_word(A + CONTENT_OFF_MMD_NAMES + id * 4);
        if (p < 0x80000000u || p >= 0x80200000u) continue;
        std::string s = guest_str(p, 16);
        for (char& c : s) c = (char)std::tolower((unsigned char)c);
        if (s == name) return (int)id;
    }
    return -1;
}

/* What stock getOriginalType(t) returns (src/main/effect_common.c:320): -1 above 0xB0, else its row, or t itself when
 * the row is negative. */
int16_t original_answer(uint32_t t) {
    if (t > 0xB0) return -1;
    const int16_t row = (int16_t)psx_mod_read_half(A + CONTENT_OFF_ORIGINAL_TYPES + t * 2);
    return row < 0 ? (int16_t)t : row;
}

uint32_t name_row(uint32_t v) {
    return A + CONTENT_OFF_SLOT_MODEL_NAMES + (v - CONTENT_N_STOCK) * CONTENT_STRIDE_SLOT_MODEL_NAMES;
}

/* A pack file asset `field` of e, read once a session: the files are part of the plan fingerprint, so a later edit on
 * disk is not seen until the next launch, and lookupFileSize and readFile always agree. Emulation thread only. */
std::map<std::string, std::vector<uint8_t>> g_files;

bool read_pack_file(const ContentEntry& e, const char* field, const std::string& rel, std::vector<uint8_t>* out) {
    const std::string folder = g_reg ? content_asset_folder(*g_reg, e, field) : e.root + "/" + e.folder;  /* absolute */
    if (folder.empty()) return false;
    const std::string path = folder + "/" + rel;
    auto it = g_files.find(path);
    if (it == g_files.end()) {
        std::ifstream in(fs::u8path(path), std::ios::binary);
        if (!in) return false;
        it = g_files.emplace(path, std::vector<uint8_t>(std::istreambuf_iterator<char>(in),
                                                        std::istreambuf_iterator<char>())).first;
    }
    *out = it->second;
    return true;
}

/* A stock Digimon's MMD, read from its own ISO path. */
bool stock_model(int d, std::vector<uint8_t>* out) {
    if (d < 0 || d >= (int)CONTENT_N_STOCK) return false;
    const std::string path = "\\CHDAT\\MMD" + std::to_string(d / 30) + "\\" +
                             guest_str(psx_mod_read_word(A + CONTENT_OFF_MMD_NAMES + d * 4), 16) + ".MMD";
    uint32_t size = 0;
    if (!psx_mod_read_disc_file(path.c_str(), nullptr, 0, &size) || !size || size > MODEL_MAX) return false;
    out->resize(size);
    return psx_mod_read_disc_file(path.c_str(), out->data(), size, &size) != 0;
}

/* A stock Digimon's ALLTIM row. */
bool stock_texture(int d, std::vector<uint8_t>* out) {
    uint32_t lba = 0, size = 0;
    out->assign(ROW, 0);
    return d >= 0 && psx_mod_disc_file_extent("\\CHDAT\\ALLTIM.TIM", &lba, &size) && (uint32_t)(d + 1) * ROW <= size &&
           psx_mod_read_disc_sectors(lba + (uint32_t)d * 9, 9, out->data());
}

/* The stock Digimon a failed read falls back to: the model key's lender, else the texture key's Digimon, else Agumon
 * (3). Once a path names a bound slot the stock body cannot succeed (lookupFileSize would hand malloc3 an
 * uninitialised size, readFile reads nothing, the async request spins forever), so a slot's read is never declined
 * while a stock file can be served. */
int fallback_species(const ContentFields& f) {
    const ContentValue* m = content_field(f, "model");
    const ContentValue* t = content_field(f, "texture");
    int d = is(m, STOCK_MODEL) ? model_donor(m->as_string().str.substr(STOCK_MODEL.size())) : -1;
    if (d < 0 && is(t, STOCK_TEXTURE)) d = stock_digimon(t->as_string().str.substr(STOCK_TEXTURE.size()));
    return d < 0 ? 3 : d;
}

/* Value v's model or texture bytes (`field`), its fallback's when its own cannot be served. A texture is ROW bytes (a
 * shorter file is zero-padded, as the sectors past a TIM are). False only when not even the fallback could be read.
 * Emulation thread (the disc reads). */
bool asset_bytes(uint32_t v, const char* field, std::vector<uint8_t>* out) try {
    const ContentEntry* e = content_slot_entry((uint8_t)v);
    if (!e) return false;
    const ContentFields f = content_fields(*e);
    const ContentValue* a = content_field(f, field);
    const bool model = !std::strcmp(field, "model");
    const std::string s = a && a->is_string() ? a->as_string().str : "";
    bool ok;
    if (model && is(a, STOCK_MODEL)) {
        ok = stock_model(model_donor(s.substr(STOCK_MODEL.size())), out);
    } else if (!model && is(a, STOCK_TEXTURE)) {
        ok = stock_texture(stock_digimon(s.substr(STOCK_TEXTURE.size())), out);
    } else {
        ok = !s.empty() && read_pack_file(*e, field, s, out) && !out->empty() &&
             out->size() <= (model ? MODEL_MAX : ROW);
        if (ok && !model) out->resize(ROW, 0);
    }
    if (ok) return true;
    const int d = fallback_species(f);
    psx_mod_counter_add("content.serve.failed", 1);
    log_line("ERROR: value " + std::to_string(v) + " (" + e->key + "): its " + field + " '" + s +
             "' could not be read or does not fit; stock Digimon " + std::to_string(d) + "'s is served instead");
    return model ? stock_model(d, out) : stock_texture(d, out);
} catch (...) {
    return false;
}

/* The bound slot value a model path names ("CHDAT\MMD<v/30>\<name>.MMD"), or -1. */
int slot_model_path(uint32_t path) try {
    if (!dw_content_ready()) return -1;
    const std::string p = guest_str(path, 64);
    if (p.size() < 16 || p.compare(0, 9, "CHDAT\\MMD") || p[9] < '6' || p[9] > '8' || p[10] != '\\' ||
        p.compare(p.size() - 4, 4, ".MMD"))
        return -1;
    const std::string name = p.substr(11, p.size() - 15);
    const uint32_t lo = (uint32_t)(p[9] - '0') * 30;
    for (uint32_t v = lo < CONTENT_N_STOCK ? CONTENT_N_STOCK : lo; v < lo + 30 && v < CONTENT_N_ROWS; ++v)
        if (content_slot_entry((uint8_t)v) && guest_str(name_row(v), CONTENT_STRIDE_SLOT_MODEL_NAMES) == name)
            return (int)v;
    return -1;
} catch (...) {
    return -1;
}

/* A bound pack screen's MAP or TFS for this path (content_maps.h), counted by kind. */
bool map_file(uint32_t path, std::vector<uint8_t>* b) {
    if (!dw_content_ready() || !content_maps_serve(path, b)) return false;
    const std::string p = guest_str(path, 48);
    psx_mod_counter_add(p.compare(p.size() - 4, 4, ".TFS") ? "content.serve.map_file" : "content.serve.map_tfs", 1);
    return true;
}

/* readFile(char* path, void* buffer) (0x800A3410, src/main/file.c:80), the shared entry: a bound slot's model and a
 * bound pack screen's MAP and TFS are served; a host screen's MAP (content_maps.h) is read by the original and then
 * patched with its entrances; anything else is declined. A wrap: the original charges its own cycles
 * (FO_CREDIT_SELF), a served file is free as before. */
int ov_read_file(struct CPUState* cpu) {
    const uint32_t path = cpu->gpr[4], buffer = cpu->gpr[5];  /* caller-saved: gone once the original has run */
    const int v = slot_model_path(path);
    std::vector<uint8_t> b;
    if (v >= 0 && asset_bytes((uint32_t)v, "model", &b)) {
        write_guest(buffer, b);
        cpu->gpr[2] = 0;
        DW_HOOK_COUNT("content.serve.model");
        return 1;
    }
    try {
        if (map_file(path, &b)) {
            write_guest(buffer, b);
            cpu->gpr[2] = 0;
            return 1;
        }
    } catch (...) {
        psx_mod_counter_add("content.map.serve_failed", 1);
        std::printf("dw.content: ERROR: readFile %s: an exception while serving it%c", guest_str(path, 48).c_str(), 10);
        std::fflush(stdout);
    }
    bool host = false;
    try {
        host = content_maps_host_read(path);
    } catch (...) {
    }
    if (!host) return 0;
    func_override_call_original(cpu);
    try {
        uint32_t lba = 0, size = 0;
        std::string log;
        const std::string p = guest_str(path, 48);
        if (psx_mod_disc_file_extent(p.c_str(), &lba, &size) && size)
            content_maps_patch_host(path, buffer, size, &log);
        else {
            psx_mod_counter_add("content.map.entrance_refused", 1);
            log = "ERROR: " + p + ": no size on the disc; its entrances are not applied\n";
        }
        for (size_t at = 0, nl; (nl = log.find('\n', at)) != std::string::npos; at = nl + 1)
            log_line(log.substr(at, nl - at));
        DW_HOOK_COUNT("content.map.host_read");
    } catch (...) {  /* the host loads as read */
        psx_mod_counter_add("content.map.entrance_refused", 1);
        try {
            log_line("ERROR: a host MAP read's entrances failed while being applied; the host loads as read");
        } catch (...) {
        }
    }
    return 1;  /* the original ran: never run it twice */
}

/* lookupFileSize(char* path) (0x800A32CC, src/main/file.c:44). */
int ov_file_size(struct CPUState* cpu) try {
    const int v = slot_model_path(cpu->gpr[4]);
    std::vector<uint8_t> b;
    if (v < 0 ? !map_file(cpu->gpr[4], &b) : !asset_bytes((uint32_t)v, "model", &b)) return 0;
    cpu->gpr[2] = (uint32_t)b.size();
    DW_HOOK_COUNT("content.serve.size");
    return 1;
} catch (...) {
    return 0;
}

/* addFileReadRequestPath(char* path, u8* buffer, u8* isRunning, callback, param) (0x800E3938,
 * src/main/file_queue.c:191). */
int ov_read_async(struct CPUState* cpu) try {
    const int v = slot_model_path(cpu->gpr[4]);
    std::vector<uint8_t> b;
    if (v < 0 && map_file(cpu->gpr[4], &b)) {  /* a pack screen's file, as a model's below */
        if (cpu->gpr[7]) {
            psx_mod_counter_add("content.serve.async_callback", 1);
            log_line("ERROR: a pack screen's file was asked for with a completion callback, which only the CD queue "
                     "can run; the request is left to the queue and will not complete");
            return 0;
        }
        write_guest(cpu->gpr[5], b);
        if (cpu->gpr[6]) psx_mod_write_byte(cpu->gpr[6], 0);
        cpu->gpr[2] = 0;
        return 1;
    }
    if (v < 0) return 0;
    if (cpu->gpr[7]) {  /* declined, and the queue then never finds the file: said loudly */
        psx_mod_counter_add("content.serve.async_callback", 1);
        log_line("ERROR: value " + std::to_string(v) + "'s model was asked for with a completion callback, which only "
                 "the CD queue can run; the request is left to the queue and will not complete");
        return 0;
    }
    if (!asset_bytes((uint32_t)v, "model", &b)) return 0;
    write_guest(cpu->gpr[5], b);
    if (cpu->gpr[6]) psx_mod_write_byte(cpu->gpr[6], 0);  /* *isRunning: the queue's "done" (file_queue.c:166-169) */
    cpu->gpr[2] = 0;
    DW_HOOK_COUNT("content.serve.model_async");
    return 1;
} catch (...) {
    return 0;
}

/* readFileSectors(char* path, void* buffer, int offset, int sectors) (0x800A361C, src/main/file.c:134). */
int ov_read_sectors(struct CPUState* cpu) try {
    if (content_voice_read_sectors(cpu)) return 1;
    std::vector<uint8_t> m;
    /* a pack screen's file: `sectors` whole sectors from sector `offset`, within the largest file a folder may hold */
    if ((uint64_t)cpu->gpr[6] + cpu->gpr[7] <= 0x78800 / 2048 + 1 && map_file(cpu->gpr[4], &m)) {
        m.resize(std::max<size_t>(m.size(), ((size_t)cpu->gpr[6] + cpu->gpr[7]) * 2048), 0);
        write_guest(cpu->gpr[5], std::vector<uint8_t>(m.begin() + (size_t)cpu->gpr[6] * 2048,
                                                      m.begin() + ((size_t)cpu->gpr[6] + cpu->gpr[7]) * 2048));
        cpu->gpr[2] = 0;
        return 1;
    }
    const uint32_t off = cpu->gpr[6], v = off / 9;
    if (!dw_content_ready() || cpu->gpr[7] != 9 || off % 9 || v < CONTENT_N_STOCK || v >= CONTENT_N_ROWS ||
        !content_slot_entry((uint8_t)v))
        return 0;
    std::string name = guest_str(cpu->gpr[4], 64);
    const size_t slash = name.rfind('\\');
    if (slash != std::string::npos) name = name.substr(slash + 1);
    std::vector<uint8_t> b;
    if (name != "ALLTIM.TIM" || !asset_bytes(v, "texture", &b)) return 0;
    write_guest(cpu->gpr[5], b);
    cpu->gpr[2] = 0;
    DW_HOOK_COUNT("content.serve.texture");
    return 1;
} catch (...) {
    return 0;
}
}  // namespace

int content_guest_effect_type(uint32_t t) { return t < CONTENT_N_STOCK ? original_answer(t) : INT_MIN; }

namespace {
/* getOriginalType(int type) (0x800D9A3C, src/main/effect_common.c:320). Excluded from the core's retargets
 * (gen_content_core.py EXCLUDE): for every value but a bound slot the stock body runs, and its ORIGINAL_DIGIMON_TYPES
 * rows are the arena's (the fill copies them from there). A bound slot gets its arena row, which content_assets_fill
 * set to the lender's stock answer. */
int ov_original_type(struct CPUState* cpu) {
    DW_HOOK_COUNT("content.hook.original_type");  /* every call, by backend (verify_content.py model_enemy) */
    const uint32_t t = cpu->gpr[4];
    if (!dw_content_ready() || t < CONTENT_N_STOCK || t >= CONTENT_N_ROWS || !content_slot_entry((uint8_t)t)) return 0;
    cpu->gpr[2] = (uint32_t)(int32_t)(int16_t)psx_mod_read_half(A + CONTENT_OFF_ORIGINAL_TYPES + t * 2);
    DW_HOOK_COUNT("content.serve.original_type");
    return 1;
}

/* The stock Digimon whose voice a bound slot value borrows (stock:voice/<name>), or -1. */
int voice_species(uint32_t t) {
    if (!dw_content_ready() || t < CONTENT_N_STOCK || t >= CONTENT_N_ROWS) return -1;
    const ContentEntry* e = content_slot_entry((uint8_t)t);
    if (!e) return -1;
    const ContentFields f = content_fields(*e);
    const ContentValue* v = content_field(f, "voice");
    return is(v, STOCK_VOICE) ? stock_digimon(v->as_string().str.substr(STOCK_VOICE.size())) : -1;
}

/* The partner's field voice: loadPartnerSounds(type) (0x800C64E0, src/main/sound.c:676) and loadVLALL(type, buffer)
 * (0x800E9154, src/main/sound_async.c:269) pick VLALL chunk DIGIMON_VLALL_SOUND_ID[type] for types 1-65, else 15, and
 * then the battle voice through VBALL_SOUND[type]. For a bound slot with a stock voice key the type argument becomes
 * that Digimon's, and the stock body runs: its VLALL chunk, and the VBALL row the bind copied from it anyway. */
int ov_voice(struct CPUState* cpu) try {
    DW_HOOK_COUNT("content.hook.voice_loader");  /* every call: verify_eggs orders the rebirth's reads by it */
    content_voice_field_request(cpu->gpr[4]);  /* the field bank waits for a [voice] field file, or for nothing */
    const int d = voice_species(cpu->gpr[4]);
    if (d < 0) return 0;
    cpu->gpr[4] = (uint32_t)d;
    DW_HOOK_COUNT("content.serve.voice");
    return 0;
} catch (...) {
    return 0;
}

/* The cup bracket's portrait: STD_renderBracketDigimon(id) (STD_REL 0x8005D550, src/std/std_main.c:3341) takes the
 * sheet, cell and palette row from PARTICIPANT_TYPES[id] (0x80135150), the partner's own type for its slot, and its
 * palette table has 112 rows. For a bound slot the call runs with the model lender in that byte (as its banner and icon
 * rows are, content_assets_fill), and the byte is put back after: the cup itself keeps the slot value. */
constexpr uint32_t PARTICIPANT_TYPES = 0x80135150u;

int ov_bracket(struct CPUState* cpu) try {
    const uint32_t at = PARTICIPANT_TYPES + (cpu->gpr[4] & 7u);
    const uint8_t t = psx_mod_read_byte(at);
    if (!dw_content_ready() || t < CONTENT_N_STOCK || !content_slot_entry(t)) return 0;
    const ContentValue* m = content_field(content_fields(*content_slot_entry(t)), "model");
    const int d = is(m, STOCK_MODEL) ? model_donor(m->as_string().str.substr(STOCK_MODEL.size())) : -1;
    if (d < 0) return 0;  /* no lender: the stock read, as for a stock type past the tables */
    psx_mod_write_byte(at, (uint8_t)d);
    func_override_call_original(cpu);
    psx_mod_write_byte(at, t);
    DW_HOOK_COUNT("content.serve.bracket");
    return 1;
} catch (...) {
    return 0;
}

/* The debug placement: scriptLoadModel(int modelId) and scriptSetDigimon(u8 type, u8 slot, u8 autotalk), the MAPHEAD
 * script's LOAD_DIGIMON and SET_DIGIMON (src/main/script_interp.c:2561, src/main/overworld.c:1093). They decline after
 * rewriting the type argument. */
int ov_place_arg(struct CPUState* cpu) {
    if (g_place_from >= 0 && (cpu->gpr[4] & 0xFFu) == (uint32_t)g_place_from) cpu->gpr[4] = (uint32_t)g_place_to;
    else if (g_house_from >= 0 && (cpu->gpr[4] & 0xFFu) == (uint32_t)g_house_from) cpu->gpr[4] = (uint32_t)g_house_to;
    return 0;
}

#define FN_READ_FILE 0x800A3410u        /* readFile (#defines: gen_content_core.py check_hooked reads them) */
#define FN_FILE_SIZE 0x800A32CCu        /* lookupFileSize */
#define FN_READ_SECTORS 0x800A361Cu     /* readFileSectors */
#define FN_READ_ASYNC 0x800E3938u       /* addFileReadRequestPath */
#define FN_ORIGINAL_TYPE 0x800D9A3Cu    /* getOriginalType */
#define FN_SCRIPT_LOAD_MODEL 0x801069C0u  /* scriptLoadModel */
#define FN_SCRIPT_SET_DIGIMON 0x800B6118u /* scriptSetDigimon */
#define FN_SCRIPT_UNLOAD_MODEL 0x80106C08u /* scriptUnloadModel (UNLOAD_DIGIMON, script_interp.c:2142-2145) */
#define FN_PARTNER_SOUNDS 0x800C64E0u     /* loadPartnerSounds */
#define FN_VLALL 0x800E9154u              /* loadVLALL */
#define FN_BRACKET 0x8005D550u            /* STD_renderBracketDigimon (STD_REL.BIN) */
}  // namespace

void content_assets_activate(const StockCatalog* stock, const ContentRegistry* reg) {
    g_stock = stock;
    g_reg = reg;
    g_files.clear();
    g_place_from = g_place_to = -1;
}

bool content_assets_fill(uint32_t v, const ContentValue* model, const ContentValue* texture, const ContentValue* voice,
                         const ContentValue* skeleton, const ContentValue* effect_type, std::string* why,
                         std::vector<std::string>* later) {
    const uint32_t slot = v - CONTENT_N_STOCK;
    const uint32_t sb = A + CONTENT_OFF_SLOT_BONES + slot * CONTENT_STRIDE_SLOT_BONES, sn = name_row(v);
    psx_mod_write_word(A + CONTENT_OFF_SKELETONS + v * 4, sb);  /* the zeroed bones row until a lender fills it */
    fill_bytes(A + CONTENT_OFF_VBALL_SOUND + v, 0, 1);
    fill_bytes(A + CONTENT_OFF_STD_GLYPH + v * CONTENT_STRIDE_STD_GLYPH, 0, CONTENT_STRIDE_STD_GLYPH);
    fill_bytes(sb, 0, CONTENT_STRIDE_SLOT_BONES);
    fill_bytes(sn, 0, CONTENT_STRIDE_SLOT_MODEL_NAMES);
    psx_mod_write_word(A + CONTENT_OFF_MMD_NAMES + v * 4, sn);
    /* With no stock lender: an empty banner, projectile icon 1 (a drawable cell), the roster's unknown versus cell 66
     * and no original type (EFE lists then skip its moves' effects, as stock does for 177-179). */
    psx_mod_write_byte(A + CONTENT_OFF_STD_ICONS + v, 1);
    psx_mod_write_byte(A + CONTENT_OFF_VS_REMAP + v, 66);
    psx_mod_write_half(A + CONTENT_OFF_ORIGINAL_TYPES + v * 2, 0xFFFFu);
    if (is(model, STOCK_MODEL)) {
        const std::string& s = model->as_string().str;
        const int d = model_donor(s.substr(STOCK_MODEL.size()));
        if (d < 0) return *why = "model: no stock Digimon has " + s, false;
        const uint32_t dd = A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)d * CONTENT_STRIDE_DIGIMON_DATA;
        const int32_t bones = (int32_t)psx_mod_read_word(dd + 20);
        if (bones < 0 || (uint32_t)bones * 2 > CONTENT_STRIDE_SLOT_BONES)
            return *why = "model: " + std::to_string(bones) + " bones, more than a slot's 64", false;
        copy_guest(sb, psx_mod_read_word(A + CONTENT_OFF_SKELETONS + d * 4), (uint32_t)bones * 2);
        const std::string name = guest_str(psx_mod_read_word(A + CONTENT_OFF_MMD_NAMES + d * 4), 15);
        for (size_t i = 0; i < name.size(); ++i) psx_mod_write_byte(sn + (uint32_t)i, (uint8_t)name[i]);
        psx_mod_write_word(A + CONTENT_OFF_DIGIMON_DATA + v * CONTENT_STRIDE_DIGIMON_DATA + 20, (uint32_t)bones);
        copy_guest(A + CONTENT_OFF_STD_GLYPH + v * CONTENT_STRIDE_STD_GLYPH,
                   A + CONTENT_OFF_STD_GLYPH + d * CONTENT_STRIDE_STD_GLYPH, CONTENT_STRIDE_STD_GLYPH);
        copy_guest(A + CONTENT_OFF_STD_ICONS + v, A + CONTENT_OFF_STD_ICONS + d, 1);
        copy_guest(A + CONTENT_OFF_VS_REMAP + v, A + CONTENT_OFF_VS_REMAP + d, 1);
        psx_mod_write_half(A + CONTENT_OFF_ORIGINAL_TYPES + v * 2, (uint16_t)original_answer((uint32_t)d));
    } else if (model) {
        const std::string name = "P" + std::to_string(v);  /* never a disc name: the path is answered here */
        for (size_t i = 0; i < name.size(); ++i) psx_mod_write_byte(sn + (uint32_t)i, (uint8_t)name[i]);
        if (skeleton && skeleton->is_array()) {  /* {s8 object, s8 parent} per bone, as a stock row (model.h:10) */
            const auto& a = skeleton->as_array();
            const uint32_t bones = (uint32_t)std::min<size_t>(a.size(), 34);  /* the loader allows 34 */
            for (uint32_t i = 0; i < bones; ++i)
                for (uint32_t k = 0; k < 2; ++k)
                    psx_mod_write_byte(sb + i * 2 + k, (uint8_t)a[i].as_array().at(k).as_integer());
            psx_mod_write_word(A + CONTENT_OFF_DIGIMON_DATA + v * CONTENT_STRIDE_DIGIMON_DATA + 20, bones);
        }
    }
    if (effect_type) {  /* after the lender's answer, which it replaces */
        const std::string pre = "stock:digimon/";
        const int d = effect_type->is_integer() ? (int)effect_type->as_integer()
                      : is(effect_type, pre)    ? stock_digimon(effect_type->as_string().str.substr(pre.size()))
                                                : -1;
        if (d < 0) return *why = "effect_type: no stock Digimon has " + toml::format(*effect_type), false;
        /* past 0xB0 the stock answer is -1, no effect tables: as for stock 177-179 */
        psx_mod_write_half(A + CONTENT_OFF_ORIGINAL_TYPES + v * 2, (uint16_t)original_answer((uint32_t)d));
    }
    if (is(texture, STOCK_TEXTURE) && stock_digimon(texture->as_string().str.substr(STOCK_TEXTURE.size())) < 0)
        return *why = "texture: no stock Digimon has " + texture->as_string().str, false;
    if (is(voice, STOCK_VOICE)) {
        const int d = stock_digimon(voice->as_string().str.substr(STOCK_VOICE.size()));
        if (d < 0) return *why = "voice: no stock Digimon has " + voice->as_string().str, false;
        copy_guest(A + CONTENT_OFF_VBALL_SOUND + v, A + CONTENT_OFF_VBALL_SOUND + d, 1);
    } else if (voice && voice->is_table()) {  /* its own battle chunk: a sentinel row, served (content_voice.h) */
        if (voice->as_table().count("battle")) psx_mod_write_byte(A + CONTENT_OFF_VBALL_SOUND + v, (uint8_t)v);
    } else if (voice) {
        later->push_back("voice (a bare file: a voice of its own is a [voice] table)");
    }
    return true;
}

int content_lender_move_slots(int stock_id, const ContentEntry* e, const ContentValue* model) try {
    std::vector<uint8_t> b;
    bool ok;
    if (is(model, STOCK_MODEL))
        ok = stock_model(model_donor(model->as_string().str.substr(STOCK_MODEL.size())), &b);
    else if (model && model->is_string() && e)
        ok = read_pack_file(*e, "model", model->as_string().str, &b);
    else
        ok = stock_model(stock_id, &b);
    return ok ? content_mmd_move_slots(b.data(), b.size()) : -1;
} catch (...) {
    return -1;
}

bool content_finisher_effect_bytes(const ContentEntry& e, const std::string& rel, std::vector<uint8_t>* out,
                                   const char* field) try {
    return read_pack_file(e, field, rel, out) && out->size() >= CONTENT_EFFECT_MIN &&
           out->size() <= CONTENT_EFFECT_MAX && content_effect_header_problem(out->data(), out->size()).empty();
} catch (...) {
    return false;
}

bool content_voice_file_bytes(const ContentEntry& e, const std::string& rel, bool field, std::vector<uint8_t>* out) try {
    if (!read_pack_file(e, "voice", rel, out) || !content_voice_problem(out->data(), out->size(), field).empty())
        return false;
    out->resize(field ? CONTENT_VOICE_FIELD_MAX : CONTENT_VOICE_BATTLE_MAX, 0);
    return true;
} catch (...) {
    return false;
}

void content_assets_place(int32_t from, int32_t to) {
    g_place_from = from < 0 ? -1 : from;
    g_place_to = to;
}

void content_assets_house_place(int32_t from, int32_t to) {
    g_house_from = from < 0 ? -1 : from;
    g_house_to = to;
}

void content_assets_map_loaded() {
    for (const auto& [from, to] : {std::pair<int32_t, int32_t>{g_place_from, g_place_to}, {g_house_from, g_house_to}}) {
        if (from < 0) continue;
        for (uint32_t i = 0; i < 8; ++i)
            if ((int16_t)psx_mod_read_half(MAP_DIGIMON_TABLE + i * 0xC4) == from)
                psx_mod_write_half(MAP_DIGIMON_TABLE + i * 0xC4, (uint16_t)to);
    }
}

PSX_MOD_CONSTRUCTOR(content_assets_register) {
    /* Each function's first four words on the stock disc. A handled read costs no guest time: the brief's instant
     * read. getOriginalType's body is about a dozen instructions. */
    static const uint32_t g_read_file[] = {0x27BDFFD0u, 0xAFBF0014u, 0xAFB00010u, 0x00801021u};
    static const uint32_t g_file_size[] = {0x27BDFFD0u, 0x00802821u, 0xAFBF0010u, 0x0C028C7Eu};
    static const uint32_t g_read_sectors[] = {0x27BDFFC8u, 0xAFBF001Cu, 0xAFB20018u, 0xAFB10014u};
    static const uint32_t g_read_async[] = {0x27BDFFD8u, 0x8FA20038u, 0xAFBF0020u, 0xAFA20010u};
    static const uint32_t g_original_type[] = {0x04800004u, 0x00000000u, 0x288100B1u, 0x14200003u};
    static const uint32_t g_load_model[] = {0x27BDFFE8u, 0xAFBF0010u, 0x00002821u, 0x10000011u};
    static const uint32_t g_set_digimon[] = {0x27BDFFD0u, 0xAFBF002Cu, 0xAFB60028u, 0x000510C0u};
    static const uint32_t g_unload_model[] = {0x27BDFFE8u, 0xAFBF0010u, 0x00003021u, 0x00001821u};
    static const uint32_t g_partner_sounds[] = {0x27BDFFE0u, 0xAFBF001Cu, 0xAFB00018u, 0x00808021u};
    static const uint32_t g_vlall[] = {0x27BDFF88u, 0xAFBF0030u, 0xAFB3002Cu, 0xAFB20028u};
    static const uint32_t g_bracket[] = {0x27BDFFC8u, 0xAFBF0030u, 0xAFB5002Cu, 0xAFB40028u};  /* STD resident */
    /* A wrap (a host's MAP read, content_maps.h): the original runs inside and charges its own cycles. */
    psx_mod_register_function_override("dw.content:read_file", FN_READ_FILE, ov_read_file, g_read_file, 4,
                                       FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:file_size", FN_FILE_SIZE, ov_file_size, g_file_size, 4, 0);
    psx_mod_register_function_override("dw.content:read_sectors", FN_READ_SECTORS, ov_read_sectors, g_read_sectors, 4,
                                       0);
    psx_mod_register_function_override("dw.content:read_async", FN_READ_ASYNC, ov_read_async, g_read_async, 4, 0);
    psx_mod_register_function_override("dw.content:original_type", FN_ORIGINAL_TYPE, ov_original_type,
                                       g_original_type, 4, 12);
    psx_mod_register_function_override("dw.content:place_load", FN_SCRIPT_LOAD_MODEL, ov_place_arg, g_load_model, 4, 0);
    psx_mod_register_function_override("dw.content:place_set", FN_SCRIPT_SET_DIGIMON, ov_place_arg, g_set_digimon, 4,
                                       0);
    psx_mod_register_function_override("dw.content:place_unload", FN_SCRIPT_UNLOAD_MODEL, ov_place_arg,
                                       g_unload_model, 4, 0);
    psx_mod_register_function_override("dw.content:voice_field", FN_PARTNER_SOUNDS, ov_voice, g_partner_sounds, 4, 0);
    psx_mod_register_function_override("dw.content:voice_evolve", FN_VLALL, ov_voice, g_vlall, 4, 0);
    /* A wrap: the original runs inside and charges its own cycles. */
    psx_mod_register_function_override("dw.content:bracket", FN_BRACKET, ov_bracket, g_bracket, 4, FO_CREDIT_SELF);
}
