/* A Digimon's own finisher in a fight: the lend, the restore, the effect, and their battle hooks (content_finisher.h).
 * Also its sleep animation (sleep_anim): the partnerTickSleep override at the end. Decomp paths are relative to
 * ../dw_decomp/. */
#include "content_finisher.h"
#include "content_assets.h"
#include "content_move_lend.h"
#include "content_slots.h"

#include "cpu_state.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"
#include "../dw_evolution.h"
#include "../dw_moves.h"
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
constexpr int MAX_LENDS = 4;                                       /* CombatData.fighter[4] (include/dw/combat.h) */
constexpr uint32_t LEND_NAMES = LEND + MAX_LENDS * 4, NAME_ROW = 20;  /* then 4 names, NUL-terminated */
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
std::map<std::string, uint8_t> g_sleep;  /* by key: each Digimon (pack, or stock overridden) with a sleep_anim */

void log_line(const std::string& s) {
    std::printf("dw.content: %s\n", s.c_str());
    std::fflush(stdout);
}

bool active() { return g_any && dw_content_ready(); }
/* The pack-move lend's hooks run (content_move_lend.h): a pack move exists, or a record is live (a savestate made with
 * one, loaded in a session without it, still restores at its fight's exit). */
bool moves_on() {
    return dw_content_ready() && (dw_move_count() > DW_MOVE_STOCK || psx_mod_read_byte(A + CONTENT_OFF_MOVE_LEND));
}

/* Species value t's entry: a bound slot's pack Digimon, or a stock Digimon a pack overrides; else nullptr. */
const ContentEntry* entry_of(int t) {
    if (t < 0 || t >= (int)CONTENT_N_ROWS) return nullptr;
    if (t >= (int)CONTENT_N_STOCK) return content_slot_entry((uint8_t)t);
    if ((size_t)t >= g_stock->digimon.size()) return nullptr;
    const auto it = g_reg->entries.find("stock:digimon/" + g_stock->digimon[t]);
    return it == g_reg->entries.end() ? nullptr : &it->second;
}

/* Species value t's finisher table, and its entry. */
const ContentFinisher* spec_of(int t, const ContentEntry** entry = nullptr) {
    const ContentEntry* e = entry_of(t);
    const auto s = e ? g_specs.find(e->key) : g_specs.end();
    if (s == g_specs.end()) return nullptr;
    if (entry) *entry = e;
    return &s->second;
}

/* The arena address of species t's finisher byte (the last entry of its move list, when it is a finisher), or 0. */
uint32_t finisher_byte(int t) {
    const uint32_t row = A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)t * CONTENT_STRIDE_DIGIMON_DATA + 35;
    /* all 16 entries, 0xFF holes skipped (a pack move's slot at rest is a hole before the finisher), as the game's own
     * row readers do: the last entry that is not 0xFF */
    int last = -1;
    for (int i = 0; i < 16; ++i)
        if (psx_mod_read_byte(row + (uint32_t)i) != 0xFF) last = i;
    const uint8_t m = last >= 0 ? psx_mod_read_byte(row + (uint32_t)last) : 0xFF;
    return m >= FIRST && m <= LAST ? row + (uint32_t)last : 0;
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
    g_sleep.clear();
    g_any = false;
    if (!stock || !reg) return;
    for (const auto& [key, e] : reg->entries) {
        if (std::string(e.type->type) != "digimon") continue;
        const ContentFields fields = content_fields(e);
        const ContentValue* sleep = content_field(fields, "sleep_anim");
        if (sleep && sleep->is_integer()) g_sleep[key] = (uint8_t)sleep->as_integer();  /* 0-255: the schema's */
        ContentFinisher f;
        std::string field, why;
        const int r = content_finisher_resolve(fields, *stock, &f, &field, &why, key);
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
    for (uint32_t i = 0; i < MAX_LENDS; ++i)
        if (psx_mod_read_word(LEND + i * 4)) psx_mod_write_word(LEND + i * 4, 0);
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
        if (L > LEND_LAST) break;  /* four lists can hold all 54 (a pack move list takes any id 0-121): the lends
                                    * stop, and the fighters not lent keep their stand_in */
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

int content_finisher_lend_one(int t, int* stand_in) {
    if (!active()) return 0;
    const ContentFinisher* f = spec_of(t);
    if (!f || !finisher_byte(t)) return 0;
    for (uint32_t i = 0; i < MAX_LENDS; ++i)
        if (psx_mod_read_word(LEND + i * 4)) return 0;  /* a live lend */
    content_finisher_lend(&t, 1);
    *stand_in = f->stand_in;
    return psx_mod_read_byte(LEND);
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
                     "' could not be read or its header does not fit it; stock effect " + std::to_string(efe_id) +
                     " plays instead");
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
/* Lend to the fight's fighters: ENTITY_TABLE[COMBAT_DATA->player.entityIds[i]]->type, i = 0..ENEMY_COUNT, the finishers
 * then the pack moves (moves restored first: finisher_byte must see the rows at rest). Each fighter's pack moves come
 * from its LendSource (content_move_lend.h): a field battle's fighter 0 is the partner and its enemies are map records
 * (entityIds[i] - 2, src/main/btl.c:276); a tournament round's opponent comes from the cup pools, not a map record, so
 * only the partner lends; a versus fighter is its card's registration (vs_source). Every mode sets the fighters before
 * its *_initializeEFEEngine and builds its EFE list from them and DIGIMON_DATA's move rows after it: BTL loadBattleData
 * (src/main/btl.c:455-475; its caller picked the fighters), STD STD_initializeCombat then STD_combatSetup each round
 * (src/std/std_main.c:4170-4172, 3966-3980), VS VS__combatInit then VS__combatSetup (src/vs/vs_combat.c:321-324,
 * 799-813). Every combat start enters here while dw.content is ready, lent or not (Ruling A: a clear every fight needs
 * goes above the gate). */
enum class Fight { Btl, Std, Vs };

/* A Versus fighter's registration (docs/GAME.md 15.6): entity 1 is player 1, card 1; entity 2 player 2, card 2; each
 * fights its card's registration VS_BATTLE_SETUP.fighters[player][VS_CURRENT_BATTLE], VS_EQUIP row card x 40 + it.
 * None unless the battle number is one of the setup's and the entity's species is that registration's as Versus mode
 * read it (VS_DIGIMON_P1/P2_PTR): the attract demo fights no registration, so stale rows never reach it. */
LendSource vs_source(uint8_t id, uint32_t entity) {
    constexpr uint32_t VS_BATTLE_SETUP = 0x800716A8u, VS_CURRENT_BATTLE = 0x80135264u, VS_DIGIMON_PTR = 0x8013526Cu;
    const int battle = (int16_t)psx_mod_read_half(VS_CURRENT_BATTLE);
    if ((id != 1 && id != 2) || !entity || battle < 0 || battle >= 5 ||
        battle >= psx_mod_read_byte(VS_BATTLE_SETUP + 11))
        return {LendSource::None, 0};
    const uint32_t player = id - 1u, reg = psx_mod_read_byte(VS_BATTLE_SETUP + player * 5 + (uint32_t)battle);
    const uint32_t half = psx_mod_read_word(VS_DIGIMON_PTR + player * 4);
    if (reg >= 40 || half < 0x80000000u || half >= 0x80200000u ||
        psx_mod_read_byte(half + reg * 0x40 + 0x1C) != (psx_mod_read_word(entity) & 0xFFu))
        return {LendSource::None, 0};
    return {LendSource::Versus, (uint8_t)(player * 40 + reg)};
}

void lend_fighters(Fight mode) {
    content_move_fought_clear();  /* Ruling A: every combat start, lent or not, so no lost fight's entry is learned */
    if (!active() && !moves_on()) return;
    const uint32_t cd = psx_mod_read_word(COMBAT_DATA_PTR);
    const int last = (int16_t)psx_mod_read_half(ENEMY_COUNT);
    int types[MAX_LENDS], n = 0;
    uint32_t entities[MAX_LENDS];
    LendSource sources[MAX_LENDS];
    for (int i = 0; i <= last && i < MAX_LENDS && cd >= 0x80000000u && cd < 0x80200000u; ++i) {
        const uint8_t id = psx_mod_read_byte(cd + ENTITY_IDS + (uint32_t)i);
        const uint32_t p = id < 10 ? psx_mod_read_word(ENTITY_TABLE + id * 4u) : 0;
        const bool ok = p >= 0x80000000u && p < 0x80200000u;
        entities[n] = ok ? p : 0;
        sources[n] = mode == Fight::Vs ? vs_source(id, entities[n])
                     : i == 0          ? LendSource{LendSource::Partner, 0}
                     : mode == Fight::Btl && id >= 2 ? LendSource{LendSource::Record, (uint8_t)(id - 2)}
                                                     : LendSource{LendSource::None, 0};
        types[n++] = ok ? (int)psx_mod_read_word(p) : -1;
    }
    content_move_restore();
    content_finisher_lend(types, n);
    content_move_lend(types, entities, sources, n);
}

/* STD_runMatch(Entity* opponent) (a0): the round's intro (STD_runIntro, src/std/std_setup.c:404-407) starts the partner's
 * first equipped move (src/std/std_main.c:2699-2705) before STD_combatMain's STD_combatSetup reaches the lend (:5590-5591):
 * the pack moves are lent now for the partner and its opponent, so a pack-only loadout's intro has a move to start and
 * needs no CONFIRM. STD_initializeEFEEngine then restores and lends again, finishers first, as every mode does. */
void lend_intro(uint32_t opponent) {
    const uint32_t partner = psx_mod_read_word(ENTITY_TABLE + 4);
    const bool ok = opponent >= 0x80000000u && opponent < 0x80200000u;
    const int types[2] = {(int)psx_mod_read_word(partner), ok ? (int)psx_mod_read_word(opponent) : -1};
    const uint32_t entities[2] = {partner, ok ? opponent : 0};
    const LendSource sources[2] = {{LendSource::Partner, 0}, {LendSource::None, 0}};
    content_move_lend(types, entities, sources, 2);
}

/* VS__runIntro (src/vs/vs_intro.c:360, each battle after VS_loadFighterEntities, src/vs/vs_scene.c:1083-1095): the
 * intro's camera chase starts each fighter's first equipped move that is not 0xFF, and with none the fighter walks on
 * until CONFIRM (src/vs/vs_camera.c:604-611, vs_intro.c:395-406); then VS__combatInit gives a player's command menu a
 * command for each slot that is not 0xFF (vs_combat.c:384-436), before VS__combatSetup's VS_initializeEFEEngine reaches
 * the lend (:799). The registrations' pack moves (vs_source) are lent now, so a pack-only registration's intro has a
 * move to start and its slot is a command a player can give; the lend there restores and lends again, finishers
 * first, as every mode does. */
void lend_vs_init() {
    int types[2];
    uint32_t entities[2];
    LendSource sources[2];
    for (uint32_t i = 0; i < 2; ++i) {
        const uint32_t p = psx_mod_read_word(ENTITY_TABLE + (i + 1) * 4u);
        const bool ok = p >= 0x80000000u && p < 0x80200000u;
        entities[i] = ok ? p : 0;
        types[i] = ok ? (int)psx_mod_read_word(p) : -1;
        sources[i] = vs_source((uint8_t)(i + 1), entities[i]);
    }
    content_move_lend(types, entities, sources, 2);
}

/* Every fight exit: the pack moves first, then the finishers. fought: a field battle's, whose lent numbers MOVE_FOUGHT
 * keeps for its battleMoveLearning (content_move_lend.h). */
void restore_all(bool fought = false) {
    content_move_restore(fought);
    content_finisher_restore();
}

/* *_handleEFEFileLoaded(EfeLoad* ld) (a0): the file queue's finish callback (a jalr, tickFileReadQueue) once the CD
 * read of effect ld->moves[-1] into ld->model->mmdPtr ends, before *_setupLoadedEFEFile parses it. EfeLoad: moves at
 * +8, model at +0x10; ModelComponent: mmdPtr at +0xC (include/dw/efe.h, model.h). */
void serve(uint32_t ld) {
    if (ld < 0x80000000u || ld >= 0x80200000u) return;
    const uint32_t moves = psx_mod_read_word(ld + 8), model = psx_mod_read_word(ld + 0x10);
    if (moves < 0x80000002u || moves >= 0x80200000u || model < 0x80000000u || model >= 0x80200000u) return;
    const uint32_t buf = psx_mod_read_word(model + 0xC);
    if (buf >= 0x80000000u && buf + CONTENT_EFFECT_MAX <= 0x80200000u)
        content_move_effect((int16_t)psx_mod_read_half(moves - 2), buf) ||
            content_finisher_effect((int16_t)psx_mod_read_half(moves - 2), buf);
}

/* Each override: inert unless active() or moves_on(), counted by its caller's backend (a literal name per hook: DW_HOOK_COUNT keeps
 * it static), then the action. Declines, so the stock body runs. */
#define FINISHER_HOOK(fn, counter, action)               \
    int fn(struct CPUState* cpu) {                       \
        (void)cpu;                                       \
        if (!active() && !moves_on()) return 0;          \
        DW_HOOK_COUNT("content.finisher.hook." counter); \
        action;                                          \
        return 0;                                        \
    }

/* *_initializeEFEEngine(char* base): restore, then lend. BTL_REL 0x8006605C (src/btl/battle_effect.c:2122), STD_REL
 * 0x8006E744 (src/std/std_effect.c:2227), VS_REL 0x80064814 (src/vs/vs_effect.c:1858). Each combat start reaches
 * lend_fighters while dw.content is ready (its own gate follows); counted as FINISHER_HOOK counts. Declines. */
#define EFE_INIT_HOOK(fn, counter, mode)                                                      \
    int fn(struct CPUState* cpu) {                                                            \
        (void)cpu;                                                                            \
        if (!dw_content_ready()) return 0;                                                    \
        if (active() || moves_on()) DW_HOOK_COUNT("content.finisher.hook." counter);          \
        lend_fighters(mode);                                                                  \
        return 0;                                                                             \
    }
EFE_INIT_HOOK(ov_efe_init_btl, "efe_init", Fight::Btl)
EFE_INIT_HOOK(ov_efe_init_std, "efe_init_std", Fight::Std)
EFE_INIT_HOOK(ov_efe_init_vs, "efe_init_vs", Fight::Vs)
#undef EFE_INIT_HOOK
/* STD_runMatch (STD_REL 0x80057510, src/std/std_setup.c:400): the intro's lend. */
FINISHER_HOOK(ov_run_match_std, "run_match_std", lend_intro(cpu->gpr[4]))
/* VS__runIntro (the main executable's 0x800F23D0): the intro's and the command menu's lend. */
FINISHER_HOOK(ov_run_intro_vs, "run_intro_vs", lend_vs_init())
/* Every exit of a fight (win, loss, flight; each tournament round; a versus result) passes these: restore.
 * BTL_removeCombatObjects (BTL_REL 0x80058F98, src/btl/battle_main.c:818, from BTL_deinitializeCombat);
 * STD_removeCombatObjects (STD_REL 0x80060998, std_main.c:1546, from STD_deinitializeCombat, :4532);
 * VS__deinitializeStatusEffects (the USA main executable's 0x800F4AA8, vs_combat.c:1370, from VS__deinitializeCombat,
 * :1268). */
FINISHER_HOOK(ov_combat_end_btl, "combat_end", restore_all(true))
FINISHER_HOOK(ov_combat_end_std, "combat_end_std", restore_all())
FINISHER_HOOK(ov_combat_end_vs, "combat_end_vs", restore_all())
/* *_handleEFEFileLoaded: serve. BTL_REL 0x800657EC (battle_effect.c:1859), STD_REL 0x8006DED4 (std_effect.c:1964),
 * VS_REL 0x80063FA4 (vs_effect.c:1595). */
FINISHER_HOOK(ov_efe_loaded_btl, "efe_loaded", serve(cpu->gpr[4]))
FINISHER_HOOK(ov_efe_loaded_std, "efe_loaded_std", serve(cpu->gpr[4]))
FINISHER_HOOK(ov_efe_loaded_vs, "efe_loaded_vs", serve(cpu->gpr[4]))
#undef FINISHER_HOOK

/* The multiplier of move m cast by the Digimon entity at attacker: the record whose L is m and whose type is the
 * attacker's (int32 at +0): two_hit gives 2 (1.5's "second hit" is twice the damage of the one hit), else its row's
 * byte 15, 0 counting as 1. 1 for anything else: only a lent L is ever multiplied. */
int multiplier(uint32_t attacker, int m) {
    if (attacker < 0x80000000u || attacker >= 0x80200000u) return 1;
    const uint32_t t = psx_mod_read_word(attacker);
    for (uint32_t i = 0; i < MAX_LENDS; ++i) {
        const uint32_t rec = psx_mod_read_word(LEND + i * 4);  /* {L, type, multiplier, flags}, little-endian */
        if ((rec & 0xFF) && (int)(rec & 0xFF) == m && (rec >> 8 & 0xFF) == t)
            return rec >> 24 & FLAG_TWO_HIT ? 2 : std::max(1, (int)(rec >> 16 & 0xFF));
    }
    return 1;
}

/* *_calculateDamage(DigimonEntity* attacker, DigimonEntity* defender, int16_t move) -> v0, the damage 1-9999: every
 * hit's damage (BTL_REL 0x8005BEB8, src/btl/battle_main.c:1988, called at :2142 and :2193; STD_REL 0x80063EA0,
 * std_main.c:5967; VS_rollAttackOutcome, VS_REL 0x8005BB24, vs_main.c:346, the same function). A wrap: when the move
 * is a lent L cast by its lender's type with a multiplier above 1, the original runs (func_override_call_original:
 * dw.core's guarded patches inside it run, tools/check_mod_collisions.py ALLOW) and v0 = max(1, min(9999, v0 * k)).
 * Otherwise it declines before anything runs, so the original runs once, as stock. */
#define DAMAGE_WRAP(fn, counter)                                                                  \
    int fn(struct CPUState* cpu) {                                                                \
        if (!active()) return 0;                                                                  \
        const int k = multiplier(cpu->gpr[4], (int16_t)cpu->gpr[6]);                              \
        if (k <= 1) return 0;                                                                     \
        DW_HOOK_COUNT("content.finisher.hook." counter);                                          \
        func_override_call_original(cpu);                                                         \
        cpu->gpr[2] = (uint32_t)std::clamp<int64_t>((int64_t)(int32_t)cpu->gpr[2] * k, 1, 9999); \
        return 1;                                                                                 \
    }
DAMAGE_WRAP(ov_damage_btl, "damage_btl")
DAMAGE_WRAP(ov_damage_std, "damage_std")
DAMAGE_WRAP(ov_damage_vs, "damage_vs")
#undef DAMAGE_WRAP

/* partnerTickSleep (src/main/partner.c:278), sub-state 2: once the tamer's animation ends, the partner plays 11 and
 * sub-state 3 follows (:303-308, the jal at 0x800DDB30). For a partner whose entry has a sleep_anim, the override does
 * that with sleep_anim: startAnimation(partner, sleep_anim) run as the site's own call (return address 0x800DDB38),
 * then the sub-state byte, then it returns as the stock body would. Every other call declines, so the rest of the
 * sleep (the fade, sleepRegen, the save prompt, the wake-up) and every other index-11 moment stay stock. */
constexpr uint32_t PARTNER_SUB_STATE = 0x80134C5Cu;  /* int8 */
constexpr uint32_t TAMER = 0x8015576Cu, PARTNER = 0x801557A8u;  /* Entity: type +0, animPtr +8, animFrame +0x1C,
                                                                 * frameCount +0x1E (include/dw/entity.h) */
constexpr uint32_t START_ANIMATION = 0x800C1A04u, SLEEP_SITE_RA = 0x800DDB38u;
constexpr int32_t SLEEP_CYCLES = 24;  /* the stock body's instructions on this path, besides the call (not measured) */

/* Entry id of the table species t is drawn with (animPtr at tbl) starts an animation that ends (content_anim_ends,
 * with t's DIGIMON_DATA boneCount). The loader checked the model's own table; this covers a model the read fell back
 * to, whose entry may be missing, empty or a loop (an idle or a walk: sub-state 3 would wait for its end forever, with
 * the clock stopped). The model's bytes from the table on, at most CONTENT_MODEL_MAX, are read once per bedtime. */
bool sleep_anim_ends(uint32_t tbl, uint32_t id, int t) {
    if (tbl < 0x80000000u || tbl >= 0x80200000u || t < 0 || t >= (int)CONTENT_N_ROWS) return false;
    const uint32_t n = std::min<uint32_t>(CONTENT_MODEL_MAX, 0x80200000u - tbl) & ~3u;
    std::vector<uint8_t> b(n);
    for (uint32_t k = 0; k < n; k += 4) {
        const uint32_t w = psx_mod_read_word(tbl + k);
        for (int j = 0; j < 4; ++j) b[k + j] = (uint8_t)(w >> (8 * j));
    }
    const int bones = (int)psx_mod_read_word(A + CONTENT_OFF_DIGIMON_DATA + (uint32_t)t * CONTENT_STRIDE_DIGIMON_DATA +
                                             20);
    return content_anim_ends(b.data(), n, id, bones) == 1;
}

int ov_sleep(struct CPUState* cpu) {
    if (g_sleep.empty() || !dw_content_ready() || (int8_t)psx_mod_read_byte(PARTNER_SUB_STATE) != 2) return 0;
    const int t = (int)psx_mod_read_word(PARTNER);
    const ContentEntry* e = entry_of(t);
    const auto s = e ? g_sleep.find(e->key) : g_sleep.end();
    if (s == g_sleep.end() || (int16_t)psx_mod_read_half(TAMER + 0x1C) < (int16_t)psx_mod_read_half(TAMER + 0x1E) ||
        !sleep_anim_ends(psx_mod_read_word(PARTNER + 8), s->second, t))
        return 0;
    DW_HOOK_COUNT("content.sleep.hook");
    psx_mod_call_guest(cpu, START_ANIMATION, SLEEP_SITE_RA, PARTNER, s->second, 0, 0);
    psx_mod_write_byte(PARTNER_SUB_STATE, 3);
    return 1;
}

/* The addresses as #defines: gen_content_core.py's override scan (check_hooked, check_mod_collisions.py) reads them. */
#define FN_BTL_EFE_INIT 0x8006605Cu    /* BTL_initializeEFEEngine */
#define FN_BTL_COMBAT_END 0x80058F98u  /* BTL_removeCombatObjects */
#define FN_BTL_EFE_LOADED 0x800657ECu  /* BTL_handleEFEFileLoaded */
#define FN_STD_EFE_INIT 0x8006E744u    /* STD_initializeEFEEngine */
#define FN_STD_COMBAT_END 0x80060998u  /* STD_removeCombatObjects */
#define FN_STD_EFE_LOADED 0x8006DED4u  /* STD_handleEFEFileLoaded */
#define FN_STD_RUN_MATCH 0x80057510u   /* STD_runMatch */
#define FN_VS_EFE_INIT 0x80064814u     /* VS_initializeEFEEngine */
#define FN_VS_RUN_INTRO 0x800F23D0u    /* VS__runIntro (main executable) */
#define FN_VS_COMBAT_END 0x800F4AA8u   /* VS__deinitializeStatusEffects (main executable) */
#define FN_VS_EFE_LOADED 0x80063FA4u   /* VS_handleEFEFileLoaded */
#define FN_BTL_DAMAGE 0x8005BEB8u      /* BTL_calculateDamage */
#define FN_STD_DAMAGE 0x80063EA0u      /* STD_calculateDamage */
#define FN_VS_DAMAGE 0x8005BB24u       /* VS_rollAttackOutcome */
#define FN_PARTNER_SLEEP 0x800DDA08u   /* partnerTickSleep (main executable) */
}  // namespace

PSX_MOD_CONSTRUCTOR(content_finisher_register) {
    /* Each function's first four words on the stock disc: in its overlay (BTL_REL, STD_REL, VS_REL.BIN), or the main
     * executable for VS__deinitializeStatusEffects. The three *_initializeEFEEngine prologues are the same four words
     * at three addresses: no other overlay holds a guard's words at its address (checked over every *_REL.BIN). */
    static const uint32_t g_efe_init[] = {0x27BDFFE8u, 0xAFBF0014u, 0xAFB00010u, 0x00808021u};
    static const uint32_t g_end_btl[] = {0x27BDFFE0u, 0xAFBF0018u, 0xAFB10014u, 0xAFB00010u};
    static const uint32_t g_end_std[] = {0x27BDFFE0u, 0xAFBF0018u, 0xAFB10014u, 0x8F859220u};
    static const uint32_t g_end_vs[] = {0x27BDFFE0u, 0xAFBF0018u, 0x3C018013u, 0xAFB10014u};
    static const uint32_t g_loaded_btl[] = {0x00802821u, 0x3C048006u, 0xAF8095A0u, 0x08038E49u};
    static const uint32_t g_loaded_std[] = {0x00802821u, 0x3C048007u, 0xAF80968Cu, 0x08038E49u};
    static const uint32_t g_loaded_vs[] = {0x00802821u, 0x3C048006u, 0xAF8097B8u, 0x08038E49u};
    psx_mod_register_function_override("dw.content:efe_init_btl", FN_BTL_EFE_INIT, ov_efe_init_btl, g_efe_init, 4, 0);
    psx_mod_register_function_override("dw.content:combat_end_btl", FN_BTL_COMBAT_END, ov_combat_end_btl, g_end_btl, 4,
                                       0);
    psx_mod_register_function_override("dw.content:efe_loaded_btl", FN_BTL_EFE_LOADED, ov_efe_loaded_btl, g_loaded_btl,
                                       4, 0);
    psx_mod_register_function_override("dw.content:efe_init_std", FN_STD_EFE_INIT, ov_efe_init_std, g_efe_init, 4, 0);
    psx_mod_register_function_override("dw.content:combat_end_std", FN_STD_COMBAT_END, ov_combat_end_std, g_end_std, 4,
                                       0);
    psx_mod_register_function_override("dw.content:efe_loaded_std", FN_STD_EFE_LOADED, ov_efe_loaded_std, g_loaded_std,
                                       4, 0);
    /* STD_runMatch: its stock prologue (no other overlay holds these words at its address: checked over every *_REL.BIN). */
    static const uint32_t g_run_match[] = {0x27BDFFE8u, 0x3C018013u, 0xAFBF0014u, 0xAFB00010u};
    psx_mod_register_function_override("dw.content:run_match_std", FN_STD_RUN_MATCH, ov_run_match_std, g_run_match, 4,
                                       0);
    psx_mod_register_function_override("dw.content:efe_init_vs", FN_VS_EFE_INIT, ov_efe_init_vs, g_efe_init, 4, 0);
    static const uint32_t g_intro_vs[] = {0x27BDFFE0u, 0xAFBF001Cu, 0xAFB20018u, 0xAFB10014u};
    psx_mod_register_function_override("dw.content:run_intro_vs", FN_VS_RUN_INTRO, ov_run_intro_vs, g_intro_vs, 4, 0);
    psx_mod_register_function_override("dw.content:combat_end_vs", FN_VS_COMBAT_END, ov_combat_end_vs, g_end_vs, 4, 0);
    psx_mod_register_function_override("dw.content:efe_loaded_vs", FN_VS_EFE_LOADED, ov_efe_loaded_vs, g_loaded_vs, 4,
                                       0);
    /* The damage wraps (BTL_REL and STD_REL hold the same four words at their two addresses; VS_REL its own). Wraps
     * charge their own cycles: the original runs. */
    static const uint32_t g_damage[] = {0x27BDFFD0u, 0xAFBF0020u, 0xAFB3001Cu, 0xAFB20018u};
    static const uint32_t g_damage_vs[] = {0x27BDFFD8u, 0xAFBF0018u, 0x3C038012u, 0xAFB10014u};
    psx_mod_register_function_override("dw.content:damage_btl", FN_BTL_DAMAGE, ov_damage_btl, g_damage, 4,
                                       FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:damage_std", FN_STD_DAMAGE, ov_damage_std, g_damage, 4,
                                       FO_CREDIT_SELF);
    psx_mod_register_function_override("dw.content:damage_vs", FN_VS_DAMAGE, ov_damage_vs, g_damage_vs, 4,
                                       FO_CREDIT_SELF);
    /* partnerTickSleep: its stock prologue. The guest call charges its own cycles. */
    static const uint32_t g_sleep_guard[] = {0x83829130u, 0x27BDFFE8u, 0x2C410008u, 0x102000B7u};
    psx_mod_register_function_override("dw.content:sleep", FN_PARTNER_SLEEP, ov_sleep, g_sleep_guard, 4, SLEEP_CYCLES);
}
