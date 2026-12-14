"""safe_render.py - long Blender renders that survive crashes, stalls and VRAM pressure.

How it stays alive
  1. Renders an image sequence (never mp4) with Overwrite off + Placeholders on, so every
     restart skips finished frames. 0-byte / truncated / unreadable / all-black frames are deleted
     before each attempt (a crash leaves a 0-byte placeholder behind).
  2. Runs Blender in chunks of N frames (fresh process each chunk = no leak build-up).
  3. Watchdog: kills Blender if no new frame appears for --stall seconds.
  4. Before each chunk: waits for free VRAM >= --need-mb, optionally honours a shared lock file
     (--lock PATH) and refuses to start while a process from --avoid-process is running.
  5. Retry ladder per failing frame: normal -> low-memory profile (smaller tiles, texture limit,
     persistent data off, fewer samples) -> CPU fallback (Cycles only) -> give up and log.
  6. Optional build step: a Python builder script makes the scene once and saves a checkpoint
     .blend, so a crash never costs the scene setup again.
  Log: <out>/safe_render.jsonl, summary printed at the end, exit code 0 only if every frame exists.

Usage
  python safe_render.py --blender /path/to/blender --blend scene.blend --out frames --start 1 --end 240
  (or set the BLENDER environment variable instead of --blender)
  python safe_render.py --build make_scene.py --out frames --end 90
  extra:  --chunk 30 --stall 600 --need-mb 2500 --engine CYCLES --device OPTIX --expr "bpy.context.scene.cycles.samples=64"
          --lock /tmp/gpu.lock --avoid-process game.exe --avoid-process other.exe
  test :  --chaos 25  (kills Blender once, 25 s into the first chunk, to prove resume works)
          --chaos 25 --chaos-kills 3 --chaos-seed 7  (3 kills at random times between 25% and 100% of 25 s)
"""
import argparse
import json
import os
import random
import subprocess
import sys
import time
from pathlib import Path

LOCK_STALE_S = 2 * 3600

# Python run inside Blender before the frames are rendered (resume + profile knobs).
PRE = """
import bpy, os
sc = bpy.context.scene; r = sc.render
r.use_overwrite = False; r.use_placeholder = True
r.image_settings.file_format = 'PNG'
prof = os.environ.get('SR_PROFILE', 'normal'); eng = os.environ.get('SR_ENGINE')
if eng: r.engine = {'EEVEE': 'BLENDER_EEVEE', 'CYCLES': 'CYCLES'}.get(eng, eng)
if r.engine == 'CYCLES':
    c = sc.cycles; dev = os.environ.get('SR_DEVICE', 'GPU')
    if dev == 'CPU': c.device = 'CPU'
    else:
        try:
            p = bpy.context.preferences.addons['cycles'].preferences
            p.compute_device_type = dev; p.get_devices()
            for d in p.devices: d.use = d.type != 'CPU'
            c.device = 'GPU'
        except Exception as e: print('[safe_render] device setup failed:', e); c.device = 'CPU'
    if prof != 'normal':
        for k, v in (('use_persistent_data', False), ('simplify_subdivision_render', 2), ('use_simplify', True)):
            try: setattr(r, k, v)
            except Exception as e: print('[safe_render] skip', k, e)
        for k, v in (('use_auto_tile', True), ('tile_size', 256), ('texture_limit_render', '2048')):
            try: setattr(c, k, v)
            except Exception as e: print('[safe_render] skip', k, e)
        c.samples = max(16, c.samples // 2)
else:
    if prof != 'normal':
        e = sc.eevee; e.taa_render_samples = max(16, e.taa_render_samples // 2)
        r.use_simplify = True; r.simplify_subdivision_render = 2
        try: e.shadow_pool_size = '256'
        except Exception: pass
exec(os.environ.get('SR_EXPR', ''))
print('[safe_render] profile', prof, 'engine', r.engine)
"""

PNG_END = b"\x00\x00\x00\x00IEND\xaeB`\x82"


def vram():
    try:
        q = subprocess.run(["nvidia-smi", "--query-gpu=memory.used,memory.total", "--format=csv,noheader,nounits"],
                           capture_output=True, text=True, timeout=15).stdout.strip().splitlines()[0]
        used, total = (int(x) for x in q.split(","))
        return used, total
    except Exception:
        return None, None


def process_running(names):
    """First name from `names` found in the process list (case-insensitive substring), else None."""
    if not names:
        return None
    try:
        cmd = ["tasklist"] if sys.platform == "win32" else ["ps", "-A", "-o", "comm"]
        out = subprocess.run(cmd, capture_output=True, text=True, timeout=60).stdout.lower()
        return next((g for g in names if g.lower() in out), None)
    except Exception:
        return None


class Lock:
    """Optional shared lock file (create-if-absent). path=None means no locking."""

    def __init__(self, name, path=None):
        self.name, self.path, self.held = name, Path(path) if path else None, False

    def acquire(self, log):
        if not self.path:
            return
        while True:
            try:
                # exclusive create: if someone grabs it between exists() and write, we must not overwrite
                with open(self.path, "x", encoding="utf-8") as f:
                    f.write(f"{self.name} {time.strftime('%H:%M:%S')}\n")
                self.held = True
                return
            except FileExistsError:
                pass
            except OSError as e:
                log("lock_error", err=str(e)); time.sleep(30); continue
            try:
                owner = self.path.read_text(errors="ignore").strip(); age = time.time() - self.path.stat().st_mtime
            except FileNotFoundError:
                continue                                                  # just released - try again
            if owner.startswith(self.name):
                self.held = True; return
            if age >= LOCK_STALE_S:
                self.path.unlink(missing_ok=True); continue               # only locks older than 2 h are removed
            log("wait_lock", owner=owner, age_s=int(age)); time.sleep(60)

    def release(self):
        if self.held and self.path and self.path.exists() and self.path.read_text(errors="ignore").startswith(self.name):
            self.path.unlink()
        self.held = False


def frame_path(out, i): return out / f"f_{i:04d}.png"


def frame_ok(p: Path):
    if not p.exists() or p.stat().st_size == 0: return False
    try:
        with open(p, "rb") as f:                       # a killed writer leaves a PNG without its IEND chunk
            f.seek(-12, 2)
            if f.read(12) != PNG_END: return False
    except OSError:
        return False
    try:
        from PIL import Image
        with Image.open(p) as im:
            im.load(); ex = im.convert("L").getextrema()
        return ex[1] > 2  # all-black frame = failed render
    except ImportError:
        return True
    except Exception:
        return False


def clean_bad(out, frames):
    bad = [i for i in frames if frame_path(out, i).exists() and not frame_ok(frame_path(out, i))]
    for i in bad: frame_path(out, i).unlink()
    return bad


def missing(out, frames): return [i for i in frames if not frame_ok(frame_path(out, i))]


def plan_chunk(todo, chunk, end):
    """Next chunk = from the first missing frame, at most `chunk` frames, never past `end`."""
    s = todo[0]
    return s, min(s + chunk - 1, end)


def make_ladder(engine):
    return ["normal", "lowmem", "cpu"] if (engine or "").upper() == "CYCLES" else ["normal", "lowmem"]


def profile_for(tries, first_frame, max_tries, ladder):
    """Profile of the next attempt: moves one rung down the ladder every `max_tries` failures of the first frame."""
    return ladder[min(tries.get(first_frame, 0) // max_tries, len(ladder) - 1)]


def kill_reason(now, t0, last_change, chaos_s, stall_s):
    """Why the watchdog should kill Blender right now: 'chaos', 'stall' or None."""
    if chaos_s and now - t0 > chaos_s: return "chaos"
    if now - last_change > stall_s: return "stall"
    return None


def chaos_plan(seconds, kills, seed):
    """Delays (s after chunk start) for the injected kills. No seed -> exactly `seconds`; seed -> random in [25%, 100%]."""
    if not seconds or kills <= 0: return []
    if seed is None: return [seconds] * kills
    rng = random.Random(seed)
    return [round(rng.uniform(seconds * 0.25, seconds), 2) for _ in range(kills)]


def run_chunk(a, blend, out, s, e, profile, log, chaos):
    env = dict(os.environ, SR_PROFILE=profile, SR_EXPR=a.expr or "")
    if a.engine: env["SR_ENGINE"] = a.engine
    env["SR_DEVICE"] = "CPU" if profile == "cpu" else a.device
    cmd = [a.blender, "-b", "--factory-startup", str(blend), "--python-exit-code", "3", "--python-expr", PRE,
           "-o", str(out / "f_####"), "-F", "PNG", "-x", "1", "-s", str(s), "-e", str(e), "-a"]
    t0 = time.time(); logf = open(out / "blender_last.log", "w", encoding="utf-8", errors="ignore")
    p = subprocess.Popen(cmd, stdout=logf, stderr=subprocess.STDOUT, env=env)
    def count(): return len([i for i in range(s, e + 1) if frame_path(out, i).exists() and frame_path(out, i).stat().st_size > 0])
    last_count, last_change, peak = count(), time.time(), 0
    while p.poll() is None:
        time.sleep(a.poll); (out / ".safe_render.pid").touch()
        used, _ = vram(); peak = max(peak, used or 0)
        n = count()
        if n != last_count: last_count, last_change = n, time.time()
        why = kill_reason(time.time(), t0, last_change, chaos[0] if chaos else 0, a.stall)
        if why == "chaos":
            log("chaos_kill", after_s=chaos.pop(0)); p.kill(); break
        if why == "stall":
            log("stall_kill", chunk=[s, e], idle_s=int(time.time() - last_change)); p.kill(); break
    p.wait(); logf.close()
    log("chunk_end", chunk=[s, e], profile=profile, rc=p.returncode, secs=round(time.time() - t0, 1), vram_peak_mb=peak)
    return p.returncode


def build_checkpoint(a, out, log):
    blend = out / "checkpoint.blend"
    if blend.exists(): log("checkpoint_reuse", blend=str(blend)); return blend
    # the builder script runs in a fresh Blender; the frame range is set and the scene saved afterwards
    expr = (f"{a.build_expr}\nimport bpy\n"
            f"bpy.context.scene.frame_start={a.start}; bpy.context.scene.frame_end={a.end}; "
            f"bpy.ops.wm.save_as_mainfile(filepath=r'{blend}')")
    r = subprocess.run([a.blender, "-b", "--factory-startup", "--python-exit-code", "3", "--python", str(a.build),
                        "--python-expr", expr], capture_output=True, text=True, errors="ignore")
    log("checkpoint_built", rc=r.returncode, blend=str(blend))
    if r.returncode != 0 or not blend.exists(): print(r.stdout[-3000:]); sys.exit("checkpoint build failed")
    return blend


def build_parser():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--blender", default=os.environ.get("BLENDER"), help="path to the blender executable (default: $BLENDER)")
    ap.add_argument("--blend", help=".blend file to render")
    ap.add_argument("--build", help="python script that builds the scene; saved once as checkpoint.blend")
    ap.add_argument("--build-expr", default="", help="python run after the builder, before saving the checkpoint")
    ap.add_argument("--out", required=True); ap.add_argument("--start", type=int, default=1); ap.add_argument("--end", type=int, required=True)
    ap.add_argument("--chunk", type=int, default=30); ap.add_argument("--stall", type=int, default=600)
    ap.add_argument("--need-mb", type=int, default=2500); ap.add_argument("--max-tries", type=int, default=3)
    ap.add_argument("--engine"); ap.add_argument("--device", default="OPTIX"); ap.add_argument("--expr", default="")
    ap.add_argument("--name", default="safe_render")
    ap.add_argument("--lock", default=None, help="shared GPU lock file path (default: no lock)")
    ap.add_argument("--avoid-process", action="append", default=[], metavar="NAME",
                    help="do not start while a process with this name runs (repeatable, default: none)")
    ap.add_argument("--poll", type=float, default=2, help="watchdog poll interval in seconds")
    ap.add_argument("--chaos", type=float, default=0, help="kill Blender this many seconds into a chunk (crash test)")
    ap.add_argument("--chaos-kills", type=int, default=1); ap.add_argument("--chaos-seed", type=int, default=None)
    return ap


def main(argv=None):
    ap = build_parser()
    a = ap.parse_args(argv)
    if not a.blender or not Path(a.blender).exists():
        ap.error("Blender not found: pass --blender PATH or set the BLENDER environment variable")
    if bool(a.blend) == bool(a.build):
        ap.error("give exactly one of --blend or --build")
    out = Path(a.out).resolve(); out.mkdir(parents=True, exist_ok=True)  # Blender resolves a relative -o against its own folder
    # one supervisor per folder: a second one would delete the first one's in-progress placeholders
    guard = out / ".safe_render.pid"
    if guard.exists() and time.time() - guard.stat().st_mtime < a.stall + 120:
        sys.exit(f"another safe_render is using {out} (delete {guard} if it is dead)")
    guard.write_text(str(os.getpid()))
    jl = open(out / "safe_render.jsonl", "a", encoding="utf-8")

    def log(ev, **kw):
        rec = dict(t=time.strftime("%H:%M:%S"), ev=ev, **kw); jl.write(json.dumps(rec) + "\n"); jl.flush()
        print("[safe_render]", json.dumps(rec), flush=True)

    blend = Path(a.blend) if a.blend else build_checkpoint(a, out, log)
    frames = list(range(a.start, a.end + 1)); tries = {}
    lock = Lock(a.name, a.lock); chaos = chaos_plan(a.chaos, a.chaos_kills, a.chaos_seed); t0 = time.time()
    ladder = make_ladder(a.engine)
    try:
        while True:
            bad = clean_bad(out, frames)
            if bad: log("removed_bad_frames", frames=bad)
            todo = [i for i in missing(out, frames) if tries.get(i, 0) < a.max_tries * len(ladder)]
            if not todo: break
            g = process_running(a.avoid_process)
            if g: log("avoided_process_running_wait", process=g); time.sleep(120); continue
            lock.acquire(log)
            used, total = vram()
            if used is not None and total - used < a.need_mb:
                log("low_vram_wait", free_mb=total - used, need_mb=a.need_mb); lock.release(); time.sleep(60); continue
            s, e = plan_chunk(todo, a.chunk, a.end)
            run_chunk(a, blend, out, s, e, profile_for(tries, s, a.max_tries, ladder), log, chaos)
            # frames render in order, so only the first missing one was in progress when Blender died;
            # blaming the untouched frames after it would push healthy scenes down the retry ladder
            left = missing(out, range(s, e + 1))
            if left: tries[left[0]] = tries.get(left[0], 0) + 1
            if not frame_ok(frame_path(out, s)):
                log("first_frame_failed", frame=s, tries=tries.get(s, 0))
    finally:
        lock.release(); guard.unlink(missing_ok=True)
    miss = missing(out, frames)
    log("summary", done=len(frames) - len(miss), total=len(frames), missing=miss, secs=round(time.time() - t0, 1))
    sys.exit(0 if not miss else 1)


if __name__ == "__main__":
    main()
