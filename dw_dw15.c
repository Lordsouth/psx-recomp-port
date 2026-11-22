/* dw.1_5 -- Digimon World 1.5 runs on its own memory cards.
 *
 * 1.5's README says saves from the original game may not work with it, and a
 * 1.5 save loaded by the stock game is no safer. So while the feature is on,
 * the cards live in saves/dw15/ instead of saves/. The folder is registered
 * statically, so the launcher's card panel switches to those cards as soon
 * as 1.5 is ticked, and activation applies it only while the manifest's
 * [[plugin]] block is in the plan: unticking 1.5 puts the stock cards back.
 *
 * dw15_live tells the content system (dw_content.cpp) that 1.5 is in this
 * session's plan, so it stays inert (docs/INTERNALS.md 3.6, the plugin rule).
 * Every session reset clears it before any plugin activates, and dw.1_5
 * activates before dw.core (package-id order).
 */
#include "mod_plugins.h"

int dw15_live;

static void dw15_activate(void) { dw15_live = 1; }
static void dw15_reset(void) { dw15_live = 0; }

PSX_MOD_CONSTRUCTOR(dw15_register) {
    psx_mod_register_memcard_subdir("dw.dw15", "dw15");
    psx_mod_register_activation_plugin("dw.dw15", dw15_activate);
    psx_mod_register_session_reset_plugin("dw.dw15", dw15_reset);
}
