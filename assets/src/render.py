"""Renders the README images from these HTML files. Stills: python render.py; GIF frames are in gif.py."""
import pathlib, sys
from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).parent
OUT = HERE.parent
SIZES = {"hero": (1280, 640), "fig1": (1280, 560), "fig2": (1280, 560), "fig3": (1280, 460)}

def shoot(page, name, w, h, scale_out):
    page.set_viewport_size({"width": w, "height": h})
    page.goto((HERE / f"{name}.html").as_uri())
    page.wait_for_load_state("networkidle")
    page.evaluate("document.fonts.ready")
    page.screenshot(path=str(scale_out / f"{name}.png"), clip={"x": 0, "y": 0, "width": w, "height": h})

if __name__ == "__main__":
    names = sys.argv[1:] or list(SIZES)
    with sync_playwright() as p:
        b = p.chromium.launch()
        page = b.new_page(device_scale_factor=2)
        for n in names:
            shoot(page, n, *SIZES[n], OUT)
            print("wrote", OUT / f"{n}.png")
        b.close()
