/* A Digimon's own finisher in a fight: the lend, the restore, the effect, and their battle hooks (content_finisher.h).
 * Decomp paths are relative to ../dw_decomp/. */
#include "content_finisher.h"
#include "content_assets.h"
#include "content_slots.h"

#include "cpu_state.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_evolution.h"
extern "C" {
#include "../dw_hook_count.h"
}

#include <algorithm>
#include <cstdio>
#include <map>
#include <string>
#include <vector>

namespace {
constexpr uint32_t A = CONTENT_ARENA_BASE;
constexpr uint32_t MOVE_DATA = 0x8012623Cu;   /* Move[122], 16 B (include/dw/move.h) */
constexpr uint32_t MOVE_NAMES = 0x80126054u;  /* char*[122] */
constexpr uint32_t FIRST = 0x3A, LAST = 0x70, LEND_LAST = 0x6F;  /* finisher ids; 0x70 is never lent */
constexpr uint32_t LEND = A + CONTENT_OFF_FINISHER_LEND;          /* 4 records {id, type, multiplier, flags} */
constexpr uint32_t LEND_NAMES = LEND + 16, NAME_ROW = 20;         /* then 4 names, NUL-terminated */
constexpr int MAX_LENDS = 4;                                       /* CombatData.fighter[4] (include/dw/combat.h) */
constexpr uint8_t FLAG_TWO_HIT = 1;
constexpr uint32_t COMBAT_DATA_PTR = 0x80134D4Cu;  /* CombatData*: player.entityIds[4] at +0x66C */
constexpr uint32_t ENTITY_IDS = 0x66Cu;
constexpr uint32_t ENEMY_COUNT = 0x80134D6Cu;      /* i16: fighters 0..ENEMY_COUNT */
constexpr uint32_t ENTITY_TABLE = 0x8012F344u;     /* Entity*[10], type int32 at +0 */
static_assert(16 + MAX_LENDS * NAME_ROW <= CONTENT_STRIDE_FINISHER_LEND, "FINISHER_LEND holds the records and names");

const StockCatalog* g_stock;
const ContentRegistry* g_reg;
std::map<std::string, ContentFinisher> g_specs;  /* by key: each Digimon (pack, or stock overridden) with a table */
bool g_any;  /* a table, and the disc's pristine rows to restore from: else nothing here writes guest memory */

void log_line(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

bool active() { return g_any && dw_content_ready(); }

/* Species value t's finisher table, and its entry: a bound slot's pack Digimon, or a stock Digimon overridden. */
const ContentFinisher* spec_of(int t, const ContentEntry** entry = nullptr) {
    if (t < 0 || t >= (int)CONTENT_N_ROWS) return nullptr;
    const ContentEntry* e = nullptr;
    if (t >= (int)CONTENT_N_STOCK) {
        e = content_slot_entry((uint8_t)t);
    } else if ((size_t)t < g_stock->digimon.size()) {
        const auto it = g_reg->entries.find("stock:digimon/" + g_stock->digimon[t]);
        e = it == g_reg->entries.end() ? nullptr : &it->second;
    }
    const auto s = e ? g_specs.find(e->key) : g_specs.end();
    if (s == g_specs.end()) return nullptr;
    if (entry) *entry = e;
    return &s->second;
}

/* The arena address of species t's finisher byte (the last entry of its move list, when it is a finisher), or 0. */
uint32_t finisher_byte(int t) {
    const uint32_t row = A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)t * CONTENT_STRIDE_DIGIMON_DATA + 35;
    uint32_t n = 0;
    while (n < 16 && psx_mod_read_byte(row + n) != 0xFF) ++n;
    const uint8_t m = n ? psx_mod_read_byte(row + n - 1) : 0xFF;
    return m >= FIRST && m <= LAST ? row + n - 1 : 0;
}

void write_bytes(uint32_t at, const uint8_t* b, uint32_t n) {
    for (uint32_t i = 0; i < n; ++i)
        if (psx_mod_read_byte(at + i) != b[i]) psx_mod_write_byte(at + i, b[i]);
}
}  // namespace

void content_finisher_activate(const StockCatalog* stock, const ContentRegistry* reg) {
    g_stock = stock;
    g_reg = reg;
    g_specs.clear();
    g_any = false;
    if (!stock || !reg) return;
    for (const auto& [key, e] : reg->entries) {
        if (std::string(e.type->type) != "digimon") continue;
        ContentFinisher f;
        std::string field, why;
        const int r = content_finisher_resolve(content_fields(e), *stock, &f, &field, &why);
        if (r == 1 && f.stand_in >= 0) g_specs[key] = f;
        else if (r != 0) log_line("ERROR: " + key + ": " + (r < 0 ? field + ": " + why : "its finisher's stand_in is "
                                  "unknown") + "; its finisher is not lent");
    }
    const bool pristine = stock->move_data.size() >= (LAST + 1) * 16 && stock->move_names.size() > LAST;
    g_any = !g_specs.empty() && pristine;
    if (!g_specs.empty() && !pristine)
        log_line("ERROR: no pristine move rows from the disc to restore from: pack finishers are not lent");
}

void content_finisher_restore(void) {
    if (!active()) return;
    for (uint32_t m = FIRST; m <= LAST; ++m) {
        write_bytes(MOVE_DATA + m * 16, g_stock->move_data.data() + m * 16, 16);
        if (psx_mod_read_word(MOVE_NAMES + m * 4) != g_stock->move_names[m])
            psx_mod_write_word(MOVE_NAMES + m * 4, g_stock->move_names[m]);
    }
    for (int t = 0; t < (int)CONTENT_N_ROWS; ++t) {
        const ContentFinisher* f = spec_of(t);
        const uint32_t at = f ? finisher_byte(t) : 0;
        if (at && psx_mod_read_byte(at) != (uint8_t)f->stand_in) psx_mod_write_byte(at, (uint8_t)f->stand_in);
    }
    for (uint32_t i = 0; i < 16; i += 4)
        if (psx_mod_read_word(LEND + i)) psx_mod_write_word(LEND + i, 0);
    psx_mod_counter_add("content.finisher.restore", 1);
}

void content_finisher_lend(const int* types, int count) {
    if (!active()) return;
    content_finisher_restore();
    bool used[256] = {};
    for (int i = 0; i < count; ++i)
        if (types[i] >= 0 && types[i] < (int)CONTENT_N_ROWS)
            for (uint32_t k = 0; k < 16; ++k)
                used[psx_mod_read_byte(A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)types[i] * CONTENT_STRIDE_DIGIMON_DATA +
                                       35 + k)] = true;
    int n = 0;
    std::vector<int> lent;
    for (int i = 0; i < count && n < MAX_LENDS; ++i) {
        const int t = types[i];
        const ContentFinisher* f = spec_of(t);
        const uint32_t at = f ? finisher_byte(t) : 0;
        if (!at || std::find(lent.begin(), lent.end(), t) != lent.end()) continue;
        uint32_t L = FIRST;
        while (L <= LEND_LAST && used[L]) ++L;
        if (L > LEND_LAST) break;  /* at most 4 x 16 ids are held: 54 never run out */
        used[L] = true;
        lent.push_back(t);
        write_bytes(MOVE_DATA + L * 16, f->row, 16);
        const uint32_t name = LEND_NAMES + (uint32_t)n * NAME_ROW;
        write_bytes(name, f->name, sizeof f->name);
        psx_mod_write_word(MOVE_NAMES + L * 4, name);
        psx_mod_write_byte(at, (uint8_t)L);
        const uint8_t rec[4] = {(uint8_t)L, (uint8_t)t, f->row[15], (uint8_t)(f->two_hit ? FLAG_TWO_HIT : 0)};
        write_bytes(LEND + (uint32_t)n * 4, rec, 4);
        ++n;
    }
    if (n) psx_mod_counter_add("content.finisher.lend", (uint32_t)n);
}

bool content_finisher_effect(int efe_id, uint32_t buf) try {
    if (!active()) return false;
    for (uint32_t i = 0; i < MAX_LENDS; ++i) {
        const uint8_t L = psx_mod_read_byte(LEND + i * 4);
        if (!L || 0x100 + L != efe_id) continue;
        const ContentEntry* e = nullptr;
        const ContentFinisher* f = spec_of(psx_mod_read_byte(LEND + i * 4 + 1), &e);
        std::vector<uint8_t> b;
        if (!f || !content_finisher_effect_bytes(*e, f->effect, &b)) {
            psx_mod_counter_add("content.finisher.effect_failed", 1);
            log_line("ERROR: finisher id " + std::to_string(L) + ": its effect '" + (f ? f->effect : "") +
                     "' could not be read; stock effect " + std::to_string(efe_id) + " plays instead");
            return false;
        }
        b.resize(CONTENT_EFFECT_MAX, 0);  /* no tail of the stock file read into the buffer is left */
        for (int k = 0; k < 4; ++k) b[0x30 + k] = (uint8_t)((uint32_t)efe_id >> (8 * k));
        for (uint32_t k = 0; k < CONTENT_EFFECT_MAX; k += 4)
            psx_mod_write_word(buf + k, b[k] | b[k + 1] << 8 | b[k + 2] << 16 | (uint32_t)b[k + 3] << 24);
        psx_mod_counter_add("content.finisher.effect", 1);
        return true;
    }
    return false;
} catch (...) {
    return false;
}

namespace {
/* BTL_initializeEFEEngine(char* base) (BTL_REL 0x8006605C, src/btl/battle_effect.c:2122). loadBattleData calls it after
 * the fighters are set (COMBAT_DATA's entityIds, ENEMY_COUNT) and before it builds the EFE list from DIGIMON_DATA's
 * move rows (src/main/btl.c:455-475): restore, then lend. Declines. */
int ov_efe_init_btl(struct CPUState*) {
    if (!active()) return 0;
    DW_HOOK_COUNT("content.finisher.hook.efe_init");
    const uint32_t cd = psx_mod_read_word(COMBAT_DATA_PTR);
    const int last = (int16_t)psx_mod_read_half(ENEMY_COUNT);
    int types[MAX_LENDS], n = 0;
    for (int i = 0; i <= last && i < MAX_LENDS && cd >= 0x80000000u && cd < 0x80200000u; ++i) {
        const uint8_t id = psx_mod_read_byte(cd + ENTITY_IDS + (uint32_t)i);
        const uint32_t p = id < 10 ? psx_mod_read_word(ENTITY_TABLE + id * 4u) : 0;
        types[n++] = p >= 0x80000000u && p < 0x80200000u ? (int)psx_mod_read_word(p) : -1;
    }
    content_finisher_lend(types, n);
    return 0;
}

/* BTL_removeCombatObjects(void) (BTL_REL 0x80058F98, src/btl/battle_main.c:818): every BTL exit, win, loss or flight,
 * passes it (BTL_deinitializeCombat). Restore. Declines. */
int ov_combat_end_btl(struct CPUState*) {
    if (!active()) return 0;
    DW_HOOK_COUNT("content.finisher.hook.combat_end");
    content_finisher_restore();
    return 0;
}

/* BTL_handleEFEFileLoaded(EfeLoad* load) (BTL_REL 0x800657EC, src/btl/battle_effect.c:1859): the file queue's finish
 * callback (a jalr, tickFileReadQueue) once the CD read of effect ld->moves[-1] into ld->model->mmdPtr ends, before
 * BTL_setupLoadedEFEFile parses it. EfeLoad: moves at +8, model at +0x10; ModelComponent: mmdPtr at +0xC
 * (include/dw/efe.h, model.h). Declines, so the stock body arms the setup. */
int ov_efe_loaded_btl(struct CPUState* cpu) {
    if (!active()) return 0;
    DW_HOOK_COUNT("content.finisher.hook.efe_loaded");
    const uint32_t ld = cpu->gpr[4];
    if (ld < 0x80000000u || ld >= 0x80200000u) return 0;
    const uint32_t moves = psx_mod_read_word(ld + 8), model = psx_mod_read_word(ld + 0x10);
    if (moves < 0x80000002u || moves >= 0x80200000u || model < 0x80000000u || model >= 0x80200000u) return 0;
    const uint32_t buf = psx_mod_read_word(model + 0xC);
    if (buf >= 0x80000000u && buf + CONTENT_EFFECT_MAX <= 0x80200000u)
        content_finisher_effect((int16_t)psx_mod_read_half(moves - 2), buf);
    return 0;
}

#define FN_BTL_EFE_INIT 0x8006605Cu    /* BTL_initializeEFEEngine (#defines: gen_content_core.py check_hooked reads them) */
#define FN_BTL_COMBAT_END 0x80058F98u  /* BTL_removeCombatObjects */
#define FN_BTL_EFE_LOADED 0x800657ECu  /* BTL_handleEFEFileLoaded */
}  // namespace

PSX_MOD_CONSTRUCTOR(content_finisher_register) {
    /* Each function's first four words in BTL_REL.BIN on the stock disc: STD and VS hold other words there. */
    static const uint32_t g_efe_init[] = {0x27BDFFE8u, 0xAFBF0014u, 0xAFB00010u, 0x00808021u};
    static const uint32_t g_combat_end[] = {0x27BDFFE0u, 0xAFBF0018u, 0xAFB10014u, 0xAFB00010u};
    static const uint32_t g_efe_loaded[] = {0x00802821u, 0x3C048006u, 0xAF8095A0u, 0x08038E49u};
    psx_mod_register_function_override("dw.content:efe_init_btl", FN_BTL_EFE_INIT, ov_efe_init_btl, g_efe_init, 4, 0);
    psx_mod_register_function_override("dw.content:combat_end_btl", FN_BTL_COMBAT_END, ov_combat_end_btl, g_combat_end,
                                       4, 0);
    psx_mod_register_function_override("dw.content:efe_loaded_btl", FN_BTL_EFE_LOADED, ov_efe_loaded_btl, g_efe_loaded,
                                       4, 0);
}
