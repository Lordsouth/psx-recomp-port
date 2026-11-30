/* A pack Digimon's own voice (docs/CONTENT.md, "[voice]"; docs/INTERNALS.md 3.6, "Models, textures and voices").
 *
 * The game reads a Digimon's battle voice (7 sectors of VBALL.VHB at VBALL_SOUND[type] * 7) and, for the partner,
 * its field voice (15 sectors of VLALL.VHB) into GENERAL_BUFFER, then parses and uploads that buffer into a sound bank
 * (vab 3 field, 4 partner battle, 5-7 enemies; src/main/sound.c, sound_async.c). Both banks share the buffer, and
 * loadVLALL queues the battle read before the field read, so a pack's bytes are written where the buffer is
 * consumed, never where a read is queued:
 *   - sync loaders (loadPartnerSounds, loadDigimonSounds): in the readFileSectors override (content_assets.cpp);
 *   - async battle bank (readVBALLSection): on entry to loadSoundFinishCallback (0x800E8C04, run by the file queue);
 *   - async field bank (loadVLALL): on entry to uploadSoundBuffer (0x800E8E4C).
 * A bound slot with a battle file has VBALL_SOUND[v] = v, a sentinel (stock chunks are 0-70). The override on
 * addFileReadRequestSection (0x800E3AF4) rewrites a sentinel offset to chunk 0, so the stock CD read of a real chunk
 * runs and an out-of-file offset never reaches the disc. The arena's VOICE_PENDING holds, per bank, the slot whose
 * bytes it waits for (0 none); it is rewritten on every voice request, stock ones included, and lives in guest RAM, so
 * a savestate carries it. Emulation thread only. */
#pragma once
#include <cstdint>

struct CPUState;

/* loadPartnerSounds and loadVLALL (content_assets.cpp's voice_field and voice_evolve) call this on every call: the field
 * bank (vab 3) waits for slot `type`'s field file when it has one, else for nothing. */
void content_voice_field_request(uint32_t type);

/* readFileSectors (content_assets.cpp's read_sectors) asks this first: a VBALL read at a slot's sentinel offset gets its
 * battle bytes, and VLALL's chunk 15 its field bytes while the field bank waits for that slot (1, answered). A VBALL
 * offset past the file that names no servable slot is rewritten to chunk 0 (0, the stock body runs). */
int content_voice_read_sectors(struct CPUState* cpu);
