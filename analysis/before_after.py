"""Before/after for safe_render.py: a plain `blender -a` render that dies half way vs safe_render.py with 2 forced kills.

  python analysis/before_after.py --blender /path/to/blender      (24 frames, 240 px, CPU, about a minute)
"""
import os
import subprocess
import sys
import tempfile
import time
import textwrap
from pathlib import Path

import matplotlib
from PIL import Image, ImageDraw, ImageFont

KO = "--ko" in sys.argv  # Korean twin (reuses the English panels, no Blender re-run): python analysis/before_after.py --ko
W, PAD, PH = 1600, 40, 620  # canvas width, padding, panel image height
BG, PANEL, FG, DIM = (24, 24, 27), (39, 39, 42), (244, 244, 245), (161, 161, 170)


def _font(size, bold=False):
    if KO:  # Noto Sans KR 가변 글꼴(기본이 Thin이라 굵기 지정), 없으면 아래 폴백
        try:
            f = ImageFont.truetype("C:/Windows/Fonts/NotoSansKR-VF.ttf", size)
            f.set_variation_by_name("Bold" if bold else "Regular")
            return f
        except OSError:
            pass
    if KO:  # Hangul-capable system font (Windows: Malgun Gothic)
        for n in ("malgunbd.ttf" if bold else "malgun.ttf", "NanumGothic.ttf", "NotoSansCJK-Regular.ttc"):
            try:
                return ImageFont.truetype(n, size)
            except OSError:
                pass
    name = "DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"
    return ImageFont.truetype(str(Path(matplotlib.get_data_path()) / "fonts" / "ttf" / name), size)


def grid(imgs, cols=2, w=380, h=300):
    """Tile images into a grid of cells (each fitted into w x h on white)."""
    rows = -(-len(imgs) // cols)
    g = Image.new("RGB", (cols * w, rows * h), "white")
    for i, im in enumerate(imgs):
        im = im.convert("RGB")
        im.thumbnail((w - 8, h - 8))
        g.paste(im, ((i % cols) * w + (w - im.width) // 2, (i // cols) * h + (h - im.height) // 2))
    return g


def compose(before, after, cap_before, cap_after, out):
    """Two labelled panels on a dark background, a short caption under each."""
    pw = (W - 3 * PAD) // 2
    ims = []
    for im in (before, after):
        im = im.convert("RGB")
        im.thumbnail((pw - 24, PH - 24))
        ims.append(im)
    ph = max(im.height for im in ims) + 24
    canvas = Image.new("RGB", (W, PAD + 70 + ph + 120), BG)
    d = ImageDraw.Draw(canvas)
    for k, (im, label, cap, col) in enumerate(zip(ims, (("이전", "이후") if KO else ("Before", "After")), (cap_before, cap_after),
                                                  ((239, 120, 70), (52, 211, 153)))):
        x = PAD + k * (pw + PAD)
        d.text((x, PAD), label, font=_font(34, True), fill=col)
        d.rounded_rectangle((x, PAD + 70, x + pw, PAD + 70 + ph), 12, fill=PANEL)
        canvas.paste(im, (x + (pw - im.width) // 2, PAD + 70 + (ph - im.height) // 2))
        d.multiline_text((x, PAD + 70 + ph + 18), "\n".join(textwrap.wrap(cap, 44 if KO else 62)), font=_font(19), fill=DIM, spacing=6)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out)

ROOT = Path(__file__).resolve().parents[1]
N, COLS, CELL = 24, 6, (120, 68)


def strip(folder):
    """Tile the frames; a missing frame is an empty red-outlined cell."""
    rows = -(-N // COLS)
    g = Image.new("RGB", (COLS * CELL[0], rows * CELL[1]), (24, 24, 27))
    d = ImageDraw.Draw(g)
    for i in range(N):
        x, y = (i % COLS) * CELL[0], (i // COLS) * CELL[1]
        f = Path(folder) / f"f_{i + 1:04d}.png"
        try:
            im = Image.open(f).convert("RGB").resize((CELL[0] - 6, CELL[1] - 6))
            g.paste(im, (x + 3, y + 3))
        except Exception:  # missing or truncated file
            d.rectangle((x + 3, y + 3, x + CELL[0] - 4, y + CELL[1] - 4), outline=(220, 60, 60), width=2)
            d.text((x + 28, y + 25), "missing", font=_font(13), fill=(220, 60, 60))
    return g


def count(folder):
    n = 0
    for i in range(N):
        f = Path(folder) / f"f_{i + 1:04d}.png"
        try:
            Image.open(f).load()
            n += 1
        except Exception:
            pass
    return n


def main_ko():
    """Same panels as the English image (cropped out of it), 'missing' cells and captions in Korean."""
    en = Image.open(ROOT / "assets" / "before-after.png").convert("RGB")
    pw, ph = (W - 3 * PAD) // 2, en.height - PAD - 70 - 120
    panels = [en.crop((PAD + k * (pw + PAD), PAD + 70, PAD + k * (pw + PAD) + pw, PAD + 70 + ph)) for k in (0, 1)]
    sc = (pw - 24) / (COLS * CELL[0])  # the tiled strip was shrunk to fit the panel
    ox, oy = (pw - round(COLS * CELL[0] * sc)) // 2, (ph - round(4 * CELL[1] * sc)) // 2
    d = ImageDraw.Draw(panels[0])
    present = 0
    for i in range(N):
        x, y = ox + (i % COLS) * CELL[0] * sc, oy + (i // COLS) * CELL[1] * sc
        band = panels[0].crop((round(x + 10 * sc), round(y + 8 * sc), round(x + 110 * sc), round(y + 18 * sc))).convert("L")
        if sum(band.getdata()) / (band.width * band.height) < 40:  # empty dark cell = missing frame
            d.rectangle((x + 22 * sc, y + 20 * sc, x + 100 * sc, y + 44 * sc), fill=(24, 24, 27))
            d.text((x + 46 * sc, y + 25 * sc), "없음", font=_font(13), fill=(220, 60, 60))
        else:
            present += 1
    canvas = Image.new("RGB", (W, en.height), BG)
    d = ImageDraw.Draw(canvas)
    caps = (f"일반 blender -a를 한 번 죽였어요: {N}프레임 중 {present}프레임만 남고, 나머지는 직접 찾아서 다시 돌려야 해요",
            f"safe_render.py로 렌더 도중 2번 강제 종료했어요: {N}프레임 중 {N}프레임, 같은 장면이에요")
    for k, (im, label, cap, col) in enumerate(zip(panels, ("이전", "이후"), caps, ((239, 120, 70), (52, 211, 153)))):
        x = PAD + k * (pw + PAD)
        d.text((x, PAD), label, font=_font(34, True), fill=col)
        canvas.paste(im, (x, PAD + 70))
        d.multiline_text((x, PAD + 70 + ph + 18), "\n".join(textwrap.wrap(cap, 44)), font=_font(19), fill=DIM, spacing=6)
    canvas.save(ROOT / "assets" / "before-after.ko.png")


def main():
    if KO:
        return main_ko()
    a = sys.argv[1:]
    exe = a[a.index("--blender") + 1] if "--blender" in a else os.environ.get("BLENDER", "blender")
    env = dict(os.environ, DEMO_SAMPLES="8", DEMO_RES="240", DEMO_FRAMES=str(N))
    tmp = Path(tempfile.mkdtemp())
    after = tmp / "after"
    subprocess.run([sys.executable, str(ROOT / "safe_render.py"), "--blender", exe, "--build", str(ROOT / "examples" / "demo_scene.py"),
                    "--out", str(after), "--end", str(N), "--chunk", "6", "--engine", "CYCLES", "--device", "CPU", "--need-mb", "0",
                    "--chaos", "3", "--chaos-kills", "2", "--chaos-seed", "1"], check=True, env=env)
    before = tmp / "before"
    before.mkdir()
    # plain render of the same scene, killed once about 40% in (a driver reset, an OOM, a hung process)
    p = subprocess.Popen([exe, "-b", str(after / "checkpoint.blend"), "-E", "CYCLES", "-o", str(before / "f_####"), "-F", "PNG",
                          "-s", "1", "-e", str(N), "-a"], stdout=subprocess.DEVNULL, env=env)
    while p.poll() is None and len(list(before.glob("f_*.png"))) < int(N * 0.4):
        time.sleep(0.2)
    p.kill()
    p.wait()
    time.sleep(1)
    compose(strip(before), strip(after),
            f"Plain blender -a, killed once: {count(before)} of {N} frames, the rest has to be found and re-run by hand",
            f"safe_render.py with 2 kills forced mid-render: {count(after)} of {N} frames, same scene",
            ROOT / "assets" / "before-after.png")


if __name__ == "__main__":
    main()
