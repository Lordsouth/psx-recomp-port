"""verify_dw15.py fresh: a pack Fresh evolves into its first into (1.5's 0x801F9940 rule)."""
import os
import shutil
import subprocess
import sys
import tempfile

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
from dw15_verify_common import next_port, wait_evo_target                                                   # noqa: E402
from verify_content import (FIRST_SLOT, KOROMON, N_SLOTS, TEST_PACK, bind, force, scene_to,  # noqa: E402
                            slot_finish, slot_run, slot_table)
from verify_roster_training import fresh as calm_partner                                     # noqa: E402

FRESH_PACK = "dw.freshtest"
AHEAD_PACK = "dw.aheadtest"                  # sorts before FRESH_PACK, so its keys come first in key order
BOTAMON = 1
FRESH1, FRESH2, TRAIN2 = ("%s:digimon/%s" % (FRESH_PACK, n) for n in ("fresh1", "fresh2", "train2"))
EVOGUIDE = '[[feature]]\npackage_id = "dw.evoguide"\nid = "evoguide"\nenabled = true\n'
# Two Freshes: fresh1 into Koromon; fresh2 into its own In-Training train2, then Koromon (its own into, in list order,
# comes before its stock row). frombota, an In-Training whose from names Botamon (a stock Fresh, whose pair always
# wins, so the guide must not list it). The value's last item is the [evolution] line.
FRESH_ROWS = {"fresh1": ("Freshone", "fresh", 'into = ["stock:digimon/koromon"]'),
              "fresh2": ("Freshtwo", "fresh", 'into = ["%s", "stock:digimon/koromon"]' % TRAIN2),
              "train2": ("Traintwo", "in_training", None),
              "frombota": ("Frombota", "in_training", 'from = ["stock:digimon/botamon"]')}
# Another pack, whose keys sort first: ahead, an In-Training whose from names fresh1 and fresh2. It is their last
# candidate, after their own into and their stock row, so it never redirects them.
AHEAD_ROWS = {"ahead": ("Aheadone", "in_training", 'from = ["%s", "%s"]' % (FRESH1, FRESH2))}


def fresh_pack(d, pack_id, rows):
    """A synthetic pack, from the test pack's tester (stock model, texture and voice keys; no game data)."""
    tester = open(os.path.join(TEST_PACK, "digimon", "tester", "digimon.toml"), encoding="utf-8").read()
    head, tail = tester[:tester.index("[evolution]")], tester[tester.index("[gains]"):]
    os.makedirs(d)
    with open(os.path.join(d, "pack.toml"), "w", encoding="utf-8", newline="\n") as fh:
        fh.write('format = 1\nid = "%s"\nversion = "1.0.0"\ncontent_system = "1.0"\n' % pack_id)
    for n, (name, level, into) in rows.items():
        os.makedirs(os.path.join(d, "digimon", n))
        text = head.replace('name = "Tester"', 'name = "%s"' % name).replace('level = "rookie"', 'level = "%s"' % level)
        text += ("[evolution]\n%s\n\n" % into if into else "") + tail
        with open(os.path.join(d, "digimon", n, "digimon.toml"), "w", encoding="utf-8", newline="\n") as fh:
            fh.write(text)


def fresh(a):
    tmp = tempfile.mkdtemp(prefix="freshtest_")
    try:
        pack, ahead = os.path.join(tmp, FRESH_PACK), os.path.join(tmp, AHEAD_PACK)
        fresh_pack(pack, FRESH_PACK, FRESH_ROWS)
        fresh_pack(ahead, AHEAD_PACK, AHEAD_ROWS)
        p = subprocess.run([os.path.join(a.build, "content_check.exe"), "check", tmp], capture_output=True, text=True)
        print("content_check: exit %d\n%s" % (p.returncode, (p.stdout + p.stderr).strip()), flush=True)
        if p.returncode:
            print("RESULT fresh: FAIL the synthetic pack does not check", flush=True)
            return 1
        next_port(a)
        r = slot_run(a, "fresh", EVOGUIDE, packs={FRESH_PACK: pack, AHEAD_PACK: ahead})
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    try:
        run_fresh(r)
    except Exception as e:
        r.check(False, "exception: %r" % (e,))
    return slot_finish(r, "fresh")


def run_fresh(r):
    from verify_evoguide import guide, wait_fresh_model
    g, f, check = r.g, r.f, r.check
    if not check(r.wait_filled(), "dw.content filled the arena"):
        return
    rep = r.report()
    check(all(k in rep for k in (FRESH1, FRESH2, TRAIN2)) and "problem:" not in rep, "the synthetic pack loads")
    f.enter()
    for key, label in ((FRESH1, "fresh1"), (FRESH2, "fresh2")):
        g.set("evo_timer", 0)
        v = bind(r, [key])[key]
        if not check(isinstance(v, int), "%s: bound (%s)" % (label, v)):
            return
        ok = force(g, v) and g.partner_type == v
        if not check(ok, "%s: the partner evolved into it (%d, value %d)" % (label, g.partner_type, v)):
            return
        calm_partner(g)
        g.set("evo_timer", 0)
        # The Evolution Guide, before the hour: the target, nothing bound.
        guide(g, "open")
        s = wait_fresh_model(g)
        cands = [guide(g, "t %d" % i) for i in range(s["n"])]
        lines = guide(g, "lines")
        guide(g, "close")
        print("MEASURE %s guide: pick %d defined %d, candidates %s" % (label, s["pick"], s["defined"],
              [(c["t"], c["name"]) for c in cands]), flush=True)
        want_name = "Koromon" if key == FRESH1 else "Traintwo"
        order = ["Koromon", "Aheadone"] if key == FRESH1 else ["Traintwo", "Koromon", "Aheadone"]
        check([c["name"] for c in cands] == order, "%s: the guide lists its own into, its stock row, then the other "
              "pack's from edge: %s (%s)" % (label, order, [c["name"] for c in cands]))
        pick = [c for c in cands if c["t"] == s["pick"]]
        bound_before = {e for _v, e, _r, _f in slot_table(g) if e}
        check(s["defined"] == 1 and pick and pick[0]["name"] == want_name and ("Now: %s" % want_name) in lines,
              "%s: the guide's pick is %s (pick %d, 'Now: %s' drawn)" % (label, want_name, s["pick"], want_name))
        if key == FRESH1:
            check(s["pick"] == KOROMON, "%s: the guide's pick is Koromon's id %d (%d)" % (label, KOROMON, s["pick"]))
        else:
            check(s["pick"] < -1, "%s: the guide shows train2 unbound (pick %d)" % (label, s["pick"]))
        # The game's own decision at the Fresh hour (6).
        c0 = r.counters()
        g.set("evolution_target", -1)
        g.set("evo_timer", 6)
        chosen = wait_evo_target(g)
        c1 = r.counters()
        handled = c1.get("content.chooser.handled.fresh", 0) - c0.get("content.chooser.handled.fresh", 0)
        print("MEASURE %s decision: EVOLUTION_TARGET %d, handled.fresh %d, evo_timer %d"
              % (label, chosen, handled, g.evo_timer), flush=True)
        check(handled >= 1, "%s: the native Fresh chooser decided (%d)" % (label, handled))
        if key == FRESH1:
            want = KOROMON
            check(chosen == KOROMON, "%s: the game's own decision chose Koromon (%d)" % (label, chosen))
        else:
            row = slot_table(g)[chosen - FIRST_SLOT] if FIRST_SLOT <= chosen < FIRST_SLOT + N_SLOTS else None
            log = open(r.log, encoding="utf-8", errors="replace").read()
            want = chosen
            check(row is not None and row[1] and row[1] not in bound_before and row[2] == 1 and
                  ("bound %s to %d" % (TRAIN2, chosen)) in log,
                  "%s: the game's own decision chose train2, bound then to %d, refs 1 (%s)" % (label, chosen, row))
        if r.fails:                          # a wrong target: never play its scene
            return
        played = scene_to(r, want)
        g.advance(60)
        check(played and g.partner_type == want, "%s: the scene finished, the partner is %d (%d)"
              % (label, want, g.partner_type))
        check(g.evo_timer == 0, "%s: the evolution timer is 0 (%d)" % (label, g.evo_timer))
        if key == FRESH2:
            name = g.digimon_record(g.partner_type)["name"]
            check(name == "Traintwo", "%s: the partner's species name is train2's (%r)" % (label, name))
        r.shot(label)
    # A stock Fresh (Botamon) lists only its stock pair: frombota's from names it, but the pair always wins.
    ok = force(g, BOTAMON) and g.partner_type == BOTAMON
    if not check(ok, "botamon: the partner evolved into Botamon (%d)" % g.partner_type):
        return
    calm_partner(g)
    g.set("evo_timer", 0)
    guide(g, "open")
    s = wait_fresh_model(g)
    cands = [guide(g, "t %d" % i) for i in range(s["n"])]
    lines = guide(g, "lines")
    guide(g, "close")
    print("MEASURE botamon guide: pick %d, candidates %s" % (s["pick"], [(c["t"], c["name"]) for c in cands]), flush=True)
    check([c["t"] for c in cands] == [KOROMON] and s["pick"] == KOROMON and "Frombota" not in lines,
          "botamon: the guide lists only Koromon, its stock pair, not frombota (%s)" % [c["name"] for c in cands])
