/* A pack's own moves (docs/CONTENT.md, "Moves"; docs/superpowers/specs/2026-12-09-moves-from-files-design.md).
 *
 * `moves/<name>/move.toml`, key `<pack>:move/<name>`: a name, an element, the Move row's numbers, the stock move whose
 * animation a stock-model Digimon plays for it (`animation`) and the effect it plays (`effect`: any regular stock move's,
 * default the animation's, or an .efe file). Phase A loads and checks the folder and answers the learner rule; the lend
 * in a fight, the Tech screen and learning come after it. Host-safe: content_check links this file, no guest memory.
 *
 * THE LEARNER RULE. A Digimon (stock, roster or pack) can learn and equip move X when either
 *   - its own `moves` list names X by key in a slot its row kept (a move past its model's animations is dropped from the
 *     row, dw_content.cpp plan_entry, and content_check names it); or
 *   - its live move list holds X's `animation` move, and the effect type it fights with (what getOriginalType answers
 *     for it: effect_type, else its model lender's, else its own stock id's row of ORIGINAL_DIGIMON_TYPES) is on one of
 *     the species lists of X's effect (StockCatalog::efe_types for a stock effect, the file's own lists for an .efe).
 * X's `learners`, when given, intersects with this. Without a disc the stock lists and move lists are unknown, so only
 * the first clause can hold. */
#pragma once
#include "content_registry.h"

#include <climits>
#include <cstdint>
#include <map>
#include <string>
#include <vector>

struct ContentMove {
    std::string key;        /* <pack>:move/<name> */
    std::string name_game;  /* the game's bytes (content_text_to_game), no NUL, 1-16 */
    uint8_t element = 0;    /* Move.special: fire 0, battle 1, air 2, earth 3, ice 4, mech 5, filth 6 */
    int animation = -1;     /* the stock move id (0x00-0x39, not 0x2D) whose animation it plays; -1 unknown (no catalog) */
    int effect_stock = -1;  /* the stock move id whose effect it plays (0x00-0x39); -1: effect_file, or unknown */
    std::string effect_file;  /* the .efe file, relative to its folder; empty when effect_stock names the effect */
    uint8_t row[16] = {};   /* the MOVE_DATA row a fight lends: numbers, special = element, last byte 0 */
    uint8_t learn[3] = {};  /* its MOVE_LEARN_CHANCES row (Phase B) */
    std::vector<std::string> learners;  /* `learners`: the Digimon keys the rule is narrowed to; empty: no narrowing */
};

/* f: a move entry's fields (content_fields), st: the catalog, key: the entry's key. 1: resolved into *out; -1: refused,
 * *field and *why say why (the registry points the problem at that field of move.toml). A stock key the catalog cannot
 * name (no names at all) leaves its id -1, never refused. The effect file's own checks (size, header) are the
 * registry's (the same as a [finisher]'s). */
int content_move_resolve(const ContentFields& f, const StockCatalog& st, ContentMove* out, std::string* field,
                         std::string* why, const std::string& key);

/* The learner rule for one Digimon. species: a stock id (the catalog's name gives its key, its overrides in reg are
 * applied); live_row: its 16 move bytes now (0xFF empty: a pack move at rest is 0xFF, so it never matches the second
 * clause). effect_type: the type it fights with when the caller knows it (the guest's getOriginalType answer); omitted,
 * it is derived as the rule above says. digimon_key: the Digimon's key, for the first clause and `learners` (a pack
 * Digimon's species is not a stock id: its key is how it is named); omitted for a stock species, its own. keep: the
 * entries of its `moves` its row kept (dw_content_moves_kept), so the first clause holds only below it. */
bool content_move_learnable(const ContentRegistry& reg, const StockCatalog& st, const ContentMove& mv, int species,
                            const uint8_t live_row[16], int effect_type = INT_MIN, const char* digimon_key = nullptr,
                            int keep = 16);

/* Every Digimon the rule lets learn mv, as keys in a fixed order: the catalog's stock Digimon by id, then the registry's
 * pack Digimon by key. Empty is a move nobody can learn; without a disc (st.digimon_moves empty) only the first clause
 * can name one. keep: per Digimon key, the `moves` entries its row keeps (content_check's check_move_slots); a key not in
 * it keeps all. */
std::vector<std::string> content_move_learners(const ContentRegistry& reg, const StockCatalog& st, const ContentMove& mv,
                                               const std::map<std::string, int>* keep = nullptr);
