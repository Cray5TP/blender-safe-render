"""One real headless Blender run (skipped when no Blender is found): builds the demo scene, renders 4 frames,
kills Blender once with --chaos, and checks the sequence is complete after the resume."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
BLENDER = os.environ.get("BLENDER") or shutil.which("blender")
pytestmark = pytest.mark.skipif(not BLENDER or not Path(BLENDER).exists(), reason="no Blender (set BLENDER)")


def test_real_blender_chaos_resume(tmp_path):
    env = dict(os.environ, DEMO_SAMPLES="8", DEMO_RES="160", DEMO_FRAMES="4")
    cmd = [sys.executable, str(ROOT / "safe_render.py"), "--blender", BLENDER, "--build", str(ROOT / "examples" / "demo_scene.py"),
           "--out", str(tmp_path), "--end", "4", "--chunk", "4", "--engine", "CYCLES", "--device", "CPU", "--need-mb", "0",
           "--poll", "0.25", "--chaos", "1.2"]
    r = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=300)
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    ev = [json.loads(line)["ev"] for line in (tmp_path / "safe_render.jsonl").read_text().splitlines()]
    assert "chaos_kill" in ev and ev[-1] == "summary"
    assert sorted(p.name for p in tmp_path.glob("f_*.png")) == [f"f_{i:04d}.png" for i in range(1, 5)]
