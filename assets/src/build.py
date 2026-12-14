"""Generates the README figures from analysis/results.json (HTML -> PNG via render.py, GIFs via gif.py).
  python assets/src/build.py && python assets/src/render.py && python assets/src/gif.py"""
import json
import pathlib

HERE = pathlib.Path(__file__).parent
R = json.loads((HERE.parent.parent / "analysis" / "results.json").read_text())
chaos, clean = R["chaos"], R["clean"]
N = R["frames"]
kills = sum(c["kills"] for c in chaos)
mean_pct = sum(c["overhead_pct"] for c in chaos) / len(chaos)
mean_ov = sum(c["overhead_s"] for c in chaos) / len(chaos)
per_kill = [c["overhead_s"] / c["kills"] for c in chaos if c["kills"]]
ident = sum(c["identical_to_clean"] for c in chaos)
HEAD = '<!doctype html><html><head><meta charset="utf-8"><link rel="stylesheet" href="common.css"><style>%s</style></head><body>'
CSS_PAGE = ".frame{width:%dpx;height:%dpx;padding:%s}"


def write(name, css, body):
    (HERE / f"{name}.html").write_text(HEAD % css + body + "</body></html>", encoding="utf-8")


# ---- hero ----
write("hero", CSS_PAGE % (1280, 640, "64px 72px") + """
.frame{display:grid;grid-template-columns:1.25fr 1fr;gap:56px;align-items:center}
h1{font:800 60px/1.04 Inter;letter-spacing:-.035em;margin:22px 0 20px}
h1 em{font-style:normal;background:linear-gradient(90deg,var(--sonnet),var(--fable));-webkit-background-clip:text;color:transparent}
p.sub{font:400 21px/1.45 Inter;color:var(--text-secondary);max-width:560px}
.chips{display:flex;flex-wrap:wrap;gap:10px;margin-top:34px}
.stat{padding:36px 36px 30px;position:relative}
.big{font:700 92px/1 'JetBrains Mono';letter-spacing:-.04em;margin:14px 0 10px}
.lbl{font:500 18px/1.4 Inter}.note{font:400 14px/1.5 Inter;color:var(--text-secondary);margin-top:10px}
.badge{position:absolute;top:22px;right:22px;font:600 12px 'JetBrains Mono';color:#0b0c0e;background:var(--haiku);padding:5px 9px;border-radius:6px}
.row{display:flex;justify-content:space-between;font:500 13px 'JetBrains Mono';color:var(--text-secondary);margin:18px 0 5px}.row b{color:var(--text-primary);font-weight:500}
.bar{height:14px;border-radius:4px}
""", f"""<div class="frame"><div>
<div class="eyebrow">blender-safe-render</div>
<h1>Kill Blender <em>{kills} times</em>.<br>Lose zero frames.</h1>
<p class="sub">Long renders as resumable image-sequence chunks: crash recovery, stall watchdog, VRAM wait and a low-memory fallback.</p>
<div class="chips"><span class="chip"><span class="dot" style="background:var(--haiku)"></span>resume <small>0 missing</small></span>
<span class="chip"><span class="dot" style="background:var(--sonnet)"></span>watchdog <small>stall kill</small></span>
<span class="chip"><span class="dot" style="background:var(--fable)"></span>--chaos <small>crash test</small></span></div></div>
<div class="card stat"><span class="badge">MEASURED</span>
<div class="eyebrow">{len(chaos)} runs · {N} frames · real Blender</div>
<div class="big">+{mean_pct:.0f}%</div><div class="lbl">mean wall-clock cost of {chaos[0]['kills']} kills per run</div>
<div class="row"><span>clean run</span><b>{R['clean_wall_mean_s']:.0f} s</b></div><div class="bar" style="background:var(--opus);width:{100 * R['clean_wall_mean_s'] / (R['clean_wall_mean_s'] + mean_ov):.0f}%"></div>
<div class="row"><span>with {chaos[0]['kills']} kills (mean)</span><b>{R['clean_wall_mean_s'] + mean_ov:.0f} s</b></div><div class="bar" style="background:var(--sonnet);width:100%"></div>
<div class="note">Cycles CPU demo scene, {R['frames']} frames. Reproduce: <span class="mono" style="color:var(--text-primary)">python analysis/bench.py</span></div></div></div>""")

# ---- fig1: wall time per run ----
mx = max(c["wall_s"] for c in clean + chaos) * 1.12
rows = ""
for i, c in enumerate(clean):
    rows += f'<div class="r"><span class="n">clean #{i + 1}</span><div class="t"><div class="seg" style="width:{100 * c["wall_s"] / mx:.1f}%;background:var(--opus)"></div></div><b>{c["wall_s"]:.0f} s</b></div>'
for i, c in enumerate(chaos):
    base = R["clean_wall_mean_s"]
    rows += (f'<div class="r"><span class="n">{c["kills"]} kills #{i + 1}</span><div class="t"><div class="seg" style="width:{100 * base / mx:.1f}%;background:var(--opus)"></div>'
             f'<div class="seg" style="width:{100 * (c["wall_s"] - base) / mx:.1f}%;background:var(--sonnet)"></div></div><b>{c["wall_s"]:.0f} s</b><i>+{c["overhead_s"]:.0f} s</i></div>')
write("fig1", CSS_PAGE % (1280, 560, "44px 56px") + """
h2{font:700 30px Inter;letter-spacing:-.02em;margin:10px 0 6px}.sub{color:var(--text-secondary);font:400 16px Inter;margin-bottom:26px}
.r{display:grid;grid-template-columns:130px 1fr 70px 70px;gap:14px;align-items:center;margin:15px 0;font:500 15px 'JetBrains Mono'}
.t{height:26px;background:var(--surface-2);border-radius:6px;display:flex;overflow:hidden}.seg{height:100%}
.n{color:var(--text-secondary)}b{font-weight:600}i{font-style:normal;color:var(--sonnet)}
.leg{margin-top:26px;font:400 14px 'JetBrains Mono';color:var(--text-tertiary)}
""", f"""<div class="frame"><div class="eyebrow">FIG. 1 · WALL TIME, {N} FRAMES</div><h2>What {chaos[0]['kills']} Blender crashes cost</h2>
<div class="sub">Blue = a clean run takes {R['clean_wall_mean_s']:.0f} s on average. Orange = extra time after random kills (work lost since the last finished frame + Blender restart).</div>
{rows}<div class="leg">real Blender {R['blender'].replace('Blender ', '')} · Cycles CPU · chunk {R['chunk']} · measured, not simulated</div></div>""")

# ---- fig2: integrity grid ----
grids = ""
for i, c in enumerate(chaos):
    cells = "".join(f'<i class="{"" if (k + 1) in c["missing"] else "ok"}"></i>' for k in range(N))
    grids += (f'<div class="g"><div class="h"><span>chaos run #{i + 1}</span><b>{c["frames_on_disk"]}/{N} frames</b></div><div class="cells">{cells}</div>'
              f'<div class="m">{len(c["missing"])} missing · {c["duplicate_frames"]} duplicate · {c["kills"]} kills, {c["blender_launches"]} launches</div></div>')
write("fig2", CSS_PAGE % (1280, 560, "44px 56px") + """
h2{font:700 30px Inter;letter-spacing:-.02em;margin:10px 0 24px}
.g{margin:0 0 20px}.h{display:flex;justify-content:space-between;font:500 15px 'JetBrains Mono';color:var(--text-secondary);margin-bottom:8px}.h b{color:var(--haiku)}
.cells{display:grid;grid-template-columns:repeat(%d,1fr);gap:4px}.cells i{height:22px;border-radius:3px;background:#5a2020}.cells i.ok{background:var(--haiku)}
.m{margin-top:8px;font:400 14px 'JetBrains Mono';color:var(--text-tertiary)}
""" % N, f"""<div class="frame"><div class="eyebrow">FIG. 2 · FINAL SEQUENCE CHECK</div><h2>Every frame present after the crashes</h2>{grids}</div>""")

# ---- fig3: overhead per kill ----
b3 = "".join(f'<div class="r"><span class="n">run #{i + 1}</span><div class="t"><div class="seg" style="width:{100 * v / (max(per_kill) * 1.15):.1f}%"></div></div><b>{v:.1f} s</b></div>' for i, v in enumerate(per_kill))
write("fig3", CSS_PAGE % (1280, 460, "44px 56px") + """
h2{font:700 30px Inter;letter-spacing:-.02em;margin:10px 0 6px}.sub{color:var(--text-secondary);font:400 16px Inter;margin-bottom:26px}
.r{display:grid;grid-template-columns:90px 1fr 80px;gap:14px;align-items:center;margin:16px 0;font:500 15px 'JetBrains Mono'}
.t{height:26px;background:var(--surface-2);border-radius:6px;overflow:hidden}.seg{height:100%;background:var(--fable)}.n{color:var(--text-secondary)}
""", f"""<div class="frame"><div class="eyebrow">FIG. 3 · COST PER KILL</div><h2>Each crash costs about {sum(per_kill) / len(per_kill):.0f} s</h2>
<div class="sub">Extra wall time divided by kills, per run. Kills landed at random moments inside a chunk.</div>{b3}</div>""")
(HERE / "numbers.json").write_text(json.dumps(dict(kills=kills, mean_pct=mean_pct, mean_ov=mean_ov, per_kill=per_kill, ident=ident)))
print("ok", kills, round(mean_pct, 1))
