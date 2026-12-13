/* What a bound slot species needs to be drawn and named (docs/INTERNALS.md 3.6, "Models, textures and voices";
 * docs/CONTENT.md, digimon.toml's model, texture and voice).
 *
 * At a bind, content_assets_fill writes the rows that name a model, a voice and what the battle screens draw. The
 * model and texture bytes are not copied anywhere at a bind: the game's own file reads are answered when it asks for
 * them, by function overrides of the narrowest functions that read (readFile, lookupFileSize, readFileSectors,
 * addFileReadRequestPath). Each declines anything that is not a bound slot species' file, so stock reads take the
 * stock path untouched; a slot's own read is never declined (a stock fallback is served when its file fails).
 * getOriginalType answers a bound slot value from the arena the same way; the partner-voice loaders take the voice
 * key's Digimon for a slot, and a slot's own [voice] chunks are served by content_voice.h; the cup bracket draws a
 * slot's portrait as its model lender's.
 *
 * Host state here is immutable for the session (the catalog and the packs folder) except the debug placement, which
 * only the `content slot place` command sets. Nothing here throws. */
#pragma once
#include "content_registry.h"
#include "content_stock.h"

#include <cstdint>
#include <string>
#include <vector>

/* At activation (dw_content.cpp): the stock catalog and the registry, read for the rest of the session. */
void content_assets_activate(const StockCatalog* stock, const ContentRegistry* reg);

/* fill_slot's asset rows for value v, from the entry's model, texture, voice, skeleton and effect_type fields (each
 * may be nullptr): the model's name row, skeleton and bone count (a stock:model key's lender's; a model file's own
 * skeleton field, else none), the voice, and the display rows (STD_GLYPH, STD_ICONS, VS_REMAP, ORIGINAL_TYPES) from the
 * stock Digimon whose model it borrows; effect_type's stock Digimon then sets ORIGINAL_TYPES. False with *why when a
 * stock key names nothing; the fields it cannot apply yet are added to *later. */
bool content_assets_fill(uint32_t v, const ContentValue* model, const ContentValue* texture, const ContentValue* voice,
                         const ContentValue* skeleton, const ContentValue* effect_type, std::string* why,
                         std::vector<std::string>* later);

/* The learner rule's effect type for species t at run time: for a stock value what getOriginalType answers (the arena's
 * ORIGINAL_TYPES rows, which a preloaded mod's patch such as the Expanded Roster's type 114 reaches); INT_MIN for a
 * slot value, whose type the rule derives as getOriginalType's override does (content_move_learnable). */
int content_guest_effect_type(uint32_t t);

/* How many moves e can use (content_mmd_move_slots of the model it is drawn with): its model field's (a stock:model key's
 * lender, or a pack file), else stock Digimon stock_id's own model. -1 when it cannot be read. Emulation thread. */
int content_lender_move_slots(int stock_id, const ContentEntry* e, const ContentValue* model);

/* A [finisher] table's effect file `rel` of e (content_finisher.h), read once a session from the folder its finisher was
 * set in (field: a move's "effect", content_move_lend.h); false when it cannot be read, is outside 52 B to 20,480 B or its
 * header does not fit it (content_effect_header_problem). Emulation thread. */
bool content_finisher_effect_bytes(const ContentEntry& e, const std::string& rel, std::vector<uint8_t>* out,
                                   const char* field = "finisher");

/* A [voice] table's file `rel` of e for bank `field` (content_voice.h), read once a session from the folder its voice was
 * set in, zero-padded to the chunk the game reads; false when it cannot be read or is not one chunk of that bank
 * (content_voice_problem). Emulation thread. */
bool content_voice_file_bytes(const ContentEntry& e, const std::string& rel, bool field, std::vector<uint8_t>* out);

/* The debug map record (`content slot place`): from the next map load on, species `from`'s map records,
 * LOAD_DIGIMON and SET_DIGIMON become value `to`. from < 0: off. Emulation thread only. */
void content_assets_place(int32_t from, int32_t to);

/* Jijimon's house (dw_house.cpp): while its guide is placed, scripts' and records' `from` read as `to` as the debug
 * place does, kept apart from it; from -1 clears it. Set at every map load by dw_content.cpp. */
void content_assets_house_place(int32_t from, int32_t to);
/* The map-load sweep calls this first, so a placed record counts at that sweep. */
void content_assets_map_loaded();
