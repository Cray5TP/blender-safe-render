"""Measures crash recovery on the procedural demo scene (real Blender, real kills).
  python analysis/bench.py --blender /path/to/blender [--frames 48] [--chaos-trials 3] [--kills 4]
Writes analysis/results.json. Runs: N clean runs (no kills), then K chaos runs where Blender is killed
`--kills` times at random moments. For every run it checks the final sequence: missing frames, duplicate
frames (identical bytes), and whether each frame is byte-identical to the clean render."""
import argparse
import hashlib
import json
import os
import shutil
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
import safe_render as sr  # noqa: E402


def sha(p): return hashlib.sha256(p.read_bytes()).hexdigest()


def run(blender, blend, out, a, chaos_seed=None):
    cmd = [sys.executable, str(ROOT / "safe_render.py"), "--blender", blender, "--blend", str(blend), "--out", str(out),
           "--end", str(a.frames), "--chunk", str(a.chunk), "--engine", "CYCLES", "--device", "CPU", "--need-mb", "0", "--poll", "0.5"]
    if chaos_seed is not None:
        cmd += ["--chaos", str(a.chaos_s), "--chaos-kills", str(a.kills), "--chaos-seed", str(chaos_seed)]
    t0 = time.time()
    rc = subprocess.run(cmd, capture_output=True, text=True).returncode
    wall = time.time() - t0
    ev = [json.loads(line) for line in (out / "safe_render.jsonl").read_text().splitlines()]
    files = sorted(out.glob("f_*.png"))
    names = {p.name for p in files}
    hashes = [sha(p) for p in files]
    return dict(rc=rc, wall_s=round(wall, 1), frames_on_disk=len(files),
                missing=[i for i in range(1, a.frames + 1) if f"f_{i:04d}.png" not in names],
                duplicate_frames=len(hashes) - len(set(hashes)),
                kills=sum(e["ev"] == "chaos_kill" for e in ev),
                kill_after_s=[e["after_s"] for e in ev if e["ev"] == "chaos_kill"],
                bad_frames_removed=sum(len(e["frames"]) for e in ev if e["ev"] == "removed_bad_frames"),
                blender_launches=sum(e["ev"] == "chunk_end" for e in ev),
                profiles=sorted({e["profile"] for e in ev if e["ev"] == "chunk_end"}),
                hashes={p.name: h for p, h in zip(files, hashes)})


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--blender", default=os.environ.get("BLENDER"))
    ap.add_argument("--frames", type=int, default=48); ap.add_argument("--chunk", type=int, default=8)
    ap.add_argument("--clean-runs", type=int, default=2); ap.add_argument("--chaos-trials", type=int, default=3)
    ap.add_argument("--kills", type=int, default=4); ap.add_argument("--chaos-s", type=float, default=9)
    a = ap.parse_args()
    work = Path(tempfile.mkdtemp(prefix="sr_bench_"))
    env = dict(os.environ, DEMO_SAMPLES="96", DEMO_RES="640", DEMO_FRAMES=str(a.frames))
    blend = work / "demo.blend"
    subprocess.run([a.blender, "-b", "--factory-startup", "--python-exit-code", "3", "--python", str(ROOT / "examples" / "demo_scene.py"),
                    "--python-expr", f"import bpy; bpy.ops.wm.save_as_mainfile(filepath=r'{blend}')"], env=env, check=True, capture_output=True)
    res = dict(frames=a.frames, chunk=a.chunk, scene="examples/demo_scene.py, Cycles CPU, 96 samples, 640x360",
               blender=subprocess.run([a.blender, "-v"], capture_output=True, text=True).stdout.splitlines()[0],
               cpu=os.environ.get("PROCESSOR_IDENTIFIER", ""), clean=[], chaos=[])
    for i in range(a.clean_runs):
        out = work / f"clean{i}"; r = run(a.blender, blend, out, a); res["clean"].append(r); print("clean", i, r["wall_s"], "s", flush=True)
    ref = res["clean"][0]["hashes"]
    for i in range(a.chaos_trials):
        out = work / f"chaos{i}"; r = run(a.blender, blend, out, a, chaos_seed=i + 1)
        r["identical_to_clean"] = sum(ref.get(k) == v for k, v in r["hashes"].items()); res["chaos"].append(r)
        print("chaos", i, r["wall_s"], "s", "kills", r["kills"], "missing", r["missing"], flush=True)
    clean_wall = statistics.mean(r["wall_s"] for r in res["clean"])
    res["clean_wall_mean_s"] = round(clean_wall, 1)
    res["clean_runs_identical_to_each_other"] = sum(res["clean"][0]["hashes"].get(k) == v for k, v in res["clean"][-1]["hashes"].items())
    for r in res["chaos"]:
        r["overhead_s"] = round(r["wall_s"] - clean_wall, 1); r["overhead_pct"] = round(100 * (r["wall_s"] / clean_wall - 1), 1)
    for r in res["clean"] + res["chaos"]: r.pop("hashes")
    (ROOT / "analysis" / "results.json").write_text(json.dumps(res, indent=1))
    shutil.rmtree(work, ignore_errors=True)
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
