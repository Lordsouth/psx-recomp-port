/* The 1.5 save converter (docs/superpowers/specs/2026-12-02-dw15-saves-retire-design.md, docs/INTERNALS.md "Part 6
 * Phase A"): each save on a Digimon World 1.5 card (saves/dw15/card<n>.mcd) becomes a save on the stock card of the
 * same number that the stock game runs with the 1.5 Digimon pack, as the content system's save layer
 * (content_saves.cpp) would have written it: a stand-in species in the card, the key in the content record. Host code
 * (no guest memory): content_check convert-saves runs it offline and the dw.content plugin at start-up. Nothing here
 * throws.
 *
 * WHAT CHANGES, per save (the report says each):
 *   - partner (+1B8), pstat 4 (+3ED), pstat 5 (+3EE) and each registration (+500, id +1C) holding a 1.5 species: the
 *     card gets the stand-in of its level (dw15_stand_in), the record the key and the true move slots; the card's
 *     move slots are translated by move id into the stand-in's list (the save layer's rule). A 1.5 id the pack does
 *     not convert becomes Agumon with no key.
 *   - learned bits 58-113 (+1BC..+1CB, 1.5's new techniques; the pack has no move keys for them): cleared.
 *   - item 127 (the Glimpup Gem on 1.5, Metalbanana on stock): every stack taken out as removeItem leaves the bag
 *     (item.c:2616; the size byte unchanged). 1.5 prices it at 0 bits, so nothing is refunded. When the pack holds
 *     its Glimpup Gem item (dw15:item/glimpup_gem, converter v9) the record entry gets an items line for each stack at
 *     the slot it emptied, so the Gems come back at the load; else the count is kept in the marker and handed back
 *     by a later start (dw15_saves_run).
 *   - raised: trigger 724 (1.5's Veemon) is cleared and Veemon becomes a raised key, as does the partner's own
 *     species; roster-15's bank (0x296 + s, s 63-113: triggers 725-775) moves to the stock roster's (0x2CD + s - 63:
 *     717-767). 0x200 + s (s < 63) stays. 1.5 never saved a raised flag for its other species.
 *   - a roster-15 'RS' block (+4E1) gets its hash (+4E4) recomputed over the converted bytes, so the stock roster
 *     still restores its partner.
 *   - the checksum (+4FC) of both payload copies; the block's title slot label.
 * Everything else is copied. */
#pragma once
#include "content_record.h"

#include <cstdint>
#include <functional>
#include <map>
#include <string>
#include <vector>

#define DW15_CARD_BYTES (128 * 1024)

/* ids.toml (1.5 converter v8): a converted 1.5 id's key in the pack, its level (1-5) and its 16 move ids. */
struct Dw15Species {
    std::string key;
    int level = 0;
    std::vector<uint8_t> moves;
};
using Dw15Ids = std::map<int, Dw15Species>;
bool dw15_ids_parse(const std::string& text, Dw15Ids* out, std::string* err);

/* The stock stand-in of a level: Botamon, Koromon, Agumon, Greymon, MetalGreymon (Agumon past 1-5). */
int dw15_stand_in(int level);

/* One converted 1.5 save, as the marker (saves/dw15/converted.toml, format 2) keeps it: which save (card, slot, its
 * checksum and payload hash, so a changed save converts again), the stock slot it went to, the Glimpup Gems taken and
 * handed back (-1: they could not be, the save being gone or changed; said once and never tried again), and the
 * converted save's checksum and payload hash, which confirm it is still the one on the card. A format-1 line (Part
 * 6) reads as none handed back and the converted save unknown (conv false, written "- -"). */
struct Dw15Mark {
    int card = 0, slot = -1, to_slot = -1, gems = 0, handed = 0;
    uint32_t checksum = 0, payload = 0, conv_checksum = 0, conv_payload = 0;
    bool conv = false;
};
std::string dw15_marks_text(const std::vector<Dw15Mark>& marks);
bool dw15_marks_parse(const std::string& text, std::vector<Dw15Mark>* out, std::string* err);

struct Dw15Save {
    int slot = -1, to_slot = -1, gems = 0;  /* to_slot -1: not converted (the report says why) */
    int handed = 0;                         /* the Gems the entry holds (gem on: all, unless already) */
    uint32_t checksum = 0, payload = 0;     /* the 1.5 save's */
    bool already = false;                   /* the stock card already holds its conversion (a start cut short) */
    RecordEntry entry;                      /* the record entry of the converted save */
};
struct Dw15Card {
    std::vector<uint8_t> card;  /* the stock card, with the converted saves in it */
    std::vector<Dw15Save> saves;
    std::vector<std::string> report;
    bool changed = false;
};

/* A blank formatted card (memcard.c's memcard_format), for a stock card that has no file yet. */
std::vector<uint8_t> dw15_blank_card();

/* The saves of a 1.5 card not in done (this card's marks) converted into free slots of stock_card. stock_moves[id]:
 * a stock species' 16 move ids (StockCatalog.digimon_moves, from the disc). pack: "<id> <version>" for the entries.
 * gem: the pack holds <id>:item/glimpup_gem, so the entries hold the Gems. A 1.5 card or stock card that is not a
 * formatted 128 KB card converts nothing (reported). */
Dw15Card dw15_saves_convert(const std::vector<uint8_t>& dw15_card, const std::vector<uint8_t>& stock_card,
                            const Dw15Ids& ids, const std::vector<std::vector<uint8_t>>& stock_moves,
                            const std::vector<Dw15Mark>& done, const std::string& pack, bool gem);

/* One stock card the runner writes: its file (for the .bak, made once and never overwritten), its content record,
 * the 1.5 card it takes saves from (where 1.5 kept this slot's card: memcard_path_in_subdir(card, "dw15")), and how
 * its image is read and written (the file itself offline; the live card at start-up). */
struct Dw15Target {
    std::string card_path, record_path, dw15_path;
    std::function<bool(std::vector<uint8_t>*, std::string*)> read;
    std::function<bool(const std::vector<uint8_t>&, std::string*)> write;
};

/* Converts each target's 1.5 card (targets[n].dw15_path) into it: per card, the record entries first, then the .bak
 * (the first time) and the card, then (gem) the hand-back, then the marker <dw15_dir>/converted.toml; the report is
 * appended to <dw15_dir>/conversion-report.txt unless it repeats the last one. Returns the report's lines (none when
 * there was nothing to do).
 *
 * THE HAND-BACK (gem: the session has <pack id>:item/glimpup_gem), once per mark of a card whose 1.5 card is there
 * with Gems taken and not handed back (gems > handed >= 0): the converted save is confirmed on the stock card in its
 * slot, by the mark's converted checksum and hash, or for a format-1 mark by converting its 1.5 save again (the 1.5
 * save gone from the 1.5 card: -1). A save that differs (overwritten or gone): -1, a report line, no Gems; nothing is
 * guessed. Confirmed: the save's record entry gains the Gems as items lines at the bag's first free slot, else
 * slot 0, written all the same (at the load they are kept until the bag has room, and the line says so); handed =
 * gems. With no entry, the conversion's own is made from its 1.5 save converted again (keyless for an Agumon with
 * Gems, which has none), not one of the Gems alone, and used only when it gives the card's save (checksum, hash).
 * When it does not (the pack changed since), or that 1.5 save is gone (a format-2 mark only: a format-1 one was -1
 * above), any pack keys are lost and the Gems are kept in an entry of their own (the line says so). A record that
 * cannot be read or written leaves the mark for the next start. Lines: "Glimpup Gems handed back" / "Glimpup Gems not
 * handed back". */
std::vector<std::string> dw15_saves_run(const std::string& dw15_dir, const Dw15Target targets[2], const Dw15Ids& ids,
                                        const std::vector<std::vector<uint8_t>>& stock_moves, const std::string& pack,
                                        bool gem);

/* The start-up toast (63 characters at most) for the lines dw15_saves_run returned: the conversion and the Gems'
 * hand-back share it. nullptr when there are no lines. A line fails only by its wording (not converted, cannot be
 * read, ...), not by being a detail line (indented) or a note, after its "card N: " prefix. The report file itself
 * unwritable is no failure of the conversion: the toast says so instead of pointing at it. */
const char* dw15_start_toast(const std::vector<std::string>& lines);
