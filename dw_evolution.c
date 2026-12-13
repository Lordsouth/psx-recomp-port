/* The evolution choosers as native C (docs/INTERNALS.md 3.6, "Native choosers").
 *
 * WHAT THIS IS. The shipped replacements of getFreshEvolutionTarget, getInTrainingEvolutionTarget,
 * getRookieEvolutionTarget and getChampionEvolutionTarget, registered under dw.content (so always on with dw.core),
 * and the Evolution Guide's model (dw_evoguide.c). The stock choosers hold every evolution id in an int8 and walk six
 * int8 path slots, so an id of 128 or more could never be chosen; these read the arena's wide paths (u8 from[8] and
 * to[8], 0xFF-terminated, indexed by type) and its 255-row tables, and keep the ids in ints.
 *
 * HOW THEY RUN. As function overrides (psx_mod_register_function_override, func_override.h): the dispatcher consults
 * them before every game code backend, and the interpreter's jal/jalr resolution before entering compiled, native
 * overlay or interpreted code, so the replacement runs whichever backend runs tickConditions, the only caller
 * (partner_impl.c:2111-2122, by jal). A replace hook (game.toml mod_function_replace_funcs) would not do: it is
 * emitted only into the static compiled body, and the interpreter never calls it. dw.core also leaves the four
 * bodies unpatched (gen_content_core.py EXCLUDE), so their compiled bodies stay the stock ones a declined call runs.
 * Each override declines -- the stock body runs -- unless dw.content filled the arena this session (never under
 * 1.5, which gives dw.core way) and the debug switch dw_evo_native_off is clear; and a residency guard on its first
 * four words declines it on any other code there.
 *
 * WHAT THEY KEEP (checked against the disassembly; tools/verify_content.py chooser_parity compares every answer with
 * the stock body's over 2,000+ states). evolution.c:690-1036 and getNumMasteredMoves:
 *   - the raised rule compares a qualifier with the best SO FAR (calculateRequirementScore's currentBest);
 *   - Rookie and Champion reset the stat total and count only when a candidate wins (GAME.md 12.2);
 *   - a qualifier with no stat requirement divides by zero; the R3000 (no break emitted) leaves LO = -1 for a
 *     non-negative total, +1 for a negative one;
 *   - the Rookie chooser falls back to Numemon (11) at evoTimer >= 96;
 *   - Fresh maps the four stock Freshes (1, 15, 29, 43) to their In-Training forms and zeroes evoTimer on every
 *     call -- the zero point every later threshold counts from.
 * What changes: the tech count. getNumMasteredMoves counts the 64 stock bits; the port also counts every learned pack
 * move (dw_moves_extra_count, the popcount of LEARNED_EXTRA: Ruling M4), here and in its own wrap
 * (dw.content:tech_count). With no pack move learned it is the stock count. Also: ids are 0-254, never truncated to int8, and a path holds up to eight targets. Stock content has no
 * id above 127 and no row past six, so its answers are the stock ones. And Fresh on any other species (a pack Fresh)
 * picks its first candidate, as 1.5's chooser at 0x801F9940 picks the first to[] entry, or -1 with none; the stock
 * body returns the caller's $v0 there (sll/sra of an uninitialised register), which no stock Fresh reaches.
 *
 * PACK CANDIDATES (Ruling M', docs/INTERNALS.md 3.6 "Rotating slots"). After the wide row come the registry's
 * candidates for the species (dw_content_evo_edges: the pack entries whose evolution.from names it, and its own
 * evolution.into, in key order), each species once. A pack Fresh's own evolution.into comes first, in list order,
 * then the wide row, then the other entries' from edges in key order: another pack whose key sorts first cannot take
 * it over. A pack Digimon is scored from the registry and never counts as raised. When one wins the game's own call
 * (or is a pack Fresh's first candidate), it is bound to a slot there and then and the slot value returned; the
 * Evolution Guide's call (the same candidates, so the same pick) binds nothing. Without packs there are no such
 * candidates. */
#include <stdio.h>
#include <string.h>

#include "cpu_state.h"
#include "dw_evolution.h"
#include "dw_hook_count.h"
#include "dw_moves.h"
#include "mod_plugins.h"

#include "content/dw_content_layout.inc"

#define A CONTENT_ARENA_BASE
#define REQ (A + CONTENT_OFF_EVO_REQ)
#define GAINS (A + CONTENT_OFF_EVO_GAINS)
#define DDATA (A + CONTENT_OFF_DIGIMON_DATA)
#define PATHS (A + CONTENT_OFF_EVO_PATHS)
#define PATH_TO 8u                 /* the wide row: from[8], then to[8] */
#define DDATA_LEVEL 0x1Du
#define GAINS_TARGET 0x0Cu
#define NONE 0xFFu

#define PARTNER_TYPE 0x801557A8u   /* PARTNER_ENTITY.type */
#define PARTNER_BASE 0x801557E0u   /* Stats.base: off, def, speed, brain, +0x10 hp, +0x12 mp */
#define PARTNER_MOVES 0x80155800u  /* learnedMoves[2] */
#define PARA 0x80138460u
#define PARA_DISC 0x28u
#define PARA_HAPPY 0x2Au
#define PARA_WEIGHT 0x42u
#define PARA_CARE 0x52u
#define PARA_BATTLES 0x54u
#define PARA_TIMER 0x56u
#define NUMEMON 11                 /* getRookieEvolutionTarget's fallback */

/* Guest cycles charged per handled call (func_override.h, CYCLE ACCOUNTING): the stock body's median over
 * chooser_parity's roster-off states (tools/verify_content.py prints min / median / max; Fresh 18 / 18 / 56,
 * In-Training 2918 / 3583 / 4288, Rookie 3578 / 5764 / 8915, Champion 1003 / 2098 / 4285).
 * ponytail: one figure per chooser; the stock cost varies with the path's length and the bonus checks (with the roster
 * on, In-Training ran 7,182-8,759 and Champion up to 10,007), so a call can be off by up to ~8,000 cycles (about
 * 0.24 ms of guest time), once per evolution decision. A per-call estimate is the upgrade if timing parity matters. */
#define CREDIT_FRESH 18
#define CREDIT_IN_TRAINING 3583
#define CREDIT_ROOKIE 5764
#define CREDIT_CHAMPION 2098

int dw_evo_native_off = 0;
unsigned long dw_evo_native_calls = 0;

static int16_t rd16(uint32_t a) { return (int16_t)psx_mod_read_half(a); }

static uint8_t level_of(int32_t t) {
    return (t >= 0 && t < (int32_t)CONTENT_N_ROWS) ? psx_mod_read_byte(DDATA + (uint32_t)t * CONTENT_STRIDE_DIGIMON_DATA + DDATA_LEVEL) : 0;
}

static void read_name(int32_t t, char out[21]) {
    int i;
    out[0] = 0;
    if (t < 0 || t >= (int32_t)CONTENT_N_ROWS) return;
    for (i = 0; i < 20; i++) {
        uint8_t ch = psx_mod_read_byte(DDATA + (uint32_t)t * CONTENT_STRIDE_DIGIMON_DATA + (uint32_t)i);
        out[i] = (ch >= 0x20 && ch < 0x7F) ? (char)ch : (ch ? '?' : 0);
        if (!ch) break;
    }
    out[20] = 0;
}

int32_t dw_evo_fresh_target(int32_t current, int32_t fallthrough) {
    int32_t v = fallthrough;
    if (current == 0x01) v = 0x02;
    if (current == 0x0F) v = 0x10;
    if (current == 0x1D) v = 0x1E;
    if (current == 0x2B) v = 0x2C;
    return v;
}

/* hasDigimonRaised(EVOLUTION_STATS_GAINS[t].targetDigimon), as the stock code asks it. A pack Digimon, bound or not,
 * by its key's place in the per-save raised set (the card's flags are by byte value, and a slot's value is not the
 * same in the next session). */
static int raised_of(const DwEvoCandidate* c) {
    if (c->entry)
        return dw_key_raised(c->entry);
    return dw_species_raised((uint32_t)(int32_t)rd16(GAINS + (uint32_t)c->target * CONTENT_STRIDE_EVO_GAINS + GAINS_TARGET));
}

/* calculateRequirementScore (evolution.c:928-1036), with `target` and `best` as ints. A stock or roster target is read
 * from the arena's rows; a pack Digimon (`e`, not stock) from the registry, its requirements encoded as an EVO_REQ row
 * by the same encoder its slot row gets. `best` is the candidate that leads so far, or NULL. */
static int8_t score_candidate(const DwEvoModel* m, int32_t current, int32_t target, const DwEvoEdge* e,
                              const DwEvoCandidate* best, DwEvoCandidate* c) {
    const uint32_t r = REQ + (uint32_t)target * CONTENT_STRIDE_EVO_REQ;
    const int16_t* st = m->stats;
    int i, j;
    int8_t pts = 0, bonus = 0;

    c->target = (int16_t)target;
    if (e && !e->stock) {
        c->entry = e->entry;
        memcpy(c->name, e->name, sizeof c->name);
        c->level = e->level;
        for (i = 0; i < DW_REQ_COUNT; i++)
            c->req[i] = e->req[i];
        c->flags = e->flags;
    } else {
        c->entry = 0;
        read_name(target, c->name);
        c->level = level_of(target);
        for (i = 0; i < DW_REQ_COUNT; i++)
            c->req[i] = rd16(r + (uint32_t)i * 2u);
        c->flags = psx_mod_read_byte(r + 26u);
    }

    if ((c->flags & 0x10) == 0)
        c->care_met = m->care >= c->req[DW_REQ_CARE];
    else
        c->care_met = m->care <= c->req[DW_REQ_CARE];
    c->weight_met = c->req[DW_REQ_WEIGHT] - 5 <= m->weight && m->weight <= c->req[DW_REQ_WEIGHT] + 5;

    c->highest = -1;
    if (c->level == 3) {
        int hi = 0;
        for (i = 0; i < 6; i++) {
            int is_hi = 1;
            for (j = 0; j < 6; j++)
                if (st[i] < st[j]) is_hi = 0;
            if (is_hi) hi = i;
        }
        c->highest = (int8_t)hi;
        c->stats_met = c->req[DW_REQ_HP + hi] == 1;
        for (i = 0; i < 6; i++)
            c->stat_met[i] = i == hi && c->stats_met;
    } else {
        c->stats_met = 1;
        for (i = 0; i < 6; i++) {
            c->stat_met[i] = st[i] >= c->req[DW_REQ_HP + i];
            c->stats_met &= c->stat_met[i];
        }
    }

    c->bonus_present = c->bonus_hit = 0;
    c->from_name[0] = 0;
    if (c->req[DW_REQ_FROM] != -1) {
        read_name(c->req[DW_REQ_FROM], c->from_name);
        c->bonus_present |= DW_BONUS_FROM;
        if (current == c->req[DW_REQ_FROM]) c->bonus_hit |= DW_BONUS_FROM;
    }
    if (c->req[DW_REQ_DISC] != -1) {
        c->bonus_present |= DW_BONUS_DISC;
        if (m->discipline >= c->req[DW_REQ_DISC]) c->bonus_hit |= DW_BONUS_DISC;
    }
    if (c->req[DW_REQ_HAPPY] != -1) {
        c->bonus_present |= DW_BONUS_HAPPY;
        if (m->happiness >= c->req[DW_REQ_HAPPY]) c->bonus_hit |= DW_BONUS_HAPPY;
    }
    if (c->req[DW_REQ_BATTLES] != -1) {
        c->bonus_present |= DW_BONUS_BATTLES;
        if ((c->flags & 1) == 0 ? m->battles >= c->req[DW_REQ_BATTLES] : m->battles <= c->req[DW_REQ_BATTLES])
            c->bonus_hit |= DW_BONUS_BATTLES;
    }
    if (c->req[DW_REQ_TECHS] != -1) {
        c->bonus_present |= DW_BONUS_TECHS;
        if (m->techs >= c->req[DW_REQ_TECHS]) c->bonus_hit |= DW_BONUS_TECHS;
    }
    bonus = c->bonus_hit ? 1 : 0;
    c->bonus_met = (uint8_t)bonus;

    pts = (int8_t)(c->care_met + c->weight_met + c->stats_met + bonus);
    c->points = pts;
    c->raised_adj = 0;
    if (pts >= 3 && best) {
        const int t_raised = raised_of(c);
        const int b_raised = raised_of(best);
        if (t_raised == 1 && b_raised == 0) { pts = 0; c->raised_adj = -1; }
        if (t_raised == 0 && b_raised == 1) { pts++; c->raised_adj = 1; }
    }
    c->score = pts;
    c->qualifies = pts >= 3;
    c->mean = -1;
    return pts;
}

/* The partner's values as the choosers read them (PARTNER_ENTITY, PARTNER_PARA). */
static void read_partner(DwEvoModel* m) {
    uint32_t moves[2];
    int i, b;
    m->timer = rd16(PARA + PARA_TIMER);
    m->stats[0] = (int16_t)(rd16(PARTNER_BASE + 0x10) / 10);
    m->stats[1] = (int16_t)(rd16(PARTNER_BASE + 0x12) / 10);
    for (i = 0; i < 4; i++)
        m->stats[2 + i] = rd16(PARTNER_BASE + (uint32_t)i * 2u);
    m->care = rd16(PARA + PARA_CARE);
    m->weight = rd16(PARA + PARA_WEIGHT);
    m->discipline = rd16(PARA + PARA_DISC);
    m->happiness = rd16(PARA + PARA_HAPPY);
    m->battles = rd16(PARA + PARA_BATTLES);
    moves[0] = psx_mod_read_word(PARTNER_MOVES);
    moves[1] = psx_mod_read_word(PARTNER_MOVES + 4);
    m->techs = 0;
    for (i = 0; i < 2; i++)
        for (b = 0; b < 32; b++)
            if (moves[i] & (1u << b)) m->techs++;
    /* learned pack moves count too (Ruling M4), held at 127 as the guest's int8_t count is (dw_moves.cpp ov_mastered) */
    i = m->techs + dw_moves_extra_count();
    m->techs = (int8_t)(i > 127 ? 127 : i);
}

int32_t dw_evo_choose(DwEvoModel* m, int32_t current, int which, int bind) {
    int32_t to[DW_EVO_CANDIDATES];
    const DwEvoEdge* via[DW_EVO_CANDIDATES];
    DwEvoEdge edges[DW_EVO_EDGES];
    int i, j, b, k, n = 0, ne, n_own, failed = 0;
    int bi = -1;                             /* the leading candidate (stock: int8 currentBest) */
    int8_t best_points = 0;                  /* getInTrainingEvolutionTarget: int8 bestScore */
    int16_t best_mean = 0, total = 0, count = 0;
    const int pack_fresh = which == 1 && dw_evo_fresh_target(current, -1) == -1;

    read_partner(m);
    m->n = 0;
    m->pick_defined = 1;
    m->pick_name[0] = 0;
    /* a stock Fresh's pair always wins: no edge is listed for it (an edge naming it could never happen) */
    ne = which >= 1 && which <= 4 && (which != 1 || pack_fresh)
        ? dw_content_evo_edges(current, edges, DW_EVO_EDGES, pack_fresh) : 0;
    /* dw_content_evo_edges emits every own entry before any other, so the own entries are exactly this prefix */
    for (i = 0; i < ne && edges[i].own; i++) {   /* a pack Fresh's own into first, in list order (none for the rest) */
        to[n] = edges[i].stock || edges[i].id >= 0 ? edges[i].id : DW_EVO_UNBOUND(edges[i].entry);
        via[n++] = &edges[i];
    }
    n_own = n;
    for (j = 0; j < DW_EVO_SLOTS; j++) {     /* the wide row, then the registry's candidates (Ruling M') */
        const uint8_t t = (current >= 0 && current < (int32_t)CONTENT_N_ROWS)
            ? psx_mod_read_byte(PATHS + (uint32_t)current * CONTENT_STRIDE_EVO_PATHS + PATH_TO + (uint32_t)j) : NONE;
        for (k = 0; k < n_own && to[k] != t; k++) {}
        if (t != NONE && k == n_own) {
            to[n] = t;
            via[n++] = NULL;
        }
    }
    for (; i < ne; i++) {                    /* each species once: a repeat would count its stats twice */
        const int32_t t = edges[i].stock || edges[i].id >= 0 ? edges[i].id : DW_EVO_UNBOUND(edges[i].entry);
        for (k = 0; k < n && to[k] != t; k++) {}
        if (k == n) {
            to[n] = t;
            via[n++] = &edges[i];
        }
    }

    if (which < 1 || which > 4) {
        m->pick = -1;                        /* no chooser for this level */
        return m->pick;
    }
    if (which == 1) {                        /* no score: list the path */
        for (i = 0; i < n; i++) {
            DwEvoCandidate* c = &m->c[m->n++];
            memset(c, 0, sizeof *c);
            c->target = (int16_t)to[i];
            if (via[i] && !via[i]->stock) {  /* a pack Digimon: the registry's name and level */
                c->entry = via[i]->entry;
                memcpy(c->name, via[i]->name, sizeof c->name);
                c->level = via[i]->level;
            } else {
                read_name(to[i], c->name);
                c->level = level_of(to[i]);
            }
            c->mean = -1;
        }
        if (dw_evo_fresh_target(current, -1) != -1) {   /* a stock Fresh: getFresh's own pairs */
            m->pick = (int16_t)dw_evo_fresh_target(current, -1);
            read_name(m->pick, m->pick_name);
            return m->pick;
        }
        bi = n ? 0 : -1;                     /* any other: the first to[] (1.5's 0x801F9940), else none */
    }
    for (i = 0; which > 1 && i < n; i++) {
        DwEvoCandidate* c = &m->c[m->n++];
        const int8_t s = score_candidate(m, current, to[i], via[i], bi >= 0 ? &m->c[bi] : NULL, c);
        if (which == 2) {                    /* getInTrainingEvolutionTarget */
            if (best_points < s && s >= 3) {
                bi = m->n - 1;
                best_points = s;
            }
            continue;
        }
        if (s < 3) continue;                 /* Rookie / Champion */
        for (b = 0; b < 6; b++)
            if (c->req[DW_REQ_HP + b] != -1) {
                total = (int16_t)(total + m->stats[b]);
                count++;
            }
        total = count ? (int16_t)(total / count) : (int16_t)(total >= 0 ? -1 : 1);
        c->mean = total;
        if (best_mean < total) {
            bi = m->n - 1;
            best_mean = total;
            total = count = 0;               /* only on a win: the leak */
        }
    }
    if (bi >= 0 && bind && m->c[bi].entry) { /* a pack Digimon wins: bound now, before the game reads its rows */
        DwEvoCandidate* w = &m->c[bi];
        const int v = w->target >= 0 ? w->target : dw_content_slot_bind_entry(w->entry);
        if (v >= 0) {
            w->target = (int16_t)v;
            dw_content_slot_ref(v, 1);       /* the pending EVOLUTION_TARGET, until the next sweep counts it */
        } else {
            failed = 1;                      /* no slot free (the bind reported it loudly): no evolution */
        }
    }
    m->pick = (int16_t)(bi >= 0 && !failed ? m->c[bi].target : -1);
    if (which == 3 && bi < 0 && m->timer >= 96)
        m->pick = NUMEMON;
    if (bi >= 0 && !failed && m->pick != 0)
        memcpy(m->pick_name, m->c[bi].name, sizeof m->pick_name);
    else if (m->pick > 0)
        read_name(m->pick, m->pick_name);
    return m->pick;
}

int dw_evo_model(DwEvoModel* m) {
    memset(m, 0, sizeof *m);
    m->pick = -1;
    if (!dw_content_ready())                 /* the arena is not ours this session (1.5, or not filled yet) */
        return 0;
    m->partner = (int32_t)psx_mod_read_word(PARTNER_TYPE);
    if (m->partner <= 0 || m->partner >= (int32_t)CONTENT_N_ROWS)
        return 0;
    m->ok = 1;
    read_name(m->partner, m->name);
    m->level = level_of(m->partner);
    m->threshold = m->level == 1 ? 6 : m->level == 2 ? 24 : m->level == 3 ? 72 : m->level == 4 ? 144 : 0;
    dw_evo_choose(m, m->partner, m->level, 0);
    return 1;
}

/* ---- the replacements --------------------------------------------------------------------------------------------
 * Override contract (func_override.h): $a0 = currentDigimon, the result in $v0 (sign-extended int16, as the stock
 * epilogues' sll/sra leave it), return 1 and the guest resumes at $ra. */
static int replace(struct CPUState* cpu, int which) {
    DwEvoModel m;
    int32_t pick;
    if (dw_evo_native_off || !dw_content_ready())
        return 0;                            /* the stock body runs */
    pick = dw_evo_choose(&m, (int32_t)cpu->gpr[4], which, 1);
    if (which == 1)
        psx_mod_write_half(PARA + PARA_TIMER, 0);
    cpu->gpr[2] = (uint32_t)(int32_t)(int16_t)pick;
    dw_evo_native_calls++;
    psx_mod_counter_add(which == 1 ? "content.chooser.handled.fresh" : which == 2 ? "content.chooser.handled.in_training"
                        : which == 3 ? "content.chooser.handled.rookie" : "content.chooser.handled.champion", 1);
    return 1;
}

/* Each counts its calls by the backend that made the call (tools/verify_content.py chooser_parity). */
static int ov_fresh(struct CPUState* cpu) { DW_HOOK_COUNT("content.chooser.fresh"); return replace(cpu, 1); }
static int ov_in_training(struct CPUState* cpu) { DW_HOOK_COUNT("content.chooser.in_training"); return replace(cpu, 2); }
static int ov_rookie(struct CPUState* cpu) { DW_HOOK_COUNT("content.chooser.rookie"); return replace(cpu, 3); }
static int ov_champion(struct CPUState* cpu) { DW_HOOK_COUNT("content.chooser.champion"); return replace(cpu, 4); }

/* The package that shipped the Fresh replacement alone (dw.vanilla.evolution) stays loadable; the content system
 * now runs all four. */
static void evo_activate(void) {
    printf("dw_evolution: the native choosers ship with the content system (dw.content); this package adds nothing\n");
    fflush(stdout);
}

PSX_MOD_CONSTRUCTOR(dw_evolution_register) {
    /* Residency guards: each body's first four words on the stock disc (Champion's equal Rookie's). */
    static const uint32_t g_fresh[] = {0x24010001u, 0x14810002u, 0x00000000u, 0x24020002u};
    static const uint32_t g_in_training[] = {0x27BDFFD0u, 0xAFBF002Cu, 0xAFB40028u, 0xAFB30024u};
    static const uint32_t g_rookie[] = {0x27BDFFC8u, 0xAFBF0034u, 0xAFB60030u, 0xAFB5002Cu};
    psx_mod_register_function_override("dw.content:fresh", DW_FN_FRESH, ov_fresh, g_fresh, 4, CREDIT_FRESH);
    psx_mod_register_function_override("dw.content:in_training", DW_FN_IN_TRAINING, ov_in_training, g_in_training, 4,
                                       CREDIT_IN_TRAINING);
    psx_mod_register_function_override("dw.content:rookie", DW_FN_ROOKIE, ov_rookie, g_rookie, 4, CREDIT_ROOKIE);
    psx_mod_register_function_override("dw.content:champion", DW_FN_CHAMPION, ov_champion, g_rookie, 4,
                                       CREDIT_CHAMPION);
    psx_mod_register_activation_plugin("dw.evolution", evo_activate);
}
