"""verify_dw15.py smoke42, evolve_15, levels_fight, move47: the converted pack in the game, toggle on (Task 11)."""
import json
import os
import struct
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
import dw15_scratch                                                                          # noqa: E402
from dw15_verify_common import (DW, EVO_HOUR, FINISHER, NPC_HP, STOCK_MOVE_DATA, TOGGLE_ON, clear_links,  # noqa: E402
                                dw15_mmd, dw15_species, dw15_tomls, expected_links, gen_dir, launch, partner_state,
                                toggle_ready, toggle_run, wait_evo_target)
from field_drive import (BATTLE, CURRENT_COMMAND, IS_SCRIPT_PAUSED, NPC_BASE, NPC_SIZE, PARTNER_ANIM,  # noqa: E402
                         PARTNER_MAX_HP, PARTNER_STATS)
from verify_content import (ARENA, BATTLE_ROOM, DD_STRIDE, FIRST_SLOT, L, N_SLOTS, PARA, PARTNER_BUFFER,  # noqa: E402
                            SAVE_ANYWHERE, bind, disc_mmd, equip_moves, force, land_moves, mmd_same,
                            original_answer, partner_record, read_record, same_partner, save_anywhere, save_log,
                            scene_to, served, slot_finish, slot_table)
from verify_roster_training import fresh as calm_partner                                     # noqa: E402

COUNTER = 0x2D          # tech 45: BTL_isMoveUsable refuses it; it fires only from BTL_tickAttackHits (GAME.md 7.9)
ANDROMON = 40           # stock Ultimate with Counter at animation 47, as the converted Angewomon has


def smoke42(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    sp = dw15_species(a.dw15, disc)
    r = toggle_run(a, "smoke42")
    try:
        run_smoke42(r, a, disc, sp)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return slot_finish(r, "smoke42")


def run_smoke42(r, a, disc, sp):
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    keys = sorted(sp)
    have = sorted(os.listdir(os.path.join(gen_dir(a.build), "digimon")))
    check(have == keys, "the generated folders are the %d keys this tool reads from the 1.5 image (%d folders)"
          % (len(keys), len(have)))
    f.enter()
    g.set("evo_timer", 0)
    got = bind(r, [DW + k for k in keys])
    vals = {k: got.get(DW + k) for k in keys}
    if not check(all(isinstance(v, int) for v in vals.values()) and len(set(vals.values())) == len(keys),
                 "all %d are bound through content slot bind, each to its own value (%s)"
                 % (len(keys), {k: v for k, v in vals.items() if not isinstance(v, int)})):
        return
    # Rows, right after the bind: DIGIMON_DATA as 1.5's row, the bone row and count, getOriginalType's arena row.
    for k in keys:
        s, v = sp[k], vals[k]
        st = partner_state(g, v)
        row = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + v * DD_STRIDE, DD_STRIDE)[:51]
        want_ot = original_answer(disc, s["ot"])
        bad = [n for n, ok in (
            ("DIGIMON_DATA row %s != 1.5's %s" % (row.hex(), s["dd"].hex()), row == s["dd"]),
            ("skeleton pointer 0x%08X is not its bone row" % st["skeleton_ptr"], st["skeleton_ptr"] == st["bone_row_at"]),
            ("bone row %s" % st["bone_row"], st["bone_row"] == bytes(b & 0xFF for p in s["pairs"] for b in p).hex()),
            ("bone count %d, want %d" % (st["bone_count"], len(s["pairs"])), st["bone_count"] == len(s["pairs"])),
            ("ORIGINAL_TYPES %d, want %d" % (st["original_type"], want_ot), st["original_type"] == want_ot)) if not ok]
        check(not bad, "%s (%d, 1.5 id %d, %s model, finisher %d %s): rows as 1.5's, %d bones, effect type %d%s"
              % (k, v, s["id"], "own" if s["own"] else "stock", s["finisher"], s["rule"], len(s["pairs"]), want_ot,
                 "" if not bad else ": " + "; ".join(bad)))
    # Each as the partner: its model resident and drawn.
    for k in keys:
        s = sp[k]
        v = bind(r, [DW + k])[DW + k]          # idempotent; a freed slot is bound again
        c0 = r.counters()
        clear_links(g)
        g.set("evo_timer", 0)
        if not check(force(g, v) and g.partner_type == v, "%s: the partner evolved into it (%d, value %s)"
                     % (k, g.partner_type, v)):
            continue
        g.set("evo_timer", 0)
        g.advance(60)
        st = partner_state(g, v)
        want = expected_links(st, s["pairs"])
        resident = mmd_same(g, PARTNER_BUFFER, dw15_mmd(r.a, disc, k, s)) and st["partner_model"]["mmd"] == PARTNER_BUFFER
        drawn = st["links"][:len(s["pairs"])] == want
        failed = r.counters().get("content.serve.failed", 0) - c0.get("content.serve.failed", 0)
        died = r.alive()
        check(resident and drawn and not failed and died is None,
              "%s: its model is resident (%s), it draws (%d of %d bones linked as the TMD's object table + 28 x "
              "object: %s), no content.serve.failed (%d), the game is alive (%s)"
              % (k, "the pack's model.mmd" if s["own"] else s["mmd"] + ".MMD", sum(1 for x in want if x),
                 len(want), drawn, failed, died or "yes"))
        if not resident or not drawn:
            print("EVIDENCE %s: %s" % (k, json.dumps({x: st[x] for x in ("skeleton_ptr", "bone_count", "tmd_header",
                                                                        "partner_model")})), flush=True)


def levels_fight(a):
    from dw_tables import DEFAULT_BIN, Disc
    sp = dw15_species(a.dw15, Disc(DEFAULT_BIN))
    r = toggle_run(a, "levels_fight")
    record = {}
    try:
        run_levels_fight(r, sp, record)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    finally:
        with open(os.path.join(r.out, "finishers.json"), "w", encoding="utf-8", newline="\n") as fh:
            json.dump(record, fh, indent=1, sort_keys=True)
        print("MEASURE finisher record (a Phase B input, not judged): %s" % json.dumps(record, sort_keys=True),
              flush=True)
    return slot_finish(r, "levels_fight")


def run_levels_fight(r, sp, record):
    """One converted species of each level fights in the battle room: picked as the first (key order) with an own
    model and an interim finisher, else an own model, else the first."""
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    f.enter()
    for level in range(1, 6):
        cands = sorted(k for k in sp if sp[k]["level"] == level)
        k = next((x for x in cands if sp[x]["own"] and sp[x]["rule"] == "interim"),
                 next((x for x in cands if sp[x]["own"]), cands[0]))
        s = sp[k]
        v = bind(r, [DW + k])[DW + k]
        g.set("evo_timer", 0)
        if not check(force(g, v) and g.partner_type == v, "level %d: the partner evolved into %s (%d, value %s)"
                     % (level, k, g.partner_type, v)):
            return
        g.set("evo_timer", 0)
        moves = list(g.d.read(g.digimon_base() + v * DD_STRIDE + 35, 16))
        # Counter (0x2D) is left out: BTL_isMoveUsable refuses it, it fires only as a reaction (move47 tests it)
        regular = [0x2E + i for i, m in enumerate(moves) if m != 0xFF and m not in FINISHER and m != COUNTER]
        fin = [i for i, m in enumerate(moves) if m in FINISHER]
        fin_anim = 0x2E + fin[0] if fin else None
        if not check(regular, "%s: its live move list has a regular move (%s)" % (k, moves)):
            return
        g.d.write_bytes(struct.pack("<4h", 400, 400, 400, 500), PARTNER_STATS)
        equip_moves(g, (regular * 3)[:3], fin_anim)
        g.d.write_bytes(struct.pack("<4h", 9999, 9999, 9999, 9999), PARTNER_MAX_HP)
        c0 = r.counters()
        if not check(r.battle(), "%s: a battle starts in room %d" % (k, BATTLE_ROOM)):
            return
        # Only regular moves the species can cast at its MP are equipped: a move that never plays would leave
        # land_moves on its timeout with the enemies held up.
        mp = struct.unpack("<h", g.d.read(PARTNER_MAX_HP + 6, 2))[0]
        rows = {a: g.d.read(STOCK_MOVE_DATA + 16 * moves[a - 0x2E], 16) for a in regular}
        print("MEASURE %s: MP %d; move rows (anim: tech, distance, power, mpCost, range, flags) %s" % (k, mp, {
            a: (moves[a - 0x2E], *struct.unpack("<ih", row[:6]), row[6], row[8], row[13]) for a, row in rows.items()}),
            flush=True)
        regular = [a for a in regular if rows[a][6] <= mp][:3]
        if not check(regular, "%s: a regular move is castable at its MP %d" % (k, mp)):
            return
        equip = (regular * 3)[:3]             # three slots; fewer regular moves repeat
        seen, hits = land_moves(r, v, equip, fin_anim, timeout=360)
        if f.gstate() in BATTLE:            # an equipped move never played in time: land_moves still holds the
            for e in f.enemies():           # enemies up, so let them fall for the battle to end
                g.d.write_bytes(struct.pack("<h", 1), NPC_BASE + NPC_SIZE * e + NPC_HP)
        print("MEASURE %s: casts by animation %s (regular %s, finisher %s); damage events by the move playing %s"
              % (k, seen, regular, fin_anim, hits), flush=True)
        check(any(seen.get(x) for x in regular) and sum(hits.get(x, 0) for x in regular) >= 1,
              "%s (level %d): a regular move played and the enemy's HP fell while it played (%s)" % (k, level, hits))
        d = served(r, c0, "original_type")
        check(sum(d.values()) >= 1, "%s: getOriginalType answered its value (%s)" % (k, d))
        rec = record[k] = dict(level=level, value=v, finisher=moves[fin[0]] if fin else None, rule=s["rule"],
                               effect_type=s["ot"], plays=seen.get(fin_anim, 0) if fin else None,
                               damage_events=hits.get(fin_anim, 0) if fin else None)
        if fin:
            check(rec["plays"] >= 1, "%s: its %s finisher %d played (%d times; damage events %d, recorded, not judged)"
                  % (k, s["rule"], rec["finisher"], rec["plays"], rec["damage_events"]))
        r.shot("fight_%d" % level)
        end = time.time() + 180
        while time.time() < end and not (f.gstate() == 0 and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1):
            g.route("4:cross,20:none")
        if not check(f.gstate() == 0 and g.tamer_state == 0 and g.partner_type == v,
                     "%s: the battle ended and control returned, the partner still it (state %d, tamer %d, partner %d)"
                     % (k, f.gstate(), g.tamer_state, g.partner_type)):
            return


def evolve_15(a):
    from dw_tables import DEFAULT_BIN, Disc
    disc = Disc(DEFAULT_BIN)
    sp = dw15_species(a.dw15, disc)
    held = [toggle_run(a, "evolve_15", SAVE_ANYWHERE)]
    try:
        run_evolve_15(held, a, disc, sp)
    except Exception as e:
        held[0].check(False, "exception: %r" % (e,))
    return slot_finish(held[0], "evolve_15")


def run_evolve_15(held, a, disc, sp):
    r = held[0]
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    t = dw15_tomls(a)
    sid = {k: i for i, k in enumerate(dw15_scratch.stock_keys())}
    into = {k: x.get("evolution", {}).get("into", []) for k, x in t.items()}
    # 1. An edge written from the 1.5 side into a stock Digimon, by the native chooser: the first converted species
    #    (key order) whose into is one stock Digimon (a single candidate: the chooser's answer is fixed).
    src = next((k for k in t if len(into[k]) == 1 and into[k][0] in sid), None)
    if not check(src is not None, "a converted species has an edge into a stock Digimon (%s)" % src):
        return
    target, level = sid[into[src][0]], dw15_scratch.LEVELS.index(t[src]["level"]) + 1
    f.enter()
    v = bind(r, [DW + src])[DW + src]
    g.set("evo_timer", 0)
    if not check(force(g, v) and g.partner_type == v, "%s: the partner evolved into it (%d)" % (src, g.partner_type)):
        return
    calm_partner(g)
    g.set("evo_timer", 0)
    req = dict(zip(("prev", "hp", "mp", "off", "def", "speed", "brain", "care", "weight", "discipline",
                    "happiness", "battles", "techs", "flags"),
                   struct.unpack("<13hBB", g.d.read(ARENA + L["CONTENT_OFF_EVO_REQ"] + target * 28, 28))))
    print("MEASURE %s -> %s (%d): requirements, live: %s" % (src, into[src][0], target, req), flush=True)
    tl = g.d.read(ARENA + L["CONTENT_OFF_DIGIMON_DATA"] + target * DD_STRIDE + 29, 1)[0]
    for k in ("hp", "mp"):                    # stored /10 except for a Rookie target
        g.set(k, max(req[k], 1) * (1 if tl == 3 else 10))
    for k, fld in (("off", "off"), ("def", "def"), ("speed", "speed"), ("brain", "brain")):
        g.set(fld, max(req[k], 1))
    for fld, val in (("care_mistakes", max(req["care"], 0)), ("weight", max(req["weight"], 0)),
                     ("discipline", 100), ("happiness", 100), ("battles", max(req["battles"], 0))):
        g.set(fld, val)
    c0 = r.counters()
    g.set("evolution_target", -1)
    g.set("evo_timer", EVO_HOUR[level])
    chosen = wait_evo_target(g)
    c1 = r.counters()
    name = "content.chooser.handled." + {3: "rookie", 4: "champion"}[level]
    check(chosen == target, "%s: the game's own decision at hour %d chose %s (%d, want %d)"
          % (src, EVO_HOUR[level], into[src][0], chosen, target))
    check(c1.get(name, 0) > c0.get(name, 0), "%s: the native chooser decided (%s)" % (src, name))
    if r.fails:
        return
    played = scene_to(r, target)
    g.advance(60)
    check(played and g.partner_type == target, "the scene finished, the partner is %d (%d)" % (target, g.partner_type))
    check(mmd_same(g, PARTNER_BUFFER, disc_mmd(disc, target)), "its stock model is resident in the partner buffer")

    # 2. A converted Fresh evolves into its first into at the hour, a converted In-Training bound then.
    fr = next((k for k in t if t[k]["level"] == "fresh" and into[k] and into[k][0].startswith(DW)), None)
    if not check(fr is not None, "a converted Fresh's first into is a converted species (%s)" % fr):
        return
    nxt = into[fr][0]
    nk = nxt[len(DW):]
    vf = bind(r, [DW + fr])[DW + fr]
    g.set("evo_timer", 0)
    if not check(force(g, vf) and g.partner_type == vf, "%s: the partner evolved into it (%d)" % (fr, g.partner_type)):
        return
    calm_partner(g)
    bound_before = {e for _v, e, _r, _f in slot_table(g) if e}
    c0 = r.counters()
    g.set("evolution_target", -1)
    g.set("evo_timer", 6)
    chosen = wait_evo_target(g)
    c1 = r.counters()
    row = slot_table(g)[chosen - FIRST_SLOT] if FIRST_SLOT <= chosen < FIRST_SLOT + N_SLOTS else None
    log = open(r.log, encoding="utf-8", errors="replace").read()
    check(c1.get("content.chooser.handled.fresh", 0) > c0.get("content.chooser.handled.fresh", 0),
          "%s: the native Fresh chooser decided" % fr)
    check(row is not None and row[1] and row[1] not in bound_before and ("bound %s to %d" % (nxt, chosen)) in log,
          "%s: the game's own decision at hour 6 chose its first into %s, bound then to %d (%s)" % (fr, nxt, chosen, row))
    if r.fails:
        return
    played = scene_to(r, chosen)
    g.advance(60)
    check(played and g.partner_type == chosen and g.evo_timer == 0, "the scene finished: the partner is %d (%d), "
          "evoTimer %d" % (chosen, g.partner_type, g.evo_timer))
    check(g.digimon_record(g.partner_type)["name"] == t[nk]["name"], "the partner's species name is %s's" % nk)
    sn = sp[nk]
    check(mmd_same(g, PARTNER_BUFFER, dw15_mmd(a, disc, nk, sn)), "%s's model is resident" % nk)

    # 3. Saved, relaunched and Continued: the partner is the converted species again.
    s0, rec = save_anywhere(r)
    ent = [e for e in (read_record(r.cards) or {}).get("save", []) if e.get("slot") == 0
           and e.get("checksum") == struct.unpack_from("<I", s0, 0x4FC)[0]]
    check(len(ent) == 1 and ent[0].get("partner", {}).get("key") == nxt,
          "the content record keys slot 0's save to %s (%s)" % (nxt, ent))
    r.g.shutdown()
    r2 = launch(a, "evolve_15_continue", TOGGLE_ON + SAVE_ANYWHERE, cards=r.cards)
    r2.fails[:0], r2.cleanup = r.fails, r.cleanup
    held[0] = r = r2
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    f.enter()
    bound = [s for s in slot_table(g) if s[1]]
    lg = save_log(r)
    check(len(bound) == 1 and g.partner_type == bound[0][0] and "loaded slot 0" in lg and nxt in lg,
          "after Continue the partner is %s, bound anew (partner %d, bindings %s)" % (nxt, g.partner_type, bound))
    same_partner(r, partner_record(g), rec, "after Continue")
    check(mmd_same(g, PARTNER_BUFFER, dw15_mmd(a, disc, nk, sn)), "after Continue %s's model is resident" % nk)


def move47(a):
    from dw_tables import DEFAULT_BIN, Disc
    sp = dw15_species(a.dw15, Disc(DEFAULT_BIN))
    r = toggle_run(a, "move47")
    try:
        run_move47(r, sp)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return slot_finish(r, "move47")


def melee_enemies(g, f):
    """Each enemy's move list cut to its first melee tech (range 1, not Counter, not a finisher), all its weight on
    it: -> {slot: (type, anim, tech)}; None for an enemy with no such tech."""
    out = {}
    for e in f.enemies():
        base = NPC_BASE + NPC_SIZE * e
        t = struct.unpack("<i", g.d.read(base, 4))[0]
        row = list(g.d.read(g.digimon_base() + t * DD_STRIDE + 35, 16))
        pick = next((i for i, m in enumerate(row) if m < 0x3A and m != COUNTER
                     and g.d.read(STOCK_MOVE_DATA + 16 * m + 8, 1)[0] == 1), None)
        out[e] = None if pick is None else (t, 0x2E + pick, row[pick])
        if pick is not None:                               # BaseStats movesPrio, moves (DigimonEntity +0x38)
            g.d.write_bytes(bytes([100, 0, 0, 0, 0x2E + pick, 0xFF, 0xFF, 0xFF]), base + 0x38 + 8)
    return out


def counter_watch(r, anim, seconds, command):
    """seconds of fight with COMBAT_DATA currentCommand held at `command`, both sides' MP and HP held up: -> (casts of
    anim, damage events to the enemies while anim played, animations seen)."""
    g, f = r.g, r.f
    h16 = lambda at: struct.unpack("<h", g.d.read(at, 2))[0]
    casts, hits, last, held, played, t0 = 0, 0, None, {}, {}, time.time()
    while time.time() - t0 < seconds and f.gstate() in BATTLE:
        g.d.write_bytes(bytes([command]), CURRENT_COMMAND)
        g.d.write_bytes(struct.pack("<hh", 9999, 9999), PARTNER_MAX_HP + 4)
        now = g.d.read(PARTNER_ANIM, 1)[0]
        casts += now == anim and last != anim
        if now != last:
            played[now] = played.get(now, 0) + 1
        last = now
        for e in f.enemies():
            at = NPC_BASE + NPC_SIZE * e + NPC_HP
            g.d.write_bytes(struct.pack("<h", 9999), at + 2)     # currentMP: a melee tech stays affordable
            if e in held and h16(at) < held[e] and now == anim:
                hits += 1
            if e not in held or h16(at) < 5000:
                g.d.write_bytes(struct.pack("<h", 9000), at)
            held[e] = h16(at)
        time.sleep(0.02)
    return casts, hits, dict(sorted(played.items()))


def run_move47(r, sp):
    """Animation 47 (tech 45, Counter) on the stock Andromon, then on the converted Angewomon, the only move
    equipped: as a command (currentCommand 8, Phase B's probe) it never casts, by the stock rule; against melee
    enemies, the partner standing (command 6, Defense) at speed 999, it counters."""
    g, f, check = r.g, r.f, r.check
    if not toggle_ready(r):
        return
    f.enter()
    res = {}
    for label, key in (("stock Andromon", None), ("converted angewomon", "angewomon")):
        v = ANDROMON if key is None else bind(r, [DW + key])[DW + key]
        g.set("evo_timer", 0)
        if not check(force(g, v) and g.partner_type == v, "%s: the partner evolved into it (%d, value %s)"
                     % (label, g.partner_type, v)):
            return
        g.set("evo_timer", 0)
        moves = list(g.d.read(g.digimon_base() + v * DD_STRIDE + 35, 16))
        if not check(moves[1] == COUNTER, "%s: animation 47 is tech 45, Counter (move list %s)" % (label, moves)):
            return
        g.d.write_bytes(struct.pack("<4h", 400, 400, 999, 500), PARTNER_STATS)   # speed/level >= 100: a sure roll
        equip_moves(g, [47, 0xFF, 0xFF])
        if not check(r.battle(), "%s: a battle starts in room %d" % (label, BATTLE_ROOM)):
            return
        g.d.write_bytes(struct.pack("<4h", 400, 400, 999, 500), PARTNER_STATS)
        equip_moves(g, [47, 0xFF, 0xFF])
        cond = struct.unpack("<H", g.d.read(PARA, 2))[0]
        cmd = counter_watch(r, 47, 15, 8)
        print("MEASURE %s: as a command (8) for 15 s: casts %d, animations %s; partner condition 0x%X"
              % (label, cmd[0], cmd[2], cond), flush=True)
        foes = melee_enemies(g, f)
        print("MEASURE %s: enemies (slot: type, anim, melee tech) %s" % (label, foes), flush=True)
        if not check(foes and all(foes.values()), "%s: every enemy has a melee tech to attack with (%s)"
                     % (label, foes)):
            return
        ctr = counter_watch(r, 47, 60, 6)
        res[label] = dict(command_casts=cmd[0], counter_casts=ctr[0], counter_hits=ctr[1], animations=ctr[2])
        print("MEASURE %s: against melee for 60 s: %s" % (label, res[label]), flush=True)
        check(ctr[0] >= 1, "%s: animation 47 (Counter) cast at least once in 60 s (%d casts, %d damage events while "
              "it played)" % (label, ctr[0], ctr[1]))
        r.shot("move47_%s" % ("stock" if key is None else key))
        g.d.write_bytes(bytes([3]), CURRENT_COMMAND)     # Your Call with a castable move ends it, as levels_fight
        land_moves(r, v, [46, 46, 46], timeout=120)
        if f.gstate() in BATTLE:
            for e in f.enemies():
                g.d.write_bytes(struct.pack("<h", 1), NPC_BASE + NPC_SIZE * e + NPC_HP)
        end = time.time() + 180
        while time.time() < end and not (f.gstate() == 0 and g.tamer_state == 0 and f.i32(IS_SCRIPT_PAUSED) == 1):
            g.route("4:cross,20:none")
        if not check(f.gstate() == 0 and g.tamer_state == 0, "%s: the battle ended and control returned (state %d, "
                     "tamer %d)" % (label, f.gstate(), g.tamer_state)):
            return
    if len(res) == 2:
        s, c = res["stock Andromon"], res["converted angewomon"]
        check(c["command_casts"] == s["command_casts"] == 0,
              "as a command neither casts, the converted as the stock (%d, %d): BTL_isMoveUsable refuses tech 0x2D"
              % (c["command_casts"], s["command_casts"]))
