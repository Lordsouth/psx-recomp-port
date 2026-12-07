"""Per-room frame cost, windowed: plaza (row 204), the Item Keeper (ROOM02, row 211), plaza again.

python tools/measure_room_cost.py --port N --tag T --seed DIR [--build DIR] [--secs 10]
       [--case opengl:native:1 ...]      renderer:internal_resolution:vsync, one launch each
python tools/measure_room_cost.py --table T [--build DIR]   markdown table of a finished run
python tools/measure_room_cost.py --profile T/CASE         host functions per frame, plaza vs Item Keeper

Every case runs with no mod packages (Smooth 60 off), in a visible window (never fullscreen), muted by Game.launch.
The settings come from the runtime's one-run overrides: --renderer, PSX_INTERNAL_RESOLUTION (lines against 240, so
480 = 2x, 960 = 4x) and PSX_VSYNC; what was applied is read back (video_info, display_timing) and stored.
The cost is the frame report's (PSX_FRAME_REPORT_MS): emulation-thread busy share, i.e. the window less its pacer
waits. busy ms/frame = emu_busy/100 * 1000/fps. A synchronized swap's block counts as busy, so latency swap_block is
stored beside it. OpenGL rows also carry frame_perf (GPU scene/present ms, primitives; the last 256 frames).
Results: <build>/roomcost/<tag>/<case>/result.json. Investigation: docs/investigations/2026-12-06-smooth60-vsync-flash-lag.md.
"""
import argparse, json, os, re, shutil, sys, time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "tools"))
from dwgame import Game, kept_state                                              # noqa: E402
from field_drive import Field                                                    # noqa: E402

ROOMS = ((204, "plaza"), (211, "item_keeper"), (204, "plaza2"))
DEFAULT_CASES = ["%s:%s:%s" % (r, ir, v) for r in ("opengl", "software")
                 for ir in ("native", "480", "960", "8k") for v in ("1", "0")
                 if not (r == "software" and ir == "8k")]       # Software caps at 4x: 8k would repeat 960
REPORT = re.compile(r"frames=(\d+) elapsed_ms=\d+ fps=([\d.]+) avg_fps=[\d.]+ emu_busy=([\d.]+)% "
                    r"render_busy=([\d.]+)% dynres=(-?\d+)")


def window_cost(log_path, f0, f1):
    """Frame-report lines whose second lies inside guest frames (f0, f1]."""
    rows = [tuple(float(x) for x in m.groups()) for m in REPORT.finditer(open(log_path, errors="replace").read())]
    rows = [r for r in rows if f0 + 50 < r[0] <= f1]
    if not rows:
        return {"lines": 0}
    fps = sum(r[1] for r in rows) / len(rows)
    busy_ms = sum(r[2] * 10.0 for r in rows)              # ms of busy time per ~1 s line
    return {"lines": len(rows), "fps": round(fps, 2), "fps_min": min(r[1] for r in rows),
            "emu_busy_pct": round(sum(r[2] for r in rows) / len(rows), 1),
            "busy_ms_per_frame": round(busy_ms / sum(r[1] for r in rows), 2),
            "busy_ms_per_frame_max": round(max(r[2] * 10.0 / r[1] for r in rows if r[1]), 2),
            "render_busy_pct": round(sum(r[3] for r in rows) / len(rows), 1),
            "dynres": sorted({int(r[4]) for r in rows})}


def run_case(a, case, out):
    renderer, ir, vsync = case.split(":")
    shutil.rmtree(out, ignore_errors=True)
    cards = os.path.join(out, "cards")
    os.makedirs(cards)
    for n in ("card1.mcd", "card2.mcd"):
        shutil.copy(os.path.join(a.seed, n), cards)
    res = {"case": case, "rooms": {}}
    log = os.path.join(out, "run.log")
    with kept_state(a.build):
        open(os.path.join(a.build, "mods", "state.toml"), "w").write("format_version = 2\n")
        g = Game.launch(exe=os.path.join(a.build, "Digimon_World_Recompiled.exe"), port=a.port, memcard_dir=cards,
                        extra_args=["--renderer", renderer], log_path=log,
                        env={"PSX_INTERNAL_RESOLUTION": ir, "PSX_VSYNC": vsync, "PSX_FRAME_REPORT_MS": "1000"})
        d = g.d
        cmd = lambda name, **kw: _safe(d, name, **kw)
        try:
            Field(g, lambda c, m: print(("PASS " if c else "FAIL ") + m, flush=True)).enter()
            for mid, name in ROOMS:
                g.warp(mid, 0)
                g.settle()
                time.sleep(2)
                f0 = d.frame()
                time.sleep(a.secs / 2)
                fp_mid = cmd("frame_perf")
                time.sleep(a.secs / 2)
                f1 = d.frame()
                r = {"frames": [f0, f1], "frame_perf": [fp_mid, cmd("frame_perf")],
                     "latency": cmd("latency", window=max(60, min(4000, f1 - f0))).get("summary"),
                     "host_profile": cmd("host_profile", frame_lo=f0, frame_hi=f1, top=400)}
                time.sleep(1.2)                                  # the next report line covers f1
                r["cost"] = window_cost(log, f0, f1)
                res["rooms"][name] = r
                print(case, name, json.dumps(r["cost"]), flush=True)
            res["video_info"], res["display_timing"] = cmd("video_info"), cmd("display_timing")
            res["frame_at_end"] = d.frame()
        finally:
            json.dump(res, open(os.path.join(out, "result.json"), "w"), indent=1, default=str)
            g.shutdown()
    return res


def _safe(d, name, **kw):
    try:
        return d.cmd(name, **kw)
    except Exception as e:          # noqa: BLE001
        return {"error": str(e)}


def table(base):
    print("| renderer | IR (applied scale) | vsync (swap) | room | fps | busy ms/frame (max s) | swap block ms "
          "| scene / present GPU ms | prims |")
    print("|---|---|---|---|---|---|---|---|---|")
    for case in sorted(os.listdir(base)):
        p = os.path.join(base, case, "result.json")
        if not os.path.exists(p):
            continue
        r = json.load(open(p))
        vi, dt = r.get("video_info", {}), r.get("display_timing", {})
        for name, room in r["rooms"].items():
            c, fp = room["cost"], (room["frame_perf"][-1] or {}).get("all", {})
            sb = (room.get("latency") or {}).get("swap_block", {}).get("mean_us", 0) / 1000.0
            gpu = "%.1f / %.1f" % (fp["scene_gpu_ms_avg"], fp["present_gpu_ms_avg"]) if fp else "-"
            print("| %s | %s (%sx) | %s (%s) | %s | %s | %s (%s) | %.2f | %s | %s |" % (
                vi.get("backend"), case.split("_")[1], vi.get("effective_scale"), dt.get("vsync_requested"),
                dt.get("swap_requested"), name, c.get("fps"), c.get("busy_ms_per_frame"),
                c.get("busy_ms_per_frame_max"), sb, gpu, fp.get("prims_avg", "-") if fp else "-"))


def profile(case_dir, exe, top):
    """Emulation-thread samples per guest frame by host function, plaza vs Item Keeper (the 1 kHz host sampler:
    a sample is about 1 ms; waits land outside the executable)."""
    sys.path.insert(0, os.path.join(ROOT, "psxrecomp", "tools"))
    import bisect, host_profile as hp                                            # noqa: E401
    table = hp.symbols(hp.find_nm(None), exe)
    keys, size = [t[0] for t in table], hp.image_size(exe)
    rooms = json.load(open(os.path.join(case_dir, "result.json")))["rooms"]
    per = {}
    for name, room in rooms.items():
        hpr, (f0, f1) = room["host_profile"], room["frames"]
        for rva_s, n in hpr.get("top", []):
            rva = int(rva_s, 16)
            i = bisect.bisect_right(keys, rva) - 1
            fn = "(outside the executable)" if (size and rva >= size) or i < 0 else table[i][1]
            per.setdefault(fn, {}).setdefault(name, 0)
            per[fn][name] += n / max(1, f1 - f0)
        print("%s: %d samples over %d frames, %.2f per frame" % (name, hpr.get("samples", 0), f1 - f0,
                                                                hpr.get("samples", 0) / max(1, f1 - f0)))
    names = list(rooms)
    print("%-60s " % "function (samples per frame)" + " ".join("%11s" % n for n in names) + "  keeper-plaza")
    for fn, v in sorted(per.items(), key=lambda kv: -abs(kv[1].get("item_keeper", 0) - kv[1].get("plaza", 0)))[:top]:
        print("%-60s " % fn[:60] + " ".join("%11.3f" % v.get(n, 0) for n in names)
              + "  %+.3f" % (v.get("item_keeper", 0) - v.get("plaza", 0)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=9300)
    ap.add_argument("--build", default=os.path.join(ROOT, "build-debug"))
    ap.add_argument("--seed", default=r"C:\Users\boura\hdb-world")
    ap.add_argument("--tag")
    ap.add_argument("--secs", type=float, default=10)
    ap.add_argument("--case", action="append")
    ap.add_argument("--table")
    ap.add_argument("--profile", help="TAG/CASE dir under <build>/roomcost: per-function cost, plaza vs Item Keeper")
    ap.add_argument("--top", type=int, default=30)
    a = ap.parse_args()
    a.build, a.seed = os.path.abspath(a.build), os.path.abspath(a.seed)
    if a.profile:
        return profile(os.path.join(a.build, "roomcost", a.profile),
                       os.path.join(a.build, "Digimon_World_Recompiled.exe"), a.top)
    if a.table:
        return table(os.path.join(a.build, "roomcost", a.table))
    for case in a.case or DEFAULT_CASES:
        try:
            run_case(a, case, os.path.join(a.build, "roomcost", a.tag, case.replace(":", "_")))
        except Exception as e:      # noqa: BLE001 -- one failed case must not lose the rest of the matrix
            print(case, "FAILED", repr(e), flush=True)


if __name__ == "__main__":
    main()
