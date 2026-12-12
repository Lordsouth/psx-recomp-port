/* The content record's file format (docs/INTERNALS.md 3.6, "Saves and pack variables"): what content_saves.cpp writes
 * beside a memory card, <card>.content.toml. Host code only (no guest memory), so content_check_test round-trips it
 * offline (tools/test_content_check.py). Nothing here throws.
 *
 *   format = 8                   written only when an entry has equipped pack moves, else 7 when one has pack flags,
 *                                else 6 when one has a map line, else 5 when one has items, else 4 when one has
 *                                learned moves, else 3 when one has raised keys, else 2, so an older port still reads
 *                                the card; 2 to 7 read as entries with none of what they lack; other formats do not
 *   [[save]]                     one entry per save, at most CONTENT_RECORD_PER_SLOT per slot
 *   slot = <0-14>                the card file's slot digit
 *   checksum = <u32>             the checksum word the game stored in the payload (+4FC)
 *   payload = "<8 hex>"          FNV-1a of the payload as written (content_saves.cpp payload_hash): with the checksum,
 *                                what an entry matches; a byte sum alone collides
 *   packs = ["<id> <version>"]   the packs loaded when it was made
 *   partner = { key = "<key>", stand_in = <id>, moves = [<4 slots>] }
 *   pstat4 = { key, stand_in }   pstat5 = { key, stand_in }
 *   registrations = ["<index> <key> <stand-in> <3 slots hex> <hash hex>"]
 *   vars = ["<pack> <name> <value>"]
 *                                the pack variables (before format 7 a set pack flag was a line here holding 1; a
 *                                load still takes such a line to the flag's bit)
 *   raised = ["<pack> <name> <name> ...", "stock <name> ..."]
 *                                the Digimon the save has raised, one string per pack (<pack>:digimon/<name>; stock
 *                                63-65 as "stock"), no cap on keys; a missing pack's string is carried as it is
 *   moves_learned = ["<pack> <name> <name> ..."]
 *                                the moves the save has learned past the card's 64 bits (<pack>:move/<name>, list
 *                                index 64 and up), one string per pack, kept the same way
 *   items = ["<bag slot> <key> <count>"]
 *                                the pack item stacks the save's bag held (<pack>:item/<name>, slot 0-29, count 1-99),
 *                                which the card holds as empty slots; at most CONTENT_RECORD_ITEMS_MAX, a missing pack's
 *                                kept the same way
 *   flags = ["<pack> <name> <name> ..."]
 *                                the pack flags the save has set, one string per pack (Part 8 Phase C); a missing
 *                                pack's string is carried as it is, a loaded pack's name that is no longer one of its
 *                                flags is dropped at the load
 *   map = "<key> <arrival|-> <x> <z> <facing>"
 *                                a save made on a pack screen (<pack>:map/<name>): the card names the folder's [save]
 *                                host, this line where the tamer stood (the arrival he came by, or -; x and z i16,
 *                                facing 0-4095); a load puts him back there when the screen can be bound
 *   moves_equipped = ["<slot 0-2> <pack> <name>"]
 *                                the pack moves equipped at rest (<pack>:move/<name>; Part 9 spec section 4), which
 *                                the card holds as empty slots (0xFF), at most 3 lines of distinct slots; a missing
 *                                pack's line is carried, the slot staying empty
 *   registration_moves = ["<registration 0-39> <slot 0-2> <stamp> <pack> <name>"]
 *                                the pack moves a Battle Mode registration was made with (Part 9 Phase B, Ruling M7),
 *                                which the card holds as the slot's 0xFF or, the lowest such slot when the three would
 *                                all be, as Ruling M9's fill; stamp: 8 hex digits, the FNV-1a of the registration's
 *                                first 0x20 bytes as written (RecordReg's hash): a line counts only while the card's
 *                                registration still hashes to it. At most 120 lines of distinct (registration, slot); a
 *                                missing pack's line is carried while its stamp holds
 *
 * THE CAPS. Fifteen slots of CONTENT_RECORD_PER_SLOT worst-case entries (64 packs of 64-character ids, a partner and two
 * pstats with 128-character keys, 40 registrations, 128 variables, all 4,096 pack flags set (64 packs of 64 24-character
 * names), every entry a launch can load raised or learned: a
 * pack folder is one Digimon or one move, so the registry's maximum, 64 packs of 256 folders, is shared by the two
 * lists, at most bytes with every pack in both, 48-character names, plus stock; and CONTENT_RECORD_ITEMS_MAX item
 * lines of 128-character keys, a map line of a 128-character key and a 32-character arrival, and three equipped
 * lines of 64-character pack ids and 48-character names, and 120 registration lines of the same) fit both caps
 * (tools/test_content_check.py worst_card); a file past them is unreadable, and an unreadable record is never written
 * over (content_saves.cpp). */
#pragma once
#include "content_schema.h"

#include <cstdint>
#include <string>
#include <vector>

#define CONTENT_RECORD_FORMAT 9
#define CONTENT_RECORD_PER_SLOT 4                /* the newest save and the three before it */
#define CONTENT_RECORD_MAX_BYTES (57 * 1024 * 1024)  /* the worst full card is 58,729,447 B, nearly all names */
#define CONTENT_RECORD_FILE_ITEMS 45056              /* the worst full card is 42,181 */
#define CONTENT_RECORD_RAISED_MAX CONTENT_TOML_ITEMS  /* 256 pack strings a list (raised, moves_learned): the most one
                                                       * TOML list may hold */
#define CONTENT_RECORD_ITEMS_MAX 128                  /* item lines an entry: a bag's 30 stacks and carried ones */

struct RecordPlace {
    std::string key;     /* empty: the place held no slot value */
    int stand_in = -1;
    std::vector<int> moves;  /* the partner's four equipped slots, or a registration's three */
};
struct RecordReg {
    int index = -1;
    RecordPlace p;
    uint32_t hash = 0;   /* FNV-1a of the registration's first 0x20 bytes as written */
};
struct RecordEntry {
    int slot = -1;
    uint32_t checksum = 0, payload = 0;
    std::vector<std::string> packs;
    RecordPlace partner, pstat4, pstat5;
    std::vector<RecordReg> regs;
    std::vector<std::string> vars;
    std::vector<std::string> raised;  /* "<pack> <name>..." strings, as written */
    std::vector<std::string> moves_learned;  /* the same, for moves past the card's 64 bits */
    std::vector<std::string> items;          /* "<bag slot> <key> <count>" lines, as written */
    std::vector<std::string> flags;          /* "<pack> <name>..." strings of the set pack flags, as written */
    std::string map;                         /* "<key> <arrival|-> <x> <z> <facing>", as written; empty: none */
    std::vector<std::string> moves_equipped; /* "<slot 0-2> <pack> <name>" lines, as written */
    std::vector<std::string> registration_moves; /* "<reg 0-39> <slot 0-2> <stamp> <pack> <name>" lines, as written */
    bool empty() const {
        return partner.key.empty() && pstat4.key.empty() && pstat5.key.empty() && regs.empty() && vars.empty() &&
               raised.empty() && moves_learned.empty() && items.empty() && map.empty() && flags.empty() &&
               moves_equipped.empty() && registration_moves.empty();
    }
};

/* The record's text, entries in order. */
std::string content_record_text(const std::vector<RecordEntry>& entries);
/* Parses a record's text: true with *out, or false with *err when any of it cannot be read (past a cap, not TOML,
 * another format, an entry missing a field or holding a bad one): then nothing of it is taken. */
bool content_record_parse(const std::string& text, std::vector<RecordEntry>* out, std::string* err);

/* The record file at path (UTF-8): true with its entries (none when there is no file), or false with *err when it
 * cannot be read and neither can its backup, <path>.bak. When it cannot be read and the backup can, it is moved aside
 * to <path>.unreadable (-2 ... -999 when taken; all taken: nothing moves and it is refused), never written over, the
 * backup is put back in its place (flushed) and *note says so. A missing file beside a readable backup (that put-back
 * cut short) gets the backup back the same way. */
bool content_record_load(const std::string& path, std::vector<RecordEntry>* out, std::string* err, std::string* note);
/* Writes entries to path: a text past the caps is not written (it could not be read back), nor is a path that exists
 * and cannot be read (never written over). The text goes to <path>.tmp, flushed to the disk, and is moved over path;
 * once it has landed <path>.bak is refreshed to the same text the same way (a .bak that does not read is first moved
 * aside to <path>.bak.unreadable, never written over). A crash or power loss leaves the old record or the new one.
 * True when the record landed; *why then says when its backup could not be refreshed (else empty). read: the entries
 * the caller has just read from path, when it has: a file (or .bak) holding exactly their text is not parsed again. */
bool content_record_save(const std::string& path, const std::vector<RecordEntry>& entries, std::string* why,
                         const std::vector<RecordEntry>* read = nullptr);
/* Writes entries to path as a file of their own (the side file beside an unreadable record), no .bak: a file already
 * there holding other text, readable or not, is moved aside first as content_record_load moves a record, never
 * written over; the same text again leaves it as it is. False with *why when it could not be moved or written. */
bool content_record_save_new(const std::string& path, const std::vector<RecordEntry>& entries, std::string* why);
/* <path>.bak's entries, read only (never moved or written): false when it is missing, or with *err when it cannot be
 * read (or reading it failed): then it is not searched, which the caller logs. */
bool content_record_load_backup(const std::string& path, std::vector<RecordEntry>* out, std::string* err);
/* The record at path read only (another card's: nothing moved, repaired or written): its entries, or none when it
 * is missing, or, with *why, when it cannot be read or is larger than a record can be (refused by its size before any
 * of it is read). Nothing is thrown (a save is running). */
std::vector<RecordEntry> content_record_read_only(const std::string& path, std::string* why);
/* The warning for a save whose entry is in neither the record nor its .bak (content_record_lookup), naming why: the
 * record name read was searched and the entry is gone from it, or it could not be read (unread: the reason, over its
 * size cap say); then that the .bak does not hold it, or bak_err when the .bak could not be searched. */
std::string content_record_missing(const std::string& name, const std::string& unread, const std::string& bak_err);
/* The record after a save's entry e: every other slot's entries, this slot's CONTENT_RECORD_PER_SLOT - 1 newest
 * others (the saves the card may still hold, should this write never land) in order, then e (which replaces an entry
 * of the same save). */
std::vector<RecordEntry> content_record_add(const std::vector<RecordEntry>& all, const RecordEntry& e);
/* The entry of a save (slot, checksum, payload hash) in entries, the record at path as read, else in <path>.bak read
 * only (a refresh that never landed): true with *out, and *from_bak when it came from the backup. *err says when the
 * backup was needed but could not be searched (content_record_load_backup). */
bool content_record_lookup(const std::string& path, const std::vector<RecordEntry>& entries, int slot,
                           uint32_t checksum, uint32_t payload, RecordEntry* out, bool* from_bak, std::string* err);

/* ---- shared by the save layer and the 1.5 save converter (byte-level, so offline tools compute the same) -------- */
/* FNV-1a of n bytes (a registration's hash covers its first 0x20). */
uint32_t content_fnv(const uint8_t* p, size_t n);
/* A save payload's hash as an entry matches it: FNV-1a over +000..+4E0 less the places a load puts back (+1B8..+1BB,
 * +27C..+27F, +3ED, +3EE). p: at least 0x4E1 bytes. */
uint32_t content_payload_hash(const uint8_t* p);
/* createSavegameChecksum (main_menu.c:5004-5014): the byte sum of payload 0..0x4E3 and 0xA00 B from +0x500. p: 0xF00
 * bytes. */
uint32_t content_payload_checksum(const uint8_t* p);
/* bytes to path by way of <path>.tmp, flushed to the disk: path holds the old bytes or the new ones, never part. */
bool content_file_replace(const std::string& path, const std::string& bytes, std::string* why);
