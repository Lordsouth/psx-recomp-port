/* A new game's first partner (docs/CONTENT.md, "starter"; docs/INTERNALS.md 3.6, "Starters").
 *
 * Stock: newGameScene runs Jijimon's questions (newGameStateMachine), then main gives type 3 (Agumon) for pstat 0xFE
 * 0, else 17 (Gabumon), to initializePartner and setDigimonRaised (src/main/main.c:3438-3456). When a pack declares a
 * starter, a list opens at Jijimon's second selection and the choice is kept in the arena's STARTER_STATE (guest RAM:
 * a savestate carries it). A wrap of initializePartner puts the chosen value in its type argument and runs the
 * original (its dw.core retargets and the longer-life patch run in its body), then writes the starter's move, stats and
 * lifespan; the roster flags' setDigimonRaised takes the same value. The choice applies only with MAIN_STATE 0 and is
 * cleared when newGameScene starts. With no pack starter nothing opens and nothing is written. Emulation thread only. */
#pragma once
