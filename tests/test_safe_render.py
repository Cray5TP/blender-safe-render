"""Offline tests: chunk planning, resume detection, watchdog logic (mocked), config parsing, lock file."""
import struct
import sys
import zlib
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import safe_render as sr  # noqa: E402


def png(path, value=128, size=4):
    """Write a tiny valid grayscale PNG (no Pillow needed)."""
    def chunk(t, d): return struct.pack(">I", len(d)) + t + d + struct.pack(">I", zlib.crc32(t + d))
    raw = b"".join(b"\x00" + bytes([value]) * size for _ in range(size))
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 0, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw)) + chunk(b"IEND", b""))


# --- chunk planning -------------------------------------------------------------------------
def test_plan_chunk_starts_at_first_missing_and_respects_end():
    assert sr.plan_chunk([1, 2, 3], 30, 100) == (1, 30)
    assert sr.plan_chunk([41, 55], 30, 100) == (41, 70)
    assert sr.plan_chunk([95], 30, 100) == (95, 100)
    assert sr.plan_chunk([7], 1, 100) == (7, 7)


def test_ladder_and_profile_steps():
    assert sr.make_ladder("CYCLES") == ["normal", "lowmem", "cpu"]
    assert sr.make_ladder("cycles") == ["normal", "lowmem", "cpu"]
    assert sr.make_ladder(None) == ["normal", "lowmem"]
    lad = sr.make_ladder("CYCLES")
    assert [sr.profile_for({5: n}, 5, 3, lad) for n in (0, 2, 3, 5, 6, 99)] == ["normal", "normal", "lowmem", "lowmem", "cpu", "cpu"]
    assert sr.profile_for({}, 5, 3, lad) == "normal"


# --- resume detection -----------------------------------------------------------------------
def test_resume_detects_existing_good_frames(tmp_path):
    for i in (1, 2, 4):
        png(sr.frame_path(tmp_path, i))
    assert sr.missing(tmp_path, range(1, 6)) == [3, 5]


def test_crash_leftovers_are_removed(tmp_path):
    png(sr.frame_path(tmp_path, 1))
    sr.frame_path(tmp_path, 2).write_bytes(b"")                            # 0-byte placeholder
    good = sr.frame_path(tmp_path, 3); png(good); good.write_bytes(good.read_bytes()[:-20])   # truncated PNG
    bad = sr.clean_bad(tmp_path, range(1, 4))
    assert bad == [2, 3]
    assert not sr.frame_path(tmp_path, 2).exists() and not sr.frame_path(tmp_path, 3).exists()
    assert sr.frame_path(tmp_path, 1).exists() and sr.missing(tmp_path, range(1, 4)) == [2, 3]


def test_all_black_frame_counts_as_failed(tmp_path):
    pytest.importorskip("PIL")
    png(sr.frame_path(tmp_path, 1), value=0)
    png(sr.frame_path(tmp_path, 2), value=200)
    assert sr.missing(tmp_path, [1, 2]) == [1]


# --- watchdog logic (pure) ------------------------------------------------------------------
def test_kill_reason():
    assert sr.kill_reason(now=100, t0=0, last_change=95, chaos_s=0, stall_s=600) is None
    assert sr.kill_reason(now=700, t0=0, last_change=50, chaos_s=0, stall_s=600) == "stall"
    assert sr.kill_reason(now=30, t0=0, last_change=29, chaos_s=25, stall_s=600) == "chaos"
    assert sr.kill_reason(now=20, t0=0, last_change=19, chaos_s=25, stall_s=600) is None


def test_chaos_plan():
    assert sr.chaos_plan(0, 3, None) == []
    assert sr.chaos_plan(25, 2, None) == [25, 25]
    p = sr.chaos_plan(20, 5, seed=3)
    assert p == sr.chaos_plan(20, 5, seed=3) and len(p) == 5 and all(5 <= x <= 20 for x in p)


# --- watchdog with a mocked Blender process and clock ---------------------------------------
class FakeClock:
    def __init__(self): self.t = 1000.0
    def time(self): return self.t
    def sleep(self, s): self.t += s


class FakeProc:
    """Blender that hangs forever (never renders a frame) until killed."""
    returncode = None
    def __init__(self): self.killed = False
    def poll(self): return -9 if self.killed else None
    def kill(self): self.killed = True; self.returncode = -9
    def wait(self): return self.returncode


def run_mocked(monkeypatch, tmp_path, stall, chaos):
    clock = FakeClock()
    monkeypatch.setattr(sr, "time", clock)
    monkeypatch.setattr(sr.subprocess, "Popen", lambda *a, **k: FakeProc())
    monkeypatch.setattr(sr, "vram", lambda: (None, None))
    args = sr.build_parser().parse_args(["--blender", "x", "--out", str(tmp_path), "--end", "3", "--stall", str(stall), "--poll", "2"])
    events = []
    sr.run_chunk(args, "scene.blend", tmp_path, 1, 3, "normal", lambda ev, **kw: events.append((ev, kw)), chaos)
    return clock, events


def test_stalled_blender_is_killed_after_stall_seconds(monkeypatch, tmp_path):
    clock, events = run_mocked(monkeypatch, tmp_path, stall=60, chaos=[])
    names = [e[0] for e in events]
    assert names == ["stall_kill", "chunk_end"]
    assert 60 < events[0][1]["idle_s"] <= 64 and clock.t - 1000 <= 64


def test_progress_resets_the_stall_timer(monkeypatch, tmp_path):
    clock = FakeClock()
    monkeypatch.setattr(sr, "time", clock)
    monkeypatch.setattr(sr, "vram", lambda: (None, None))
    proc = FakeProc()
    monkeypatch.setattr(sr.subprocess, "Popen", lambda *a, **k: proc)
    real_sleep = clock.sleep
    def sleep(s):                      # a frame appears every 40 s: 40 < stall 60, so never killed until it stops
        real_sleep(s)
        n = int((clock.t - 1000) // 40)
        if n <= 3:
            for i in range(1, n + 1): png(sr.frame_path(tmp_path, i))
    clock.sleep = sleep
    args = sr.build_parser().parse_args(["--blender", "x", "--out", str(tmp_path), "--end", "3", "--stall", "60", "--poll", "2"])
    events = []
    sr.run_chunk(args, "scene.blend", tmp_path, 1, 3, "normal", lambda ev, **kw: events.append(ev), [])
    assert events == ["stall_kill", "chunk_end"]
    assert clock.t - 1000 > 120    # last frame at 120 s, killed ~60 s after that, not at the first 60 s


def test_chaos_kill_is_consumed(monkeypatch, tmp_path):
    chaos = [5, 5]
    _, events = run_mocked(monkeypatch, tmp_path, stall=600, chaos=chaos)
    assert [e[0] for e in events] == ["chaos_kill", "chunk_end"] and chaos == [5]


# --- config parsing -------------------------------------------------------------------------
def test_defaults_have_no_machine_specific_values(monkeypatch):
    monkeypatch.delenv("BLENDER", raising=False)
    a = sr.build_parser().parse_args(["--out", "o", "--end", "10"])
    assert a.blender is None and a.lock is None and a.avoid_process == []
    assert (a.start, a.chunk, a.stall, a.need_mb, a.max_tries, a.device) == (1, 30, 600, 2500, 3, "OPTIX")


def test_blender_from_env_and_flag_wins(monkeypatch):
    monkeypatch.setenv("BLENDER", "/env/blender")
    assert sr.build_parser().parse_args(["--out", "o", "--end", "1"]).blender == "/env/blender"
    assert sr.build_parser().parse_args(["--blender", "/flag/blender", "--out", "o", "--end", "1"]).blender == "/flag/blender"


def test_repeatable_avoid_process_and_lock():
    a = sr.build_parser().parse_args(["--out", "o", "--end", "1", "--avoid-process", "a.exe", "--avoid-process", "b", "--lock", "x.lock"])
    assert a.avoid_process == ["a.exe", "b"] and a.lock == "x.lock"


def test_missing_blender_is_a_clear_error(monkeypatch, tmp_path, capsys):
    monkeypatch.delenv("BLENDER", raising=False)
    with pytest.raises(SystemExit) as e:
        sr.main(["--out", str(tmp_path), "--blend", "x.blend", "--end", "3"])
    assert e.value.code == 2 and "Blender not found" in capsys.readouterr().err


def test_needs_exactly_one_of_blend_or_build(tmp_path, capsys):
    with pytest.raises(SystemExit):
        sr.main(["--blender", sys.executable, "--out", str(tmp_path), "--end", "3"])
    assert "exactly one" in capsys.readouterr().err


def test_process_running_empty_list_is_free():
    assert sr.process_running([]) is None


# --- lock file ------------------------------------------------------------------------------
def test_lock_off_by_default_and_roundtrip(tmp_path):
    sr.Lock("a").acquire(lambda *a, **k: None)                   # no path: no-op, no file anywhere
    lk = sr.Lock("a", tmp_path / "gpu.lock")
    lk.acquire(lambda *a, **k: None)
    assert (tmp_path / "gpu.lock").read_text().startswith("a ")
    lk.release()
    assert not (tmp_path / "gpu.lock").exists()
