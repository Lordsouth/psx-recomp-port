/* Expanded Roster: 52 more raisable Digimon, written into the content
 * system's species tables (docs/INTERNALS.md 3.6 and 4.1).
 *
 * The tables are dw.core's: every type-indexed table already has 255 rows in
 * the arena at 0x9F000000, the core's guarded patches point every reader
 * there, and dw_content.cpp allocates the block and fills the stock rows at
 * initializeHeap. This file only writes the roster's own rows on top, when
 * that fill calls dw_roster_write_rows(), and keeps the roster's hooks: the
 * 114 -> 115 model remap, the cup lists and the evolution-item flag.
 *
 * GATING. The roster's rows go in only if its manifest's patches actually
 * applied, detected by reading one patched lui out of guest RAM (the versus
 * select site, which only the roster rewrites). Patches applied <=> feature
 * enabled. With the feature off, the arena keeps the stock rows.
 *
 * SAVESTATES. The arena is serialized with mod memory (BS_SEC_MODMEM), the
 * roster's rows with it.
 */
#include <stdio.h>
#include <string.h>

#include "cpu_state.h"
#include "mod_plugins.h"
#include "dw_hook_count.h"

#include "content/dw_content_layout.inc"
#define ROSTER_N_TYPES 180u

#define OFF_EVO_REQ CONTENT_OFF_EVO_REQ
#define OFF_RAISE CONTENT_OFF_RAISE
#define OFF_EVO_GAINS CONTENT_OFF_EVO_GAINS
#define OFF_ITEM_TAKE CONTENT_OFF_ITEM_TAKE
#define OFF_EVO_PATHS CONTENT_OFF_EVO_PATHS_STOCK  /* 11-byte rows; the wide table is Task 6 */
#define OFF_EVOCHART CONTENT_OFF_EVOCHART
#define OFF_TRAIN_ANIM CONTENT_OFF_TRAIN_ANIM
#define OFF_TRN2_ANIM CONTENT_OFF_TRN2_ANIM

#define STRIDE_EVO_REQ 28u
#define STRIDE_RAISE 28u
#define STRIDE_EVO_GAINS 14u
#define STRIDE_EVO_PATHS 11u
#define STRIDE_TRAIN_ANIM 2u
#define N_EVO_PATHS 62u

/* The stock tables' own lengths. The core copies 180 rows from each stock
 * address, the bytes the stock game reads there for any id. With the roster
 * on, every row past a table's stock length is cleared first, as the roster's
 * own arena always was: the roster's ids live there. EVOCHART keeps 62, not
 * its declared 61: renderEvoChartView's second loop draws index 61
 * UNCONDITIONALLY, and the bytes that follow in stock place that frame at
 * (-146,-67), safely offscreen; a zero would draw a stray box at (-1,-1). */
static const struct { uint32_t off, stride, stock; } k_tails[] = {
    {OFF_EVO_REQ, STRIDE_EVO_REQ, 63}, {OFF_RAISE, STRIDE_RAISE, 66}, {OFF_EVO_GAINS, STRIDE_EVO_GAINS, 66},
    {OFF_ITEM_TAKE, 1, 67}, {OFF_EVOCHART, 8, 62}, {OFF_TRAIN_ANIM, STRIDE_TRAIN_ANIM, 68},
    {OFF_TRN2_ANIM, STRIDE_TRAIN_ANIM, 68}, {CONTENT_OFF_STD_GLYPH, 14, 112}, {CONTENT_OFF_STD_ICONS, 1, 112},
};

/* ---- authored entries (values researched from the game's own tables;
 * docs/GAME.md 12.2). ------------------------------------------------------ */
#include "dw_roster_data.inc"

#define ROSTER_ARENA CONTENT_ARENA_BASE

/* Feature-detection: MMD_NAMES[114], a word only the roster's manifest rewrites (gen_roster_mod.py asserts dw.core
 * does not). The versus select site's lui was the gate until dw.core took those words over (Ruling V). */
static int roster_on(void) {
    return psx_mod_read_word(ROSTER_DETECT_VADDR) == ROSTER_DETECT_WORD;
}

/* dw_content.cpp asks this at each save and load: with the roster on, dw_roster_saves.c's hooks run the content
 * system's save code, so its own hooks stand aside. A read of a patched word: no state, savestates need nothing. */
int dw_roster_active(void) {
    return roster_on();
}

static void put(uint32_t off, const unsigned char* b, uint32_t n) {
    uint32_t i;
    for (i = 0; i < n; i++)
        psx_mod_write_byte(ROSTER_ARENA + off + i, b[i]);
}

/* Called by dw_content.cpp's fill, after the stock rows and before the packs'
 * overrides. Returns 1 when the roster's rows were written. */
int dw_roster_write_rows(void) {
    uint32_t i, s, t;
    if (!roster_on())
        return 0;
    for (i = 0; i < sizeof k_tails / sizeof k_tails[0]; i++)
        for (t = k_tails[i].stock * k_tails[i].stride; t < ROSTER_N_TYPES * k_tails[i].stride; t++)
            psx_mod_write_byte(ROSTER_ARENA + k_tails[i].off + t, 0);
    /* EVO_PATHS_DATA's tail must be 0xFF, not 0x00. The evolution scan skips
     * an entry only when it reads -1 (evolution.c:73); a zero is treated as a
     * real target and sends the game looking up type 0. The stock rows came
     * from guest RAM after the manifest's patches applied, which is what
     * carries the evolution wiring of stock sources into the arena. */
    for (t = N_EVO_PATHS * STRIDE_EVO_PATHS; t < CONTENT_ROWS_EVO_PATHS_STOCK * STRIDE_EVO_PATHS; t++)
        psx_mod_write_byte(ROSTER_ARENA + OFF_EVO_PATHS + t, 0xFF);
    /* Battle-intro name banner: the two types that used to run off the end
     * into the overlay's string pool, and 114. */
    put(CONTENT_OFF_STD_GLYPH + 112u * 14u, k_std_glyph_112, sizeof k_std_glyph_112);
    put(CONTENT_OFF_STD_GLYPH + 113u * 14u, k_std_glyph_113, sizeof k_std_glyph_113);
    put(CONTENT_OFF_STD_GLYPH + 114u * 14u, k_std_glyph_114, sizeof k_std_glyph_114);
    /* Cup bracket projectile icons for 112-114, from a donor's stock row. */
    for (i = 0; i < sizeof(k_std_icon_donors) / sizeof(k_std_icon_donors[0]); i++)
        psx_mod_write_byte(ROSTER_ARENA + CONTENT_OFF_STD_ICONS + k_std_icon_donors[i][0],
                           psx_mod_read_byte(ROSTER_ARENA + CONTENT_OFF_STD_ICONS + k_std_icon_donors[i][1]));
    /* Versus portrait remap: type ids only, from the generator. */
    put(CONTENT_OFF_VS_REMAP, k_vs_remap, sizeof k_vs_remap);
    /* authored 114 */
    put(OFF_EVO_REQ + 114u * STRIDE_EVO_REQ, k_evo_req_114, sizeof k_evo_req_114);
    put(OFF_RAISE + 114u * STRIDE_RAISE, k_raise_114, sizeof k_raise_114);
    put(OFF_EVO_GAINS + 114u * STRIDE_EVO_GAINS, k_evo_gains_114, sizeof k_evo_gains_114);
    /* ITEM_TAKE_DISTANCE is read at [type - 1] (partner.c:412), unlike
     * EVO_REQ/RAISE/EVO_GAINS which are read at [type]. 0.2.0 wrote this one
     * at [114] and the game read [113] -- a zero. */
    psx_mod_write_byte(ROSTER_ARENA + OFF_ITEM_TAKE + (114u - 1u), k_item_take_114);
    put(OFF_TRAIN_ANIM + 114u * STRIDE_TRAIN_ANIM, k_train_anim_114, sizeof k_train_anim_114);
    put(OFF_TRN2_ANIM + 114u * STRIDE_TRAIN_ANIM, k_trn2_anim_114, sizeof k_trn2_anim_114);
    /* Newly raisable species (types 63-113). Same shape as slot 114 above,
     * but table-driven so the set is a generator edit. Mixed indexing: the
     * item-take distance is written at [type - 1], everything else at
     * [type]. Their EVO_PATHS rows stay 0xFF from above: newly authored
     * Rookies are themselves evolution sources, wired below. */
    for (s = 0; s < (uint32_t)(sizeof(k_species) / sizeof(k_species[0])); s++) {
        const RosterSpecies* sp = &k_species[s];
        t = sp->type;
        put(OFF_EVO_REQ + t * STRIDE_EVO_REQ, sp->req, sizeof sp->req);
        put(OFF_RAISE + t * STRIDE_RAISE, sp->raise_, sizeof sp->raise_);
        put(OFF_EVO_GAINS + t * STRIDE_EVO_GAINS, sp->gains, sizeof sp->gains);
        psx_mod_write_byte(ROSTER_ARENA + OFF_ITEM_TAKE + (t - 1u), sp->item_take);
        put(OFF_TRAIN_ANIM + t * STRIDE_TRAIN_ANIM, sp->train, sizeof sp->train);
        put(OFF_TRN2_ANIM + t * STRIDE_TRAIN_ANIM, sp->trn2, sizeof sp->trn2);
    }
    /* Evolution paths whose SOURCE is newly authored. Stock sources have a row
     * in the EXE and are patched there, then copied in by the core; these types
     * are past the end of the stock table and have no row to patch, so their
     * to[] bytes are written here. */
    for (s = 0; s < (uint32_t)(sizeof(k_evo_wire) / sizeof(k_evo_wire[0])); s++) {
        const RosterWire* w = &k_evo_wire[s];
        if (w->src == 0)
            continue;                    /* the empty-table placeholder */
        psx_mod_write_byte(ROSTER_ARENA + OFF_EVO_PATHS + (uint32_t)(w->src - 1u) * STRIDE_EVO_PATHS + 5u + w->slot,
                           w->target);
    }
    /* EVOCHART_ICONS[114] is deliberately left zero. The evolution chart is a
     * fixed 61-slot layout with baked screen positions, so there is no free
     * position to give slot 114 and copying a donor entry would draw it on
     * top of that donor. */
    return 1;
}

/* HAS_USED_EVOITEM is set to 1 when an evolution item fires and is cleared
 * only when a partner is initialised (partner_impl.c:124). EVL_scaleBaseStats
 * returns early while it is set (evl.c:734), so after one item evolution every
 * LATER natural evolution silently skips its base-stat rescale for the rest of
 * the playthrough. Vanilla never exposed this because the items were
 * unreachable; un-gating them is what makes it reachable, so it is fixed here.
 *
 * Cleared only once the sequence is fully over -- partner idle, control
 * returned, game time running again. Clearing it mid-sequence would rescale
 * the item evolution itself, which is the behaviour the flag exists to
 * suppress. */
#define VA_HAS_USED_EVOITEM 0x80134E52u
#define VA_PARTNER_STATE 0x80134C5Bu
#define VA_TAMER_STATE 0x80134C91u
#define VA_EVOLUTION_TARGET 0x80134E50u
#define VA_IS_GAMETIME_RUNNING 0x80134E20u

static void roster_clear_evoitem_flag(void) {
    if (psx_mod_read_byte(VA_HAS_USED_EVOITEM) == 0)
        return;
    if (psx_mod_read_byte(VA_PARTNER_STATE) != 1)
        return;
    if (psx_mod_read_byte(VA_TAMER_STATE) != 0)
        return;
    if ((int16_t)psx_mod_read_half(VA_EVOLUTION_TARGET) != -1)
        return;
    if (psx_mod_read_word(VA_IS_GAMETIME_RUNNING) == 0)
        return;
    psx_mod_write_byte(VA_HAS_USED_EVOITEM, 0);
}

static void roster_vblank(void) {
    if (psx_mod_game_started() && roster_on())
        roster_clear_evoitem_flag();
}

/* Model + texture remap: slot 114 has no MMD file or ALLTIM slot of its own
 * (its model code is the dev stub tAKA and its texture slot duplicates
 * Meteormon's). Both loaders take the type in $a0 and derive the model
 * filename AND the ALLTIM sector (type*9) from it, so rewriting the argument
 * at entry redirects everything at once -- the same net effect as the
 * 4-instruction entry patch the Vice hack ships, without touching a byte of
 * code. Covers map spawns, partners, evolution (EVL calls loadMMDAsync) and
 * battle (models resident from map load). The counters are how
 * tools/verify_content.py's hooks mode sees each hook fire. */
static void roster_remap_hook(struct CPUState* cpu, uint32_t address) {
    if (address == ROSTER_LOADMMD_VADDR)
        DW_HOOK_COUNT("roster.hook.loadMMD");
    else
        DW_HOOK_COUNT("roster.hook.loadMMDAsync");
    if (cpu->gpr[4] == 114u && roster_on())
        cpu->gpr[4] = 115u;
}

/* An NPC model slot (modelType 0) is keyed by the type loadMMD was given, which the hook above makes 115, while
 * the entity keeps type 114. The partner and tamer slots are fixed, so the field never meets this, but Versus mode
 * loads player 2's fighter into NPC slot 0 (VS_loadFighterEntities, vs_scene.c:1219-1227): with a 114 there the
 * model lookup by 114 found nothing and the match never started (black screen, run 2026-11-15). The slot's other
 * two type-keyed doors get the same rewrite, for the NPC slot only: getEntityModelComponent (a0 type, a1 0) and
 * unloadModel (a0 type, a1 0, model.c:3455-3463), so a 114 slot is found and freed like any other. */
#define ROSTER_GET_MODEL_COMPONENT_VADDR 0x800A254Cu  /* getEntityModelComponent(instance, type) */
#define ROSTER_UNLOAD_MODEL_VADDR 0x800A23F4u         /* unloadModel(digiType, modelType) */
static void roster_npc_slot_hook(struct CPUState* cpu, uint32_t address) {
    if (address == ROSTER_GET_MODEL_COMPONENT_VADDR)
        DW_HOOK_COUNT("roster.hook.getEntityModelComponent");
    if (cpu->gpr[4] == 114u && cpu->gpr[5] == 0u && roster_on())
        cpu->gpr[4] = 115u;
}

/* ---- cup lists (tools/roster_cups.py) ------------------------------------
 * Roster species join the arena cups' entry and penalty lists in DG scripts
 * 213 and 102. The lists are rebuilt in the script buffer, never patched on
 * disc: every list read goes through getScript(ACTIVE_MAP_SCRIPT), whose
 * cached path returns the buffer, so this filter rebuilds the lists on the
 * load (served here, cup_load) or, failing that, on the first cached call
 * after the stock body loaded it. A probe word tells
 * stock, rebuilt and other layouts apart in O(1); the stock layout must also
 * match the generator's whole-slot hash, so a different disc is left untouched
 * (counter roster.cups.unknown) and its cups simply keep the stock lists.
 * A savestate restores whatever the buffer held: rebuilt stays rebuilt (probe),
 * stock is rebuilt on the next call. Ids are disjoint from dw_newmaps.c's own
 * getScript filter, which declines these. */
#define CUP_GET_SCRIPT 0x80106218u
#define CUP_ACTIVE_MAP_SCRIPT 0x80134FC2u   /* u16 */
#define CUP_MAP_SCRIPT_PTR 0x80134FB4u      /* u8* */
#define CUP_SCRIPT_OFFSET_PTR 0x80134FB0u  /* u32* DG.SCN offset table */
#define CUP_LOAD_STARTPOS 0x80134FA8u      /* DG.SCN start sector, cached after the first read */
#define CUP_N 23

static uint32_t cup_u16(uint32_t a) { return psx_mod_read_half(a); }

static uint32_t cup_hash(uint32_t base, uint32_t size) {
    uint32_t h = 0x811C9DC5u, i, w;
    for (i = 0; i < size; i += 4) {
        w = psx_mod_read_word(base + i);
        h = (h ^ (w & 0xFF)) * 0x01000193u;
        h = (h ^ ((w >> 8) & 0xFF)) * 0x01000193u;
        h = (h ^ ((w >> 16) & 0xFF)) * 0x01000193u;
        h = (h ^ (w >> 24)) * 0x01000193u;
    }
    return h;
}

/* The relayout of roster_cups.relayout(): lists in (cup, list 1..4) order, the
 * additions before the terminator, identical lists stored once, packed from
 * the lowest list offset, every u16 rewritten. `skip` drops an id the edition
 * cannot raise (114 on 1.5). Returns 0 if the script does not parse. */
static int cup_rebuild(uint32_t base, uint32_t size, const unsigned char* adds, unsigned skip) {
    static unsigned char lists[CUP_N * 4][256];
    static unsigned short len[CUP_N * 4], posv[CUP_N * 4];
    static unsigned char out[0x4000];
    unsigned short placed[CUP_N * 4];
    uint32_t a = 0, p, start = 0xFFFFFFFFu, at, i, j, k, n;
    for (p = 2; p + 4 <= size; p += 4) {          /* {u16 section, u16 offset}, 0xFFFF ends */
        uint32_t sec = cup_u16(base + p);
        if (sec == 0xFFFF)
            break;
        if (sec == 0xA) {
            a = cup_u16(base + p + 2);
            break;
        }
    }
    if (!a)
        return 0;
    for (i = 0; i < CUP_N; i++) {
        uint32_t sub = cup_u16(base + a + i * 4 + 2);
        for (k = 1; k <= 4; k++) {
            uint32_t slot = i * 4 + (k - 1), pos = sub + k * 4 + 2, off = cup_u16(base + pos) + 2, m = 0;
            posv[slot] = (unsigned short)pos;
            if (off < start)
                start = off;
            if (k == 1) {
                for (m = 0; m < 3; m++)
                    lists[slot][m] = psx_mod_read_byte(base + off + m);
            } else {
                do {
                    if (m >= 200 || off + m >= size)
                        return 0;
                    lists[slot][m] = psx_mod_read_byte(base + off + m);
                } while (lists[slot][m++] < 0xFE);
            }
            len[slot] = (unsigned short)m;
        }
    }
    for (p = 0; adds[p] != 0xFF; p += 3 + adds[p + 2]) {      /* [cup, list, n, ids...] */
        uint32_t slot = adds[p] * 4 + (adds[p + 1] - 1u), term;
        if (adds[p] >= CUP_N || adds[p + 1] < 2)
            return 0;
        term = lists[slot][len[slot] - 1];
        n = len[slot] - 1;
        for (j = 0; j < adds[p + 2]; j++)
            if (adds[p + 3 + j] != skip && n < 254)
                lists[slot][n++] = adds[p + 3 + j];
        lists[slot][n++] = (unsigned char)term;
        len[slot] = (unsigned short)n;
    }
    at = start;
    for (i = 0; i < CUP_N * 4; i++) {
        placed[i] = 0;
        for (j = 0; j < i; j++)
            if (len[j] == len[i] && !memcmp(lists[j], lists[i], len[i])) {
                placed[i] = placed[j];
                break;
            }
        if (j < i)
            continue;
        if (at + len[i] > size)
            return 0;
        placed[i] = (unsigned short)at;
        memcpy(out + at, lists[i], len[i]);
        at += len[i];
    }
    for (i = start; i < at; i++)
        psx_mod_write_byte(base + i, out[i]);
    for (i = 0; i < CUP_N * 4; i++)
        psx_mod_write_half(base + posv[i], (uint16_t)(placed[i] - 2));
    return 1;
}

static uint32_t cup_warned = 0xFFFFFFFFu;

/* A load of 213/102 is served here, as the stock body would read it (the
 * offset table's row, whole sectors from DG.SCN's cached start), so the lists
 * are rebuilt before anything reads them. If the read fails or the bytes are
 * not the stock ones, decline: the stock body loads the script and the cached
 * path below decides. */
static int cup_load(const RosterCupScript* s, uint32_t id, int edition, struct CPUState* cpu) {
    static unsigned char buf[0x4000];
    uint32_t table = psx_mod_read_word(CUP_SCRIPT_OFFSET_PTR), start = psx_mod_read_word(CUP_LOAD_STARTPOS);
    uint32_t off = psx_mod_read_word(table + id * 4), size = psx_mod_read_word(table + id * 4 + 4) - off;
    uint32_t h = 0x811C9DC5u, i, dst;
    if (!start || size != s->size || (off & 0x7FF) || !psx_mod_read_disc_sectors(start + (off >> 11), size >> 11, buf))
        return 0;
    for (i = 0; i < size; i++)
        h = (h ^ buf[i]) * 0x01000193u;
    if (h != s->hash[0])
        return 0;
    dst = psx_mod_read_word(CUP_MAP_SCRIPT_PTR);
    for (i = 0; i < size; i += 4)
        psx_mod_write_word(dst + i, (uint32_t)buf[i] | buf[i + 1] << 8 | buf[i + 2] << 16 | (uint32_t)buf[i + 3] << 24);
    psx_mod_write_half(CUP_ACTIVE_MAP_SCRIPT, (uint16_t)id);
    if (cup_rebuild(dst, size, s->adds, edition ? 114u : 0x100u) && cup_hash(dst, size) == s->hash[edition ? 2 : 1])
        psx_mod_counter_add("roster.cups.rebuilt", 1);
    cpu->gpr[2] = dst;
    return 1;
}

static int cup_filter(struct CPUState* cpu, int edition) {
    uint32_t i, id = cpu->gpr[4] & 0xFFFF, base, probe;
    for (i = 0; i < sizeof(k_cup_scripts) / sizeof(k_cup_scripts[0]); i++) {
        const RosterCupScript* s = &k_cup_scripts[i];
        if (s->id != id)
            continue;
        if (id != psx_mod_read_half(CUP_ACTIVE_MAP_SCRIPT))
            return cup_load(s, id, edition, cpu);
        base = psx_mod_read_word(CUP_MAP_SCRIPT_PTR);
        probe = cup_u16(base + s->probe_pos);
        if (probe == s->probe[edition ? 2 : 1])
            return 0;                             /* already rebuilt */
        if (probe == s->probe[0] && cup_hash(base, s->size) == s->hash[0]
                && cup_rebuild(base, s->size, s->adds, edition ? 114u : 0x100u)
                && cup_hash(base, s->size) == s->hash[edition ? 2 : 1]) {
            psx_mod_counter_add("roster.cups.rebuilt", 1);
            return 0;
        }
        if ((id << 16 | probe) != cup_warned) {   /* once per layout, not per call */
            cup_warned = id << 16 | probe;
            psx_mod_counter_add("roster.cups.unknown", 1);
            printf("dw_roster: script %u's cup lists are not the stock ones; left as they are\n", (unsigned)id);
            fflush(stdout);
        }
        return 0;
    }
    return 0;
}

static int roster_cup_filter(struct CPUState* cpu, uint32_t address) {
    (void)address;
    return cup_filter(cpu, 0);
}

static int roster15_cup_filter(struct CPUState* cpu, uint32_t address) {
    (void)address;
    return cup_filter(cpu, 1);
}

PSX_MOD_CONSTRUCTOR(dw_roster_register) {
    psx_mod_register_vblank_plugin("dw.roster", roster_vblank);
    psx_mod_register_function_filter_plugin("dw.roster", CUP_GET_SCRIPT, roster_cup_filter);
    psx_mod_register_function_filter_plugin("dw.roster15", CUP_GET_SCRIPT, roster15_cup_filter);
    psx_mod_register_function_entry_plugin("dw.roster", ROSTER_LOADMMD_VADDR,
                                           roster_remap_hook);
    psx_mod_register_function_entry_plugin("dw.roster",
                                           ROSTER_LOADMMDASYNC_VADDR,
                                           roster_remap_hook);
    psx_mod_register_function_entry_plugin("dw.roster", ROSTER_GET_MODEL_COMPONENT_VADDR, roster_npc_slot_hook);
    psx_mod_register_function_entry_plugin("dw.roster", ROSTER_UNLOAD_MODEL_VADDR, roster_npc_slot_hook);
}
