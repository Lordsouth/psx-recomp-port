/* Port services: see content_services.h. The responder was dw_market.c's, the dw.newmaps.market plugin's, until Part 8
 * Phase B; dw.content always runs it, so a talk never waits on a plugin that is off.
 *
 * The talk and the responder share unsaved pstats (a reset clears a half-done request; content_services.inc names them):
 * SERVICE_P_REQ the request, set to 0 here once answered; SERVICE_P_RESULT open's answer (0 can buy, 1 an Ultimate, 2 a
 * Sukamon, 3 nothing at the next level) or the check's (0 the pick may be bought); SERVICE_P_STAGE the partner's level
 * (1 Fresh .. 4 Champion); SERVICE_P_PAGE.. the page's species, 0xFF an empty entry; SERVICE_P_PICK the chosen species.
 * The talk shows the names with text code 07, so they come from the player's disc.
 *
 * Requests 1, 2 and 4 are answered at VBlank (the talk waits a frame at a time). Request 3 is answered in the game's own
 * partner tick, at tickConditions' entry, once the script is over and the partner and tamer are idle: it starts the
 * evolution as natural evolution does (evolution.c:920-922, partner_impl.c:2128-2145), so EVL_applyEvolution gives the
 * full gains, the Tamer level (it needs IS_SCRIPT_PAUSED == 1, evl.c:1400) and the +96 h. HAS_USED_EVOITEM is cleared
 * first: it would skip all three. With PARTNER_STATE 13 the function's own natural branch and tail leave the target be.
 * It keeps tickConditions' own guards (field, game time running, no fade) and evolves only into a species the partner
 * may buy at that moment (next_level_list), so a stale or poked pick is dropped (counted as
 * content.service.paid_pick_dropped: the talk checked the same list before it paid, so it should never count). A
 * Sukamon gets the virus-bar path's backups, the bar included. While request 3 waits, the talk refuses to start another
 * (it tests SERVICE_P_REQ first).
 *
 * The bound and deny list are generated from the player's disc; the level lui/addiu points at DIGIMON_DATA, or at the
 * content system's arena copy of it (docs/INTERNALS.md 3.6). Every value lives in guest memory, so savestates and
 * rewind have nothing to do. */
#include "content_services.h"

#include <algorithm>
#include <iterator>

namespace {
#include "content_services.inc"  /* tools/gen_market.py */
}

bool content_service_known(const std::string& name) { return name == "market_evolution"; }

std::vector<uint8_t> content_service_script(int owner) {
    std::vector<uint8_t> b(std::begin(k_service_script), std::end(k_service_script));
    b[2] = (uint8_t)owner;  /* the section number, a u16 whose high byte stays 0 */
    for (const uint16_t at : k_service_owner_at) b[at] = (uint8_t)owner;
    return b;
}

#ifndef CONTENT_OFFLINE
#include "cpu_state.h"
#include "mod_plugins.h"

#include "dw_content_layout.inc"

namespace {
constexpr uint32_t PSTATS = 0x801BE031u;          /* u8[256] (docs/GAME.md 4.7) */
constexpr int P_SUKA_BACKUP = 5;                  /* the species a Sukamon goes back to (partner.c:1154) */
constexpr uint32_t TAMER_SET_STATE = 0x800AA188u, PARTNER_SET_STATE = 0x800DF4D0u;
constexpr uint32_t LEVEL_LUI = 0x800A9150u;       /* tickConditions: lui v0 / addiu v0 of &DIGIMON_DATA[0].level */
constexpr uint32_t PARTNER_TYPE = 0x801557A8u;    /* PARTNER_ENTITY.type */
constexpr uint32_t PARTNER_BASE = 0x801557E0u;    /* Stats.base: off, def, speed, brain; +0x10 hp, +0x12 mp */
constexpr uint32_t PARA_SUKA_BACKUP = 0x801384D6u; /* PARTNER_PARA.sukaBackupHP, MP, Off, Def, Speed, Brain (i16) */
constexpr uint32_t PARA_VIRUS_BAR = 0x8013847Eu;  /* PARTNER_PARA.virusBar (i16, +0x1E) */
constexpr uint32_t PARTNER_STATE = 0x80134C5Bu, TAMER_STATE = 0x80134C91u;
constexpr uint32_t EVOLUTION_TARGET = 0x80134E50u, HAS_USED_EVOITEM = 0x80134E52u;  /* i16; u8 */
constexpr uint32_t IS_SCRIPT_PAUSED = 0x80134FF4u; /* 1: no script running */
constexpr uint32_t GAME_STATE = 0x80134F0Au;      /* tickConditions' own guards (partner_impl.c:2072-2074): 0 on the field, */
constexpr uint32_t GAMETIME_RUNNING = 0x80134E20u; /* IS_GAMETIME_RUNNING nonzero, */
constexpr uint32_t FADE_PROTECTION = 0x80134CB8u; /* and this not 1 */
constexpr uint32_t STOCK_LEVEL_BASE = 0x8012CED1u; /* &DIGIMON_DATA[0].level on stock, or in dw.core's arena copy: */
constexpr uint32_t DD_STRIDE = 0x34u, DD_LEVEL = 0x1Du;
constexpr uint32_t CORE_LEVEL_BASE = CONTENT_ARENA_BASE + CONTENT_OFF_DIGIMON_DATA + DD_LEVEL;
constexpr uint32_t SUKAMON = 0x27;
constexpr uint32_t N_SPECIES = 0xB4;              /* stock's loadMMD rejects type >= 0xB4; the roster grows its tables to it */
constexpr uint32_t MAX_ID = 0xFF;                 /* a pick is a byte pstat and 0xFF ends a page */

uint8_t pstat(int n) { return psx_mod_read_byte(PSTATS + (uint32_t)n); }
void set_pstat(int n, uint8_t v) { psx_mod_write_byte(PSTATS + (uint32_t)n, v); }

/* &DIGIMON_DATA[0].level as tickConditions loads it; 0 if the code there is not that lui/addiu pair. */
uint32_t level_base() {
    const uint32_t hi = psx_mod_read_word(LEVEL_LUI), lo = psx_mod_read_word(LEVEL_LUI + 4);
    if ((hi >> 16) != 0x3C02u || (lo >> 16) != 0x2442u) return 0;
    return (hi << 16) + (uint32_t)(int32_t)(int16_t)lo;
}

template <size_t N>
bool has(const uint8_t (&ids)[N], uint32_t s) { return std::find(std::begin(ids), std::end(ids), s) != std::end(ids); }

/* The species a partner at the level below may become: DIGIMON_DATA level == `level`, in id order, s >= 1, below the
 * running setup's partner-table bound (SERVICE_STOCK_BOUND plus k_service_allow with the roster off, every id below
 * 0xB4 with its relocation live), not in the deny list. The partner's own species is a level below, so it is never in
 * it. Nothing on an executable whose level lui/addiu is neither stock's nor the arena's. */
std::vector<uint8_t> next_level_list(uint8_t level) {
    std::vector<uint8_t> out;
    const uint32_t lv = level_base();
    const uint32_t bound = psx_mod_read_word(SERVICE_ROSTER_DETECT) == SERVICE_ROSTER_DETECT_WORD ? N_SPECIES
                                                                                                  : SERVICE_STOCK_BOUND;
    if (lv != STOCK_LEVEL_BASE && lv != CORE_LEVEL_BASE) return out;
    for (uint32_t s = 1; s < MAX_ID; ++s)
        if ((s < bound || has(k_service_allow, s)) && !has(k_service_deny, s) && psx_mod_read_byte(lv + s * DD_STRIDE) == level)
            out.push_back((uint8_t)s);
    return out;
}

/* The partner's level; 0 for a type past the stock table. */
uint8_t partner_level() {
    const uint32_t lv = level_base(), cur = psx_mod_read_word(PARTNER_TYPE);
    return lv && cur < N_SPECIES ? psx_mod_read_byte(lv + cur * DD_STRIDE) : 0;
}

/* What the partner may buy now: the next level's list for a partner of level 1-4, else nothing. */
std::vector<uint8_t> for_sale(uint8_t level) { return level >= 1 && level <= 4 ? next_level_list(level + 1) : std::vector<uint8_t>{}; }

bool listed(const std::vector<uint8_t>& list, uint8_t s) { return std::find(list.begin(), list.end(), s) != list.end(); }

void put_page(const std::vector<uint8_t>& list, size_t first) {
    for (size_t k = 0; k < SERVICE_PAGE; ++k) set_pstat(SERVICE_P_PAGE + (int)k, first + k < list.size() ? list[first + k] : 0xFF);
}
}  // namespace

void content_service_vblank() {
    const uint8_t req = pstat(SERVICE_P_REQ);
    if (req != 1 && req != 2 && req != 4) return;
    const uint8_t level = partner_level();
    const std::vector<uint8_t> list = for_sale(level);
    if (req == 1) {
        set_pstat(SERVICE_P_RESULT, level == 5 ? 1 : psx_mod_read_word(PARTNER_TYPE) == SUKAMON ? 2 : list.empty() ? 3 : 0);
        set_pstat(SERVICE_P_STAGE, level);
        put_page(list, 0);
    } else if (req == 4) {  /* the pick, before the talk takes anything */
        set_pstat(SERVICE_P_RESULT, listed(list, pstat(SERVICE_P_PICK)) ? 0 : 1);
    } else {  /* the next page after the one whose first entry is in SERVICE_P_PAGE */
        size_t at = 0;
        while (at < list.size() && list[at] != pstat(SERVICE_P_PAGE)) ++at;
        const size_t next = (at / SERVICE_PAGE + 1) * SERVICE_PAGE;
        put_page(list, next < list.size() ? next : 0);
    }
    set_pstat(SERVICE_P_REQ, 0);
}

void content_service_tick(struct CPUState* cpu) {
    if (pstat(SERVICE_P_REQ) != 3 || psx_mod_read_word(IS_SCRIPT_PAUSED) != 1 || psx_mod_read_byte(PARTNER_STATE) != 1 ||
        psx_mod_read_byte(TAMER_STATE) != 0 || psx_mod_read_byte(GAME_STATE) != 0 ||
        psx_mod_read_byte(GAMETIME_RUNNING) == 0 || psx_mod_read_word(FADE_PROTECTION) == 1)
        return;
    set_pstat(SERVICE_P_REQ, 0);
    const uint8_t target = pstat(SERVICE_P_PICK);
    if (!listed(for_sale(partner_level()), target)) {  /* only a species the partner may buy now (0xFF never is) */
        psx_mod_counter_add("content.service.paid_pick_dropped", 1);
        return;
    }
    psx_mod_write_byte(HAS_USED_EVOITEM, 0);
    if (target == SUKAMON) {  /* the virus-bar path's backups (partner_impl.c:2128-2143) */
        set_pstat(P_SUKA_BACKUP, (uint8_t)psx_mod_read_word(PARTNER_TYPE));
        static const uint8_t from[6] = {0x10, 0x12, 0, 2, 4, 6};  /* hp, mp, off, def, speed, brain */
        for (uint32_t i = 0; i < 6; ++i) psx_mod_write_half(PARA_SUKA_BACKUP + 2u * i, psx_mod_read_half(PARTNER_BASE + from[i]));
        psx_mod_write_half(PARA_VIRUS_BAR, 0);
    }
    psx_mod_write_half(EVOLUTION_TARGET, target);
    psx_mod_call_guest(cpu, TAMER_SET_STATE, cpu->gpr[31], 6, 0, 0, 0);
    psx_mod_call_guest(cpu, PARTNER_SET_STATE, cpu->gpr[31], 13, 0, 0, 0);
}
#endif
