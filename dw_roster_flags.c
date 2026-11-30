/* Roster fix: give the new species their own trigger flags instead of
 * borrowing the game's story flags.
 *
 * THE BUG THIS REPLACES. Since 0.3.0 the roster mod widened one immediate:
 *
 *     setDigimonRaised  @0x800FF7F8
 *         800FF7FC  sltiu $at,$a0,0x3F      ->  0xB4      (63 -> 180 species)
 *         800FF808  addi  $v0,$a0,0x200               trigger = species + 0x200
 *
 * so raising a new species recorded trigger id `species + 0x200`. Vanilla only
 * ever writes 0x200..0x23E, and the id space directly above that is NOT free:
 * 0x23C + species is the "Jijimon announced that X joined the city" family, and
 * 0x28A upward are treasure-chest "already opened" flags. Decoding the shipped
 * bytecode in DG.SCN and MAPHEAD.SCN (tools/scan_trigger_ids.py, 1834 sections,
 * zero decode errors) finds 88 of the 117 widened ids referenced by disc
 * scripts, 45 of them inside the range this roster's 52 species actually use.
 *
 * Trigger flags live in ScriptState.triggers[100] and go to the memory card
 * (writeSavegame memcpys the whole struct), so the aliasing is persistent and
 * runs both ways:
 *
 *   - Raise Panjyamon (63) and the game marks Agumon's recruitment
 *     announcement as already seen. The player never gets that scene.
 *   - See a recruitment announcement and hasDigimonRaised(63) starts returning
 *     true, which is not cosmetic: evolution.c:401 uses it to score evolution
 *     targets, zeroing the requirement points of anything "already raised". So
 *     ordinary story progress quietly biases which Digimon the partner becomes.
 *
 * THE FIX. Both functions are tiny, and the framework can replace a guest
 * function outright, so the mapping moves into C where it can be an actual
 * mapping rather than one immediate:
 *
 *     species <  63          ->  0x200 + species        (stock, unchanged)
 *     63 <= species < 146    ->  0x2CD + (species - 63)  (a bank nothing uses)
 *
 * 0x2CD is where the scan's highest referenced id (0x2CC) ends, and
 * triggers[100] runs to id 799 (0x31F), so 0x2CD..0x31F is 83 ids of genuinely
 * unclaimed space -- enough for the 52 species here with room to grow. The
 * bound is expressed in terms of that space rather than the species count, so
 * adding species cannot silently walk off the end of the array: past 145 the
 * flag is simply not recorded, exactly as vanilla ignores species past 62.
 *
 * The bit arithmetic is transcribed from the guest's own helper at 0x80106CA8,
 * which both setTrigger and isTriggerSet call:
 *
 *     byte = *SCRIPT_STATE_PTR + 0xF5 + (id >> 3)
 *     mask = 1 << (id & 7)
 *
 * GATING. This must be inert unless the roster feature is actually in the
 * plan, or a vanilla player's save would use a different flag layout from the
 * one the game writes. Function replacements fire regardless of the mod plan
 * -- only activation and vblank callbacks are plan-selected -- so the gate is
 * explicit: the roster's own retarget site is read back, and unless it carries
 * the arena's high half-word the callback returns 0 and the original
 * recompiled body runs, untouched.
 *
 * NOT A CODE PATCH. The manifest no longer widens 0x800FF7FC, and it must not:
 * patching a function's bytes marks its range executable-dirty, dispatch then
 * refuses the compiled body, and the replacement hook -- which lives inside
 * that body -- would never run.
 *
 * THE CONTENT SYSTEM'S SET (Part 2, spec 3). A slot value (180-254: a pack Digimon this session) and, with the roster
 * off, stock 63-65 keep their flag by key in the per-save raised set (dw_content.cpp, dw_content_raised_index), not
 * in a trigger: a slot value names another Digimon next session, and 63-65's stock band 0x23F-0x241 is Jijimon's
 * announcements. So both hooks also act with the roster off for those species, and only those; every other species,
 * and everything when the arena is not filled (1.5, dw.core off), is as above. One owner per hooked function: this.
 *
 * KNOWN MIGRATION WRINKLE, worth stating plainly. A save made before this fix
 * has story flags already set by the old aliasing. This does not clear them:
 * those announcements stay skipped, and the species raised under the old
 * scheme read as un-raised now. Nothing is corrupted, but an existing roster
 * save does not gain back what the old scheme consumed.
 */
#include "cpu_state.h"
#include "dw_evolution.h"
#include "mod_plugins.h"
#include "content/content_starter.h"

#define DW_SET_DIGIMON_RAISED 0x800FF7F8u
#define DW_HAS_DIGIMON_RAISED 0x800FF824u

#define DW_SCRIPT_STATE_PTR 0x80134FB8u   /* pointer, not the struct */
#define DW_TRIGGERS_OFFSET 0xF5u          /* helper @0x80106CE0: addiu v0,v0,245 */

#define DW_STOCK_SPECIES 63u              /* vanilla sltiu bound */
#define DW_STOCK_BASE 0x200u
#define DW_BANK_BASE 0x2CDu               /* first id no disc script references */
#define DW_TRIGGER_MAX 799u               /* triggers[100] = 800 bits */
#define DW_BANK_SPECIES_MAX \
    (DW_STOCK_SPECIES + (DW_TRIGGER_MAX - DW_BANK_BASE) + 1u)   /* 146 */

/* dw_roster.c's feature detection: the roster manifest has applied. */
int dw_roster_active(void);

#define DW_RAM_BASE 0x80000000u
#define DW_RAM_SIZE 0x00200000u

/* Trigger id for a species, or -1 when the species has no flag. */
static int32_t dw_raised_trigger(uint32_t species) {
    if (species < DW_STOCK_SPECIES)
        return (int32_t)(DW_STOCK_BASE + species);
    if (species < DW_BANK_SPECIES_MAX)
        return (int32_t)(DW_BANK_BASE + (species - DW_STOCK_SPECIES));
    return -1;
}

/* Byte address of a trigger bit, or 0 if the script state is not live yet. */
static uint32_t dw_trigger_byte(int32_t id, uint8_t* mask) {
    const uint32_t state = psx_mod_read_word(DW_SCRIPT_STATE_PTR);
    uint32_t addr;
    if (id < 0 || (uint32_t)id > DW_TRIGGER_MAX)
        return 0;
    if (state < DW_RAM_BASE || state - DW_RAM_BASE >= DW_RAM_SIZE)
        return 0;
    addr = state + DW_TRIGGERS_OFFSET + ((uint32_t)id >> 3);
    if (addr < DW_RAM_BASE || addr - DW_RAM_BASE >= DW_RAM_SIZE)
        return 0;
    *mask = (uint8_t)(1u << ((uint32_t)id & 7u));
    return addr;
}

static int dw_set_digimon_raised(struct CPUState* cpu, uint32_t address) {
    (void)address;
    cpu->gpr[4] = content_starter_redirect(cpu->gpr[4]); /* a new game's chosen starter (content_starter.h) */
    if (!dw_roster_active() && dw_content_raised_index(cpu->gpr[4]) < 0)
        return 0;                          /* vanilla: run the stock body */
    dw_species_set_raised(cpu->gpr[4], 1); /* $a0 = species */
    cpu->gpr[2] = 0;                       /* void in the decompilation */
    cpu->pc = cpu->gpr[31];
    return 1;
}

/* hasDigimonRaised as the game answers it right now: the content system's set
 * for its species, else this file's bank with the roster on, else the stock
 * isTriggerSet((species + 0x200) & 0xFFFF) (0x800FF824 -> 0x8010643C, which
 * returns 1 or 0). Read-only; the Evolution Guide's chooser model
 * (dw_evolution.c) shares it. */
int dw_species_raised(uint32_t species) {
    uint8_t mask = 0;
    const int key = dw_content_raised_index(species);
    int32_t id;
    uint32_t addr;
    if (key >= 0)
        return dw_key_raised((uint32_t)key);
    id = dw_roster_active() ? dw_raised_trigger(species) : (int32_t)((species + DW_STOCK_BASE) & 0xFFFFu);
    addr = dw_trigger_byte(id, &mask);
    return (addr && (psx_mod_read_byte(addr) & mask)) ? 1 : 0;
}

/* Sets or clears the flag dw_species_raised reads, through the same mapping: the
 * set hook, and tools/verify_content.py chooser_parity, which saves and restores
 * the bytes. */
void dw_species_set_raised(uint32_t species, int on) {
    uint8_t mask = 0;
    const int key = dw_content_raised_index(species);
    int32_t id;
    uint32_t addr;
    if (key >= 0) {
        dw_key_set_raised((uint32_t)key, on);
        return;
    }
    id = dw_roster_active() ? dw_raised_trigger(species) : (int32_t)((species + DW_STOCK_BASE) & 0xFFFFu);
    addr = dw_trigger_byte(id, &mask);
    if (addr)
        psx_mod_write_byte(addr, (uint8_t)(on ? psx_mod_read_byte(addr) | mask : psx_mod_read_byte(addr) & ~mask));
}

static int dw_has_digimon_raised(struct CPUState* cpu, uint32_t address) {
    (void)address;
    if (!dw_roster_active() && dw_content_raised_index(cpu->gpr[4]) < 0)
        return 0;
    cpu->gpr[2] = (uint32_t)dw_species_raised(cpu->gpr[4]);
    cpu->pc = cpu->gpr[31];
    return 1;
}

PSX_MOD_CONSTRUCTOR(dw_roster_flags_register) {
    psx_mod_register_function_replace_plugin(
        "dw.roster.raised-set", DW_SET_DIGIMON_RAISED, dw_set_digimon_raised);
    psx_mod_register_function_replace_plugin(
        "dw.roster.raised-has", DW_HAS_DIGIMON_RAISED, dw_has_digimon_raised);
}
