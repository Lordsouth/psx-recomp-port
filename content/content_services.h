/* Port services (docs/CONTENT.md, "Services"): talks the port ships that any pack screen calls by name. The only one is
 * market_evolution, the Black Market's evolution sale. `service market_evolution` (content_mapscript.cpp) stores the
 * calling talk section's number, its owner, in pstat SERVICE_OWNER_PSTAT and jumps to script SERVICE_SCRIPT_ID, which
 * dw.content's getScript filter serves (content_maps.cpp) as content_service_script(owner). The talk hands its requests
 * to the responder below through unsaved pstats (content_services.inc, docs/INTERNALS.md 3.5). */
#pragma once
#include <cstdint>
#include <string>
#include <vector>

constexpr int SERVICE_SCRIPT_ID = 252;   /* past DG.SCN's ids and the pool rows' 241-251 (content_maps.h) */
constexpr int SERVICE_OWNER_PSTAT = 45;  /* the lowest free, unsaved pstat past 80-85 and 90-98 (docs/GAME.md 4.7) */

bool content_service_known(const std::string& name);
/* The one-section script served as SERVICE_SCRIPT_ID: the service talk with its section number and every speaker byte
 * `owner` (tools/gen_market.py service_script). */
std::vector<uint8_t> content_service_script(int owner);

struct CPUState;
/* The responder (the game only; content_check builds without it). vblank: requests 1 (open), 2 (next page) and 4
 * (check the pick), whenever pstat SERVICE_P_REQ holds one. tick: request 3 (evolve), from tickConditions' entry. */
void content_service_vblank();
void content_service_tick(struct CPUState* cpu);
