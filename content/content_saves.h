/* Saves and pack variables (docs/INTERNALS.md 3.6, "Saves and pack variables"; docs/CONTENT.md, Saves and Pack
 * variables).
 *
 * THE CARD. A memory card never names a slot value. At the save (createSavegameChecksum's entry, the two save calls) a
 * pack Digimon in the partner, pstat 4, pstat 5 or a Battle Mode registration is written as a stock stand-in of its
 * level, its equipped moves translated into the stand-in's list, so the stock game loads the card as written. Nor a
 * pack screen's row: a save on one names its folder's [save] (host, stock exit, spawn) in the fields the old
 * dw_newmaps.c rewrote (docs/GAME.md 9.3-9.5), a previous screen on one becomes the screen, piles on one are freed, and the
 * record entry's map line keeps the screen's key and where the tamer stood.
 *
 * THE RECORD sits beside the card, <card>.content.toml (card1.mcd -> card1.content.toml; its format and caps:
 * content_record.h). It is keyed by save slot, by the checksum word the game stored in the payload (+4FC) and by an
 * FNV-1a of the payload (a byte sum alone collides), and holds the pack set the save was made with, the key
 * of every place a stand-in stands for (with the stand-in and the true move slots), the pack variables and the raised
 * keys (the arena's raised set, dw_content.cpp) and the moves learned past the card's 64 bits (the arena's learned
 * set, dw_moves.cpp); a pack's keys this session cannot set are carried from the entry the arena's stamp names, the
 * save this game came from. It is
 * written at the sync after each save's MemCardWriteFile (a function override on MemCardSync), keeping the slot's
 * three entries before it too: up to three card writes in a row that fail, or a crash anywhere in between, leave the
 * card holding one of those saves, and each finds its own entry (a fourth loses the oldest). No slot value and no variable, and no entry before for that slot: nothing is written. A
 * record that cannot be read is never written over (the other slots' keys are in it), and refuses every Continue on
 * its card until it is moved away.
 *
 * THE LOAD (Continue). At the checksum compare (an override on createSavegameChecksum at Continue's two calls) the
 * stored checksum is looked up: an entry whose partner key's pack is not loaded (or no longer has the key) refuses the
 * load. The compare is made to fail, so the game takes its own "load failed" path, nothing is copied and the card is
 * never written; the error box returns to the card choice (an override on setMemoryCardReadError), and a message names
 * the pack and the key. Otherwise loadSavegame's entry binds each key to a slot (it may differ from the save's) and
 * puts it back where the payload still holds the recorded stand-in, and loads the variables. A registration stays its
 * stand-in in the main game (SAVE_FILE is not a reference the sweep counts): its key is carried to every later save
 * while the record's hash of it still matches, and Versus mode, which reads the card itself, gets the key bound on
 * demand once it has copied the registrations (countRegisteredDigimon's entry, content_versus). An entry that is
 * missing, or whose places no longer hold the stand-ins, loads the card as it is and says so. An entry with a map
 * line binds its screen and puts the tamer back there; a screen that cannot come back never refuses the load: he
 * stands at the card's host and a line says why.
 *
 * PACK VARIABLES live in the arena's variable area (4,096 B): 128 rows of 32 B, at most 32 per pack. A row: u8 pack
 * (1-based in the registry's load order, which is fixed for the session), u8 name length, u16 0, i32 value, char
 * name[24] ([a-z0-9_], 1-24 bytes). Guest memory only: savestates and rewind carry them. Pack flags take no row: they
 * are bits (content_flags.h), and get and set route a flag's name there. The record keeps the set flags in the entry's
 * `flags` strings, one per pack (format 7; content_record.h): a name no loaded script flags any more is dropped at the
 * load (said, content.save.flag_dropped), a pack not loaded is carried by the next save, and a vars line naming a
 * current flag (a card from before format 7) goes to the bit. A load and a New Game clear the bits with the rows, and a
 * savestate load moves any row named for a flag (a Phase B state) to its bit.
 *
 * Host state: the session's registry (immutable) and, from a save's checksum call to its sync in the same menu tick,
 * the keys it wrote stand-ins for (as dw_roster_saves.c holds its pending edition). Nothing here throws. */
#pragma once
#include "content_registry.h"

#include <cstdint>
#include <string>
#include <vector>

struct CPUState;

#define CONTENT_VAR_ROW 32u
#define CONTENT_VAR_ROWS 128u      /* the whole area */
#define CONTENT_VAR_PER_PACK 32u
#define CONTENT_VAR_NAME_MAX 24u

/* At activation: the registry, how to bind a pack Digimon key (its value, or -1 with *why), the plan log. Null: inert. */
void content_saves_activate(const ContentRegistry* reg, int (*bind_key)(const std::string& key, std::string* why),
                            void (*log)(const std::string&));

/* At every savestate load: a Continue refusal in progress and a save's pending keys belong to the session before it,
 * never to the loaded state. */
void content_saves_savestate();
/* At a savestate load whose pack set is this session's (dw_content.cpp, after the hash compare): a state from a build
 * before flags had bits (Part 8 Phase B) holds a flag as a variable row; each goes to its bit. */
void content_saves_flag_rows();

/* Pack variables, by pack id and name. Emulation thread for set; get reads guest memory. */
bool content_var_get(const std::string& pack, const std::string& name, int32_t* value);
bool content_var_set(const std::string& pack, const std::string& name, int32_t value, std::string* why);
std::string content_var_list();  /* "vars <n> of <cap>\n" then "<pack> <name> <value>" lines */

/* The hooks (dw_content.cpp wires them). ra: the guest return address of the call. */
void content_save_remap(uint32_t ra);             /* createSavegameChecksum entry */
void content_save_record(uint32_t ra);            /* MemCardSync, before it runs */
int content_load_check(struct CPUState* cpu);     /* createSavegameChecksum override: 1 = refused, $v0 set */
int content_load_error(struct CPUState* cpu);     /* setMemoryCardReadError override: 1 = handled */
void content_load_restore(uint32_t payload);      /* loadSavegame entry */
void content_versus(uint32_t buffer);             /* countRegisteredDigimon entry: Versus mode's copied registrations */
/* registerBattleData's wrap (dw_moves.cpp), after the original wrote SAVE_FILE copy 0's registration `slot` from the
 * partner: REG_EQUIP's row from the live equipped pack moves, Ruling M9's fill when they leave the three slots 0xFF. */
void content_registration_made(uint32_t slot);

/* The per-save raised set by key (dw_content.cpp; the bits: dw_evolution.h dw_key_raised). Guest memory. */
std::vector<std::string> dw_content_raised_keys();       /* the keys set, for a save's record entry */
bool dw_content_raise_key(const std::string& key);       /* false: no such Digimon in this session (a missing pack) */
void dw_content_raised_clear();                          /* a load or new game: only that save's keys */
int dw_content_key_raised(const std::string& key);       /* hasDigimonRaised for a Digimon key: 1 or 0 */

/* The per-save learned moves past the card's 64 bits by key (dw_moves.cpp; the bits: the arena's LEARNED_EXTRA).
 * Guest memory. */
std::vector<std::string> dw_content_learned_keys();      /* the keys set, for a save's record entry */
bool dw_content_learn_key(const std::string& key);       /* false: no such move past 63 in this session */
void dw_content_learned_clear();                         /* a load or new game: only that save's moves */

/* The save, load and refusal lines, from byte `from` (the `content save log` command). Any thread. */
std::string content_save_log(size_t from);
/* `content save flags [set]`: the refusal and pending-save state, "refusing <0|1> error_menu <0|1> pending <0|1>".
 * set (emulation thread only: dw_content.cpp queues it to the next VBlank): the refusal flags on, as between a refusal
 * and its error box (verify_content.py refusal_state: no play reaches that window at a frame boundary). It never arms
 * the pending save, so the next MemCardSync cannot record an empty entry over a slot's real ones. */
std::string content_save_flags(bool set);
/* The content record beside memory card `card` (0, 1): its file minus the extension, plus ".content.toml"; empty when
 * the card has no file. */
std::string content_saves_record_path(int card);
