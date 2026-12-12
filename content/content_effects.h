/* An item's [[effect]] tables (docs/CONTENT.md, "Items"): effect vocabulary 2, checked by the loader and read back by
 * the game. An item runs its effects in file order, at most 16 (the schema's cap). Nothing here prints or throws. */
#pragma once
#include "content_registry.h"

#include <cstdint>
#include <string>
#include <vector>

enum class EffectType { Heal, Cure, Revive, Stat, Food, Evolve, SetVar, Teach };

/* One effect. Only its type's fields are set; the rest stay 0 (or their defaults). */
struct ItemEffect {
    EffectType type = EffectType::Heal;
    int32_t hp = 0, mp = 0;                                       /* heal */
    bool status = false, injury = false, sickness = false;        /* cure */
    bool full = false;                                            /* revive: "full" (else "half") */
    int32_t off = 0, def = 0, speed = 0, brain = 0, hp_max = 0, mp_max = 0;          /* stat */
    int32_t energy = 0, weight = 0, happiness = 0, discipline = 0, tiredness = 0, lifetime = 0;  /* food */
    bool hunger = true, refuse_when_full = false;                 /* food */
    bool has_add = false;                                         /* set_var: `add` (else `value`) */
    std::string into, var, move;                                  /* evolve's target key; set_var's name; teach's
                                                                     pack move key */
    std::vector<std::string> from;                                /* evolve: the Digimon keys it takes; empty: any */
    int32_t value = 0;                                            /* set_var: the value set, or the amount added */
};

#define CONTENT_EFFECT_VOCABULARY 2

/* The entry's effects in file order (its fields with overrides merged); the loader has checked them, so this does
 * not fail on a loaded entry. */
std::vector<ItemEffect> content_item_effects(const ContentEntry& e);

/* The loader's check of one [[effect]] table, the n-th of its list: problems as "effect[<n>].<field>: <why>" (or
 * "effect[<n>]: <why>" for the table as a whole). The keys `into`, `from` and `move` name are resolved by the
 * loader. */
void content_effect_check(const ContentValue& t, size_t n, std::vector<std::string>* problems);
