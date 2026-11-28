/* dw_evolution.h -- the evolution choosers as native C (dw_evolution.c): the content system's replacements of the
 * four stock choosers, and the Evolution Guide's model (dw_evoguide.c).
 *
 * dw_evo_choose() is the one chooser both use. It reads the partner's live values and the arena's tables (the wide
 * paths, EVO_REQ, EVO_GAINS, DIGIMON_DATA) and the registry's pack candidates, and records every intermediate value.
 * It writes nothing, except that the game's own call binds a winning pack Digimon to a slot. */
#ifndef DW_EVOLUTION_H
#define DW_EVOLUTION_H

#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define DW_EVO_SLOTS 8      /* the wide path row: to[8] */
#define DW_EVO_EDGES 32     /* registry candidates considered after the wide row (Ruling M') */
#define DW_EVO_CANDIDATES (DW_EVO_SLOTS + DW_EVO_EDGES)
/* A pack candidate with no slot bound yet: its target in the model, unique per entry (always below -1). */
#define DW_EVO_UNBOUND(entry) (-1 - (int32_t)(entry))

/* EVO_REQ_DATA row fields, in table order (include/dw/evl.h EvoRequirements). */
enum { DW_REQ_FROM, DW_REQ_HP, DW_REQ_MP, DW_REQ_OFF, DW_REQ_DEF, DW_REQ_SPEED,
       DW_REQ_BRAIN, DW_REQ_CARE, DW_REQ_WEIGHT, DW_REQ_DISC, DW_REQ_HAPPY,
       DW_REQ_BATTLES, DW_REQ_TECHS, DW_REQ_COUNT };

/* Bonus bits (bonus_present / bonus_hit). */
enum { DW_BONUS_FROM = 1, DW_BONUS_DISC = 2, DW_BONUS_HAPPY = 4,
       DW_BONUS_BATTLES = 8, DW_BONUS_TECHS = 16 };

typedef struct {
    int16_t target;           /* the species, or DW_EVO_UNBOUND(entry) for a pack Digimon with no slot yet */
    uint32_t entry;           /* a pack Digimon's registry entry index (content_slots.h); 0 for stock */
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
    DwEvoCandidate c[DW_EVO_CANDIDATES];
    int16_t pick;             /* the chooser's result right now, -1 none; DW_EVO_UNBOUND(entry) when an unbound pack
                                 Digimon would win (the guide's view: only the game's own call binds it) */
    char pick_name[21];
    int pick_defined;         /* always 1 now (a pack Fresh picks its first candidate); kept for the guide's format */
} DwEvoModel;

/* The chooser `which` (1 Fresh, 2 In-Training, 3 Rookie, 4 Champion) for species `current`, over the partner's
 * live values. Fresh maps the four stock Freshes to their pairs; any other species' Fresh chooser picks its first
 * candidate, or -1 with none (1.5's 0x801F9940 rule). The candidates are the wide row, then the registry's
 * (dw_content_evo_edges), each species once; for such a Fresh, its own evolution.into in list order comes first, then
 * the wide row, then the others' from edges in key order. With `bind`, a pack Digimon that wins (or is the Fresh
 * pick) is bound to a slot and the value returned (-1 if no slot is free, reported); without it nothing is written.
 * Returns the pick. */
int32_t dw_evo_choose(DwEvoModel* m, int32_t current, int which, int bind);
/* The partner's own chooser right now, for the guide. 0 when the arena is not filled this session (1.5). */
int dw_evo_model(DwEvoModel* m);

/* getFreshEvolutionTarget's mapping; `fallthrough` is returned unchanged for
 * any other species (the guest returns whatever $v0 held). */
int32_t dw_evo_fresh_target(int32_t current, int32_t fallthrough);

/* hasDigimonRaised, as whichever implementation is live (dw_roster_flags.c). */
int dw_species_raised(uint32_t species);
void dw_species_set_raised(uint32_t species, int on);
/* The per-save raised set (dw_content.cpp, spec 3), by registry_index: a pack Digimon's slot entry index
 * (content_slots.h), or stock 63-65's bit (dw_content_raised_index). Out of range or no arena: 0, nothing set. */
int dw_key_raised(uint32_t registry_index);
void dw_key_set_raised(uint32_t registry_index, int on);
/* The set's index for a species whose flag the set keeps: a slot value (180-254: its entry, 0 when unbound) and, with
 * the roster off, stock 63-65. -1 for every other species, which keeps its trigger, and when the arena is not filled
 * this session (1.5, dw.core off): then everything is as before. */
int dw_content_raised_index(uint32_t species);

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

/* A registry evolution candidate (dw_content.cpp). stock: id is a stock or roster species, scored from the arena's
 * rows. Otherwise a pack Digimon: entry is its registry entry index, id its bound value or -1, and level, name and req
 * (an EVO_REQ row: req[DW_REQ_*], flags) come from the registry. own: from the species' own evolution.into. */
typedef struct {
    int32_t id;
    uint32_t entry;
    uint8_t stock, level, flags, own;
    char name[21];
    int16_t req[DW_REQ_COUNT];
} DwEvoEdge;
/* The registry candidates of species `current`, at most cap, in key order; with own_first, its own evolution.into
 * first, in list order (marked own). 0 when no pack names it (always, without packs). */
int dw_content_evo_edges(int32_t current, DwEvoEdge* out, int cap, int own_first);
/* Is the Digimon a pack hides from lists (chart.hidden) species `species`, or DW_EVO_UNBOUND(entry) for a pack Digimon
 * with no slot yet? The Evolution Guide leaves it out. 0 without packs. */
int dw_content_hidden_species(uint32_t species);
/* Binds a pack Digimon's entry to a slot: the value, or -1 (reported). */
int dw_content_slot_bind_entry(uint32_t entry);
/* A reference the port makes between sweeps (content_slots.h): the chooser's pending evolution target. */
void dw_content_slot_ref(int32_t value, int delta);

#ifdef __cplusplus
}
#endif

#endif
