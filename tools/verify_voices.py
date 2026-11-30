#!/usr/bin/env python3
"""A pack Digimon's own voices in the running game (Part 3 Phase C: docs/CONTENT.md "[voice]", content/content_voice.h),
with the 1.5 pack the toggle converts at Play. Every expectation is read here from the developer's own images (the
1.5 chunks by the rule 1.5's stubs apply, GAME.md 11.1; the stock chunks from the stock disc), never from the
converter; species are picked by rule (the lowest 1.5 ids the generated pack gives a [voice] table), never by name.
Checked by state only, never by ear: a bank's sound memory (SPU RAM from its start, VHB_SOUNDBUFFER_START) holds the
first 4 KB of a chunk's body, a KEYON starts inside that bank's window, and the serve counters. Silent (Game.launch).

  voices  The generated files equal 1.5's own chunks. Then, in one session:
          - control: a stock partner (Agumon) has its own stock chunks in vab 3 (field, 0x2A000) and 4 (battle,
            0x31800): the comparison itself works;
          - field: the partner evolves into the first own-voice species (the async loaders, loadVLALL and
            readVBALLSection): vab 3 and 4 hold its two bodies; voice_field, voice_battle and voice_queue_rewrite move;
          - reload: saved there (Save Anywhere) and relaunched, Continue (the sync loader, loadPartnerSounds): both
            bodies again, served by readFileSectors;
          - stock after: the partner evolves into Agumon again: its stock bodies (VOICE_PENDING never leaks);
          - battle: the second own-voice species placed over the battle room's Rockmon (`content slot place`), a
            Vermilimon moved beside it and every enemy on screen joining: each enemy's bank (vab i + 4) holds its own
            battle body (the pack file's, or the stock chunk VBALL_SOUND names), and a KEYON starts inside the pack
            enemy's bank window during the fight.

  py -3.12 tools/verify_voices.py voices --build <abs build-debug> --seed <abs card dir> --port 17600
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from dw15_verify_common import DW, ROOT, dw15_species, dw15_tomls, gen_dir, toggle_ready, toggle_run   # noqa: E402
from verify_content import (AGUMON, BATTLE_ROOM, bind, place, relaunch, save_anywhere,       # noqa: E402
                            slot_finish)
from verify_roster_saves import SAVE_ANYWHERE                                                # noqa: E402
from verify_roster_training import force, fresh                                              # noqa: E402
from field_drive import BATTLE, ENEMY_COUNT, NPC_BASE, NPC_SIZE, PARTNER_MAX_HP                                  # noqa: E402

BANK = {3: 0x2A000, 4: 0x31800, 5: 0x34000, 6: 0x36800, 7: 0x39000}   # VHB_SOUNDBUFFER_START (GAME.md 11.1)
WINDOW = {3: 0x7800, 4: 0x2800, 5: 0x2800, 6: 0x2800, 7: 0x2800}
SAMPLE = 4096                                   # the debug server's spu_ram cap
STOCK_VBALL, STOCK_VLALL = 0x80127F40, 0x80127EFC   # u8 [type]: VBALL_SOUND, DIGIMON_VLALL_SOUND_ID (1-65)
DW15_VBALL, DW15_VLALL = 0x8011D19C, 0x801F924C
ROCKMON, VERMILIMON = 108, 88                   # the battle room's wild species (verify_finishers)
COMBAT_DATA_PTR, ENTITY_IDS, ENTITY_TABLE = 0x80134D4C, 0x66C, 0x8012F344   # CombatData*: player.entityIds[4]
COUNTERS = ("voice_field", "voice_battle", "voice_queue_rewrite")


def body(chunk):
    """A chunk's body (after its VAB header, from vbOffset), the first SAMPLE bytes."""
    vb = struct.unpack_from("<I", chunk, 4)[0]
    return chunk[vb:vb + SAMPLE]


def dw15_chunks(a, ids):
    """{1.5 id: (battle chunk, field chunk)} read from the 1.5 image through its own file table, by 1.5's rule:
    VBALL_SOUND's row; the field chunk 16 for 114, the byte's low 7 bits for 180 and up (0: 15)."""
    from check_dw15_compat import RELOCATED, Disc as Image, Exe
    img = Image(a.dw15)
    exe = Exe(img.file("/SLUS_010.32"), RELOCATED)
    files = dw15_scratch.file_table(exe)
    out = {}
    for t in ids:
        b = exe.at(DW15_VLALL + t, 1)[0]
        vl = 16 if t == 114 else (b & 0x7F) if b else 15
        vb = exe.at(DW15_VBALL + t, 1)[0]
        out[t] = (img.user((files["VBALL.VHB"][0] + vb * 7) * 2048, 7 * 2048),
                  img.user((files["VLALL.VHB"][0] + vl * 15) * 2048, 15 * 2048))
    return out


def stock_chunks(disc):
    vball, vlall = disc.read("VBALL.VHB"), disc.read("VLALL.VHB")
    battle = [vball[c * 7 * 2048:(c + 1) * 7 * 2048] for c in range(len(vball) // (7 * 2048))]
    field = lambda t: vlall[(disc.ex(STOCK_VLALL + t, 1)[0] if 1 <= t <= 65 else 15) * 15 * 2048:][:15 * 2048]
    return battle, field


def bank(g, vab):
    return bytes.fromhex(g.d.cmd("spu_ram", addr=BANK[vab], len=SAMPLE)["hex"])


def served(r, c0):
    c1 = r.counters()
    return {n: sum(v - c0.get(k, 0) for k, v in c1.items() if k.startswith("content.serve." + n + "."))
            for n in COUNTERS}


def banks_hold(r, label, battle, field):
    g, check = r.g, r.check
    check(bank(r.g, 3) == body(field), "%s: the field bank (vab 3, 0x2A000) holds its field body" % label)
    check(bank(g, 4) == body(battle), "%s: the partner's battle bank (vab 4, 0x31800) holds its battle body" % label)


def evolve(r, target, label):
    g = r.g
    g.set("evo_timer", 0)
    ok = force(g, target) and g.partner_type == target
    g.set("evo_timer", 0)
    return r.check(ok, "%s: the partner evolved into %d (%d)" % (label, target, g.partner_type))


def fight_placed(r, vb, timeout=150):
    """In the battle room, every enemy on screen joining (trigger 1), the Tamer walks into the placed enemy."""
    g, f = r.g, r.f
    g.warp(BATTLE_ROOM)
    fresh(g)
    g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
    npcs = {k: n for k in range(8) for n in [f.npc(k)] if n and n["on_map"] and n["pos"]}
    print("MEASURE room %d: %s" % (BATTLE_ROOM, {k: (n["type"], n["pos"]) for k, n in npcs.items()}), flush=True)
    mine = [n for n in npcs.values() if n["type"] == vb]
    verm = [k for k, n in npcs.items() if n["type"] == VERMILIMON]
    if not r.check(mine and verm, "the room holds the placed enemy (%d) and a Vermilimon" % vb):
        return False
    x, y, z = mine[0]["pos"]
    e = NPC_BASE + NPC_SIZE * verm[0]                 # moved beside it (verify_finishers.two_start): a stock enemy
    pd = struct.unpack("<I", g.d.read(e + 4, 4))[0]   # joins the same fight
    g.d.write_bytes(struct.pack("<3i", (x + 300) << 15, y << 15, (z + 300) << 15), e + 0x10)
    g.d.write_bytes(struct.pack("<3i", x + 300, y, z + 300), pd + 120)
    f.set_trigger(1)
    g.advance(10)
    end = time.time() + timeout
    while time.time() < end and f.gstate() not in BATTLE:
        f.go((x, z), lambda: f.gstate() in BATTLE, limit=20)
    return f.wait_for(lambda: f.gstate() == 1, 60)


def enemies(g):
    """{vab: type} of this battle's enemies: ENTITY_TABLE[entityIds[i]], i = 1..ENEMY_COUNT, in bank i + 4."""
    n = struct.unpack("<h", g.d.read(ENEMY_COUNT, 2))[0]
    cd = struct.unpack("<I", g.d.read(COMBAT_DATA_PTR, 4))[0]
    ids = g.d.read(cd + ENTITY_IDS, 4)
    out = {}
    for i in range(1, n + 1):
        p = struct.unpack("<I", g.d.read(ENTITY_TABLE + 4 * ids[i], 4))[0]
        out[i + 4] = struct.unpack("<i", g.d.read(p, 4))[0]
    return out


def voices(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    sb, sf = stock_chunks(disc)
    agumon = (sb[disc.ex(STOCK_VBALL + AGUMON, 1)[0]], sf(AGUMON))
    state = SAVE_ANYWHERE
    r = toggle_run(a, "voices", state)
    g, check = r.g, r.check
    try:
        if not toggle_ready(r):
            return slot_finish(r, "voices")
        t = dw15_tomls(a)
        sp = dw15_species(a.dw15, disc)
        own = sorted((sp[k]["id"], k) for k in t if isinstance(t[k].get("voice"), dict))
        check(len(own) == 24, "the generated pack gives 24 Digimon a [voice] table (%d)" % len(own))
        want = dw15_chunks(a, [i for i, _k in own])
        for i, k in own:
            d = os.path.join(gen_dir(a.build), "digimon", k)
            got = tuple(open(os.path.join(d, n), "rb").read() for n in ("voice_battle.vhb", "voice_field.vhb"))
            check(got == want[i], "%s (1.5 id %d): its two files are 1.5's own chunks" % (k, i))
        (ia, ka), (ib, kb) = own[0], own[1]
        print("PICK field %s (1.5 id %d), battle enemy %s (1.5 id %d)" % (ka, ia, kb, ib), flush=True)
        r.f.enter()
        if g.partner_type != AGUMON:
            evolve(r, AGUMON, "control")
        banks_hold(r, "control (Agumon, stock)", *agumon)
        c0 = r.counters()
        va = bind(r, [DW + ka])[DW + ka]
        if check(isinstance(va, int), "%s is bound (%s)" % (ka, va)) and evolve(r, va, "field"):
            d = served(r, c0)
            print("MEASURE field served: %s" % d, flush=True)
            check(all(d[n] >= 1 for n in COUNTERS), "field: the evolution's reads were served (%s)" % d)
            banks_hold(r, "field (%s, the async loaders)" % ka, *want[ia])
            save_anywhere(r)
            r = relaunch(r, a, "voices_continue", toggle_state(state), 1)
            g, check = r.g, r.check
            check(r.wait_filled(), "the new session filled the arena")
            c0 = r.counters()
            r.f.enter()
            check(g.partner_type >= 180, "after Continue the partner is a slot again (%d)" % g.partner_type)
            d = served(r, c0)
            print("MEASURE reload served: %s" % d, flush=True)
            check(d["voice_field"] >= 1 and d["voice_battle"] >= 1, "reload: Continue's reads were served (%s)" % d)
            banks_hold(r, "reload (%s, the sync loader)" % ka, *want[ia])
        if evolve(r, AGUMON, "stock after"):
            banks_hold(r, "stock after (Agumon again)", *agumon)
        vb = bind(r, [DW + kb])[DW + kb]
        if check(isinstance(vb, int), "%s is bound (%s)" % (kb, vb)):
            check(place(r, ROCKMON, DW + kb) == "-> %d" % vb, "Rockmon's records on the next maps are %s" % kb)
            g.d.cmd("spu_events_reset")
            c0 = r.counters()
            if check(fight_placed(r, vb), "a battle starts with %s among the enemies" % kb):
                d = served(r, c0)
                print("MEASURE battle served: %s" % d, flush=True)
                check(d["voice_battle"] >= 1 and d["voice_queue_rewrite"] >= 1,
                      "battle: the enemy's async read was served (%s)" % d)
                foes = enemies(g)                        # enemy i's bank is vab i + 4 (src/main/btl.c:409-414)
                ours = [v for v, t in foes.items() if t == vb]
                bad = {v: t for v, t in foes.items() if bank(g, v) != body(want[ib][0] if t == vb else
                                                                          sb[disc.ex(STOCK_VBALL + t, 1)[0]])}
                print("MEASURE enemies by bank: %s" % foes, flush=True)
                check(ours and len(foes) > len(ours), "%s and a stock enemy fight (%s)" % (kb, foes))
                check(not bad, "each enemy's bank holds its own battle body: %s's file, a stock enemy its stock "
                               "chunk (wrong: %s)" % (kb, bad))
                end, hit = time.time() + 90, []
                while time.time() < end and not hit:
                    g.advance(60)
                    ev = g.d.cmd("spu_events", count=4096)["events"]
                    hit = [e for e in ev if e["kind"] == "KEYON" and any(
                        BANK[v] <= int(e["addr"], 16) < BANK[v] + WINDOW[v] for v in ours)]
                check(hit, "a KEYON starts inside %s's bank during the fight (%s)" % (kb, hit[:3]))
        dead = r.alive()
        check(dead is None, "the game is still running%s" % ("" if dead is None else ": " + dead))
    except Exception as e:
        check(False, "exception: %r" % (e,))
    return slot_finish(r, "voices")


def toggle_state(state):
    from dw15_verify_common import TOGGLE_ON
    return TOGGLE_ON + state


def md5(path):
    return hashlib.md5(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("mode", choices=("voices",))
    ap.add_argument("--port", type=int, default=17600)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=os.path.join(ROOT, "saves"))
    ap.add_argument("--dw15", default=dw15_scratch.DW15_BIN)
    ap.add_argument("--roster", action="store_true", help="the Expanded Roster on (verify_content.Run)")
    a = ap.parse_args()
    state = os.path.join(a.build, "mods", "state.toml")
    keep = open(state, "rb").read() if os.path.exists(state) else None
    try:
        return {"voices": voices}[a.mode](a)
    finally:
        if keep is not None:
            open(state, "wb").write(keep)
        for d in ("generated",):                # packs: each mode's install_packs cleanup removes only its own
            shutil.rmtree(os.path.join(a.build, "mods", d), ignore_errors=True)
        print("state.toml md5 after restore: %s" % md5(state), flush=True)
        shutil.rmtree(os.path.join(HERE, "__pycache__"), ignore_errors=True)


if __name__ == "__main__":
    sys.exit(main())
