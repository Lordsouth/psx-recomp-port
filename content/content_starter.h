/* A new game's first partner (docs/CONTENT.md, "starter"; docs/INTERNALS.md 3.6, "Starters").
 *
 * Stock: newGameScene runs Jijimon's questions (newGameStateMachine), then main gives type 3 (Agumon) for pstat 0xFE
 * 0, else 17 (Gabumon), to initializePartner and setDigimonRaised (src/main/main.c:3438-3456). When a pack declares a
 * starter, a list opens at Jijimon's second selection and the choice is kept in the arena's STARTER_STATE (guest RAM:
 * a savestate carries it). A wrap of initializePartner puts the chosen value in its type argument and runs the
 * original (its dw.core retargets and the longer-life patch run in its body), then writes the starter's move and
 * lifespan; its stats wait for the intro script (content_starter_vblank); the roster flags' setDigimonRaised takes the
 * same value. The choice applies only with MAIN_STATE 0 and is
 * cleared when newGameScene starts. With no pack starter nothing opens and nothing is written. Emulation thread only. */
#pragma once
#include <stdint.h>

#ifdef __cplusplus
#include "content_registry.h"
#include "content_stock.h"

#include <string>

/* At activation (dw_content.cpp): the stock catalog and the registry (nullptr when inert), to resolve a starter's
 * move key and list the pack starters. */
void content_starter_activate(const StockCatalog* stock, const ContentRegistry* reg);

/* The new game starts with bound slot value `value` (a starter entry), or with the stock answer's Digimon for 0. False,
 * with *why, when value is bound to no starter. Emulation thread (the starter list, `content slot starter`). */
bool content_starter_choose(uint32_t value, std::string* why);

/* Each VBlank (content_vblank): a chosen starter's stats, once the intro script that writes the stock starting stats
 * is over (the field in control). */
void content_starter_vblank();
extern "C" {
#endif
/* setDigimonRaised's replacement (dw_roster_flags.c) maps its species through this: the chosen value while a choice is
 * pending on a new game (MAIN_STATE 0), which clears it; else type. */
uint32_t content_starter_redirect(uint32_t type);
#ifdef __cplusplus
}
#endif
