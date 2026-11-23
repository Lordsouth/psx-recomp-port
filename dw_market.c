/* dw.newmaps.market -- the plugin side of MetalEtemon's service (plan 2026-11-21-black-market, Tasks 2 and 6).
 *
 * His talk script and this file talk through unsaved pstats (a reset clears a half-done request):
 *   92  request: 1 open, 2 next page, 3 evolve, 4 check the pick; set to 0 here when done
 *   93  result of open: 0 can buy, 1 an Ultimate, 2 a Sukamon, 3 nothing at the next level; of the check: 0 the pick
 *       is one the partner may buy, 1 not (the script then refuses before it takes anything)
 *   94  the stage: the partner's level, 1 (Fresh to In-Training) .. 4 (Champion to Ultimate)
 *   95+ the page's species ids, MARKET_PAGE of them, 0xFF for an empty entry
 *   98  the chosen species
 * The script shows the names with text code 07, so they come from the player's disc.
 *
 * Requests 1, 2 and 4 are answered at VBlank (the script waits a frame at a time). Request 3 is answered in the game's own
 * partner tick, at tickConditions' entry, once the script is over and the partner and tamer are idle: it starts the
 * evolution as natural evolution does (evolution.c:920-922, partner_impl.c:2128-2145), so EVL_applyEvolution gives the
 * full gains, the Tamer level (it needs IS_SCRIPT_PAUSED == 1, evl.c:1400) and the +96 h. HAS_USED_EVOITEM is cleared
 * first: it would skip all three. With PARTNER_STATE 13 the function's own natural branch and tail leave the target be.
 * It keeps tickConditions' own guards (field, game time running, no fade) and evolves only into a species the partner
 * may buy at that moment (next_level_list), so a stale or poked pick is dropped (counted as market.paid_pick_dropped:
 * the script checked the same list before it paid, so it should never count). A Sukamon gets the virus-bar path's
 * backups, the bar included. While request 3 waits, his talk refuses to start another (the script tests 92 first).
 *
 * Stock and Digimon World 1.5 (which moved DIGIMON_DATA, so the level lui/addiu tells them apart; on stock it points at
 * the content system's arena copy, docs/INTERNALS.md 3.6) each have their own bound and deny list, generated from each disc; on 1.5 the deny list also depends on whether roster-15 is live.
 *
 * Every value lives in guest memory (pstats; the page is found from pstat 95), so savestates and rewind have nothing
 * to do. Entry hooks are selected by the plan, so this is inert with the feature off.
 */
#include <stdint.h>

#include "cpu_state.h"
#include "mod_plugins.h"

#include "content/dw_content_layout.inc"
#include "dw_hook_count.h"
#include "dw_market.inc"              /* MARKET_STOCK_BOUND, k_market_allow, k_market_deny_stock: ids only (gen_market.py) */

#define MARKET_PAGE 3                 /* names per box: tools/gen_market.py's PAGE (it asserts this) */

#define PSTATS            0x801BE031u /* u8[256] (docs/GAME.md 4.7) */
#define P_REQ 92
#define P_RESULT 93
#define P_STAGE 94
#define P_PAGE 95
#define P_PICK 98
#define P_SUKA_BACKUP 5               /* the species a Sukamon goes back to (partner.c:1154) */

#define TICK_CONDITIONS   0x800A8F38u
#define TAMER_SET_STATE   0x800AA188u
#define PARTNER_SET_STATE 0x800DF4D0u
#define LEVEL_LUI         0x800A9150u /* tickConditions: lui v0 / addiu v0 of &DIGIMON_DATA[0].level */
#define PARTNER_TYPE      0x801557A8u /* PARTNER_ENTITY.type */
#define PARTNER_BASE      0x801557E0u /* Stats.base: off, def, speed, brain; +0x10 hp, +0x12 mp */
#define PARA_SUKA_BACKUP  0x801384D6u /* PARTNER_PARA.sukaBackupHP, MP, Off, Def, Speed, Brain (i16) */
#define PARTNER_STATE     0x80134C5Bu
#define TAMER_STATE       0x80134C91u
#define EVOLUTION_TARGET  0x80134E50u /* i16 */
#define HAS_USED_EVOITEM  0x80134E52u
#define IS_SCRIPT_PAUSED  0x80134FF4u /* 1: no script running */
#define GAME_STATE        0x80134F0Au /* i8; tickConditions' own guards (partner_impl.c:2072-2074): 0 on the field, */
#define GAMETIME_RUNNING  0x80134E20u /* i8 IS_GAMETIME_RUNNING, nonzero, */
#define FADE_PROTECTION   0x80134CB8u /* i32, not 1 */
#define PARA_VIRUS_BAR    0x8013847Eu /* PARTNER_PARA.virusBar (i16, +0x1E) */
#define ROSTER_DETECT     0x8011D364u /* dw_roster.c's gate (ROSTER_DETECT_VADDR, MMD_NAMES[114]): */
#define ROSTER_DETECT_WORD 0x80133EDCu /* this while the roster is on (gen_market.py asserts both) */
#define STOCK_LEVEL_BASE  0x8012CED1u /* &DIGIMON_DATA[0].level on stock, */
#define CORE_LEVEL_BASE   (CONTENT_ARENA_BASE + CONTENT_OFF_DIGIMON_DATA + DD_LEVEL) /* ... in dw.core's arena copy */
#define DW15_LEVEL_BASE   0x801F431Du /* ... and on Digimon World 1.5, which moved the table (gen_market.py asserts it) */
#define ROSTER15_GATE     0x801F0D44u /* a word of 1.5's setDigimonRaised: roster-15's rewrite makes it ROSTER15_LIVE */
#define ROSTER15_LIVE     0x1020000Du /* (tools/gen_roster_dw15.py SET_NEW[1]; gen_market.py asserts both) */

#define CURRENT_SCREEN    0x80134DA8u
#define P_PREDEFINED 0xFA             /* 1: the next fight is predefined (docs/GAME.md 6.1) */
#define HOST_ROW 42                   /* GCAN07, the hideout's host: tools/gen_market.py's HOST (it asserts this) */

#define SUKAMON 0x27
#define N_SPECIES 0xB4                /* stock's loadMMD rejects type >= 0xB4, and the roster grows its tables to it */
#define MAX_ID 0xFF                   /* a pick is a byte pstat and 0xFF ends a page: 1.5 sells up to 254 */
#define DD_STRIDE 0x34u
#define DD_LEVEL 0x1Du

static uint8_t pstat(int n) { return psx_mod_read_byte(PSTATS + (uint32_t)n); }
static void set_pstat(int n, uint8_t v) { psx_mod_write_byte(PSTATS + (uint32_t)n, v); }

/* &DIGIMON_DATA[0].level as tickConditions loads it: 0x8012CED1 on stock, 0x801F431D on 1.5, which moved the table.
 * 0 if the code there is not that lui/addiu pair. */
static uint32_t level_base(void) {
    const uint32_t hi = psx_mod_read_word(LEVEL_LUI), lo = psx_mod_read_word(LEVEL_LUI + 4);
    if ((hi >> 16) != 0x3C02u || (lo >> 16) != 0x2442u)
        return 0;
    return (hi << 16) + (uint32_t)(int32_t)(int16_t)lo;
}

static int has(const uint8_t* ids, int n, uint32_t s) {
    for (int i = 0; i < n; i++)
        if (ids[i] == s)
            return 1;
    return 0;
}

/* The species a partner at the level below may become: DIGIMON_DATA level == `level`, in id order, s >= 1, below the
 * running setup's partner-table bound (stock: MARKET_STOCK_BOUND with the roster off, plus k_market_allow, every id
 * below 0xB4 with its relocation live; 1.5: MARKET_DW15_BOUND, its own lines at 180-240 included) and not in the edition's deny list (no gains row, missing anims, a
 * move off every EFE list; on 1.5 also a raised flag on a trigger its scripts use). The partner's own species is a
 * level below, so it is never in it. Nothing on an executable that is neither. Returns how many, at most `max`. */
static int next_level_list(uint8_t level, uint8_t* out, int max) {
    const uint32_t lv = level_base();
    int ndeny = sizeof k_market_deny_stock, n = 0;
    const uint8_t* deny = k_market_deny_stock;
    uint32_t bound = psx_mod_read_word(ROSTER_DETECT) == ROSTER_DETECT_WORD ? N_SPECIES : MARKET_STOCK_BOUND;
    if (lv == DW15_LEVEL_BASE) {
        const int r15 = psx_mod_read_word(ROSTER15_GATE) == ROSTER15_LIVE;
        deny = r15 ? k_market_deny_dw15_roster : k_market_deny_dw15;
        ndeny = r15 ? (int)sizeof k_market_deny_dw15_roster : (int)sizeof k_market_deny_dw15;
        bound = MARKET_DW15_BOUND;
    } else if (lv != STOCK_LEVEL_BASE && lv != CORE_LEVEL_BASE)
        return 0;
    for (uint32_t s = 1; s < MAX_ID && n < max; s++)
        if ((s < bound || has(k_market_allow, sizeof k_market_allow, s)) && !has(deny, ndeny, s)
            && psx_mod_read_byte(lv + s * DD_STRIDE) == level)
            out[n++] = (uint8_t)s;
    return n;
}

/* The partner's level. On 1.5 its own lines sit at 180 and up (ExVeemon, Guilmon, Renamon ...: DIGIMON_DATA holds 384
 * there), so a partner up to 0xFF buys too; past it pstat 5, Sukamon's backup, could not hold its id. */
static uint8_t partner_level(void) {
    const uint32_t lv = level_base(), cur = psx_mod_read_word(PARTNER_TYPE);
    return lv && cur < (lv == DW15_LEVEL_BASE ? 0x100u : N_SPECIES) ? psx_mod_read_byte(lv + cur * DD_STRIDE) : 0;
}

static void put_page(const uint8_t* list, int n, int first) {
    for (int k = 0; k < MARKET_PAGE; k++)
        set_pstat(P_PAGE + k, first + k < n ? list[first + k] : 0xFF);
}

static void market_vblank(void) {
    uint8_t list[MAX_ID];
    /* A flee from a goon's predefined fight on BMHD1 lands on GCAN07, whose arrival leaves pstat 0xFA set (every market
     * screen's own arrival clears it): with no script running it is stale there, so the next fight is not hijacked. */
    if (psx_mod_game_started() && psx_mod_read_byte(CURRENT_SCREEN) == HOST_ROW && pstat(P_PREDEFINED) == 1
        && psx_mod_read_word(IS_SCRIPT_PAUSED) == 1)
        set_pstat(P_PREDEFINED, 0);
    const uint8_t req = psx_mod_game_started() ? pstat(P_REQ) : 0;
    if (req != 1 && req != 2 && req != 4)
        return;
    const uint32_t cur = psx_mod_read_word(PARTNER_TYPE);
    const uint8_t level = partner_level();
    const int n = level >= 1 && level <= 4 ? next_level_list(level + 1, list, MAX_ID) : 0;
    if (req == 1) {
        set_pstat(P_RESULT, level == 5 ? 1 : cur == SUKAMON ? 2 : n == 0 ? 3 : 0);
        set_pstat(P_STAGE, level);
        put_page(list, n, 0);
    } else if (req == 4) {                             /* the pick, before the script takes anything */
        set_pstat(P_RESULT, has(list, n, pstat(P_PICK)) ? 0 : 1);
    } else {                                           /* the next page after the one whose first entry is in 95 */
        int at = 0;
        while (at < n && list[at] != pstat(P_PAGE))
            at++;
        const int next = (at / MARKET_PAGE + 1) * MARKET_PAGE;
        put_page(list, n, next < n ? next : 0);
    }
    set_pstat(P_REQ, 0);
}

static void market_tick_conditions(struct CPUState* cpu, uint32_t address) {
    (void)address;
    uint8_t list[MAX_ID];
    DW_HOOK_COUNT("market.hook.tickConditions");
    if (pstat(P_REQ) != 3 || psx_mod_read_word(IS_SCRIPT_PAUSED) != 1 || psx_mod_read_byte(PARTNER_STATE) != 1
        || psx_mod_read_byte(TAMER_STATE) != 0 || psx_mod_read_byte(GAME_STATE) != 0
        || psx_mod_read_byte(GAMETIME_RUNNING) == 0 || psx_mod_read_word(FADE_PROTECTION) == 1)
        return;
    set_pstat(P_REQ, 0);
    const uint8_t target = pstat(P_PICK), level = partner_level();
    const int n = level >= 1 && level <= 4 ? next_level_list(level + 1, list, MAX_ID) : 0;
    if (!has(list, n, target)) {                       /* only a species the partner may buy now (0xFF never is) */
        psx_mod_counter_add("market.paid_pick_dropped", 1);
        return;
    }
    psx_mod_write_byte(HAS_USED_EVOITEM, 0);
    if (target == SUKAMON) {                           /* the virus-bar path's backups (partner_impl.c:2128-2143) */
        set_pstat(P_SUKA_BACKUP, (uint8_t)psx_mod_read_word(PARTNER_TYPE));
        static const uint8_t from[6] = {0x10, 0x12, 0, 2, 4, 6};   /* hp, mp, off, def, speed, brain */
        for (int i = 0; i < 6; i++)
            psx_mod_write_half(PARA_SUKA_BACKUP + 2u * i, psx_mod_read_half(PARTNER_BASE + from[i]));
        psx_mod_write_half(PARA_VIRUS_BAR, 0);
    }
    psx_mod_write_half(EVOLUTION_TARGET, target);
    psx_mod_call_guest(cpu, TAMER_SET_STATE, cpu->gpr[31], 6, 0, 0, 0);
    psx_mod_call_guest(cpu, PARTNER_SET_STATE, cpu->gpr[31], 13, 0, 0, 0);
}

PSX_MOD_CONSTRUCTOR(dw_market_register) {
    psx_mod_register_vblank_plugin("dw.newmaps.market", market_vblank);
    psx_mod_register_function_entry_plugin("dw.newmaps.market", TICK_CONDITIONS, market_tick_conditions);
}
