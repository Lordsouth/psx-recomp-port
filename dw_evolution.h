/* dw_evolution.h -- the evolution choosers as native C (dw_evolution.c): the content system's replacements of the
 * four stock choosers, and the Evolution Guide's model (dw_evoguide.c).
 *
 * dw_evo_choose() is the one chooser both use. It reads the partner's live values and the arena's tables (the wide
 * paths, EVO_REQ, EVO_GAINS, DIGIMON_DATA), records every intermediate value, and writes nothing. */
#ifndef DW_EVOLUTION_H
#define DW_EVOLUTION_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define DW_EVO_SLOTS 8      /* the wide path row: to[8] */

/* EVO_REQ_DATA row fields, in table order (include/dw/evl.h EvoRequirements). */
enum { DW_REQ_FROM, DW_REQ_HP, DW_REQ_MP, DW_REQ_OFF, DW_REQ_DEF, DW_REQ_SPEED,
       DW_REQ_BRAIN, DW_REQ_CARE, DW_REQ_WEIGHT, DW_REQ_DISC, DW_REQ_HAPPY,
       DW_REQ_BATTLES, DW_REQ_TECHS, DW_REQ_COUNT };

/* Bonus bits (bonus_present / bonus_hit). */
enum { DW_BONUS_FROM = 1, DW_BONUS_DISC = 2, DW_BONUS_HAPPY = 4,
       DW_BONUS_BATTLES = 8, DW_BONUS_TECHS = 16 };

typedef struct {
    int16_t target;
    char name[21];
    uint8_t level;
    int16_t req[DW_REQ_COUNT];
    uint8_t flags;            /* 0x10 care is a maximum, 0x01 battles is a maximum */
    uint8_t care_met, weight_met, stats_met, bonus_met;
    uint8_t stat_met[6];      /* per stat, targets that are not Rookies */
    int8_t highest;           /* Rookie targets: the partner's highest stat (last tie) */
    uint8_t bonus_present, bonus_hit;
    int8_t points;            /* groups met, 0..4 */
    int8_t score;             /* what the chooser compared, after the raised rule */
    int8_t raised_adj;        /* 0, -1 (zeroed: already raised), +1 (unraised vs raised best) */
    uint8_t qualifies;        /* score >= 3 */
    int16_t mean;             /* Rookie/Champion qualifiers: the mean compared; -1 otherwise */
    char from_name[21];       /* name of req[DW_REQ_FROM] when it is set */
} DwEvoCandidate;

typedef struct {
    int ok;                   /* 0: the chooser code or tables were not recognised */
    int32_t partner;
    char name[21];
    uint8_t level;
    int16_t timer, threshold; /* threshold 0: this level never evolves */
    int16_t stats[6];         /* as the chooser sees them: HP/10, MP/10, Off, Def, Speed, Brains */
    int16_t care, weight, discipline, happiness, battles;
    int8_t techs;
    int n;
    DwEvoCandidate c[DW_EVO_SLOTS];
    int16_t pick;             /* the chooser's result right now, -1 none */
    char pick_name[21];
    int pick_defined;         /* 0: a Fresh fall-through returns a stale register */
} DwEvoModel;

/* The chooser `which` (1 Fresh, 2 In-Training, 3 Rookie, 4 Champion) for species `current`, over the partner's
 * live values. v0 is the caller's $v0: Fresh's fall-through returns it as an int16. Returns the pick. */
int32_t dw_evo_choose(DwEvoModel* m, int32_t current, int which, uint32_t v0);
/* The partner's own chooser right now, for the guide. 0 when the arena is not filled this session (1.5). */
int dw_evo_model(DwEvoModel* m);

/* getFreshEvolutionTarget's mapping; `fallthrough` is returned unchanged for
 * any other species (the guest returns whatever $v0 held). */
int32_t dw_evo_fresh_target(int32_t current, int32_t fallthrough);

/* hasDigimonRaised, as whichever implementation is live (dw_roster_flags.c). */
int dw_species_raised(uint32_t species);
void dw_species_set_raised(uint32_t species, int on);

/* The four replacements (dw_evolution.c): function overrides under dw.content. */
#define DW_FN_FRESH 0x800E2544u      /* getFreshEvolutionTarget */
#define DW_FN_IN_TRAINING 0x800E2598u
#define DW_FN_ROOKIE 0x800E2BB4u
#define DW_FN_CHAMPION 0x800E2F08u
/* The runtime debug switch: nonzero makes every replacement decline, so the stock body runs
 * (tools/verify_content.py chooser_parity's stock half). Host state, never saved. */
extern int dw_evo_native_off;
/* Calls the replacements handled, for the same test. */
extern unsigned long dw_evo_native_calls;
/* dw_content.cpp: the arena is filled and the plugin active this session (never under 1.5). */
int dw_content_ready(void);

#ifdef __cplusplus
}
#endif

#endif
