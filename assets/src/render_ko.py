"""Korean twins of the README stills: runs render.py unchanged, but swaps every text node with the Korean
string from ko.json just before each screenshot and writes <name>.ko.png. Numbers and layout stay identical.
    python render_ko.py [name ...]     writes assets/<name>.ko.png
    python render_ko.py --dump         prints text that ko.json does not translate yet (writes nothing)
ko.json: {"English text": "한국어", "re:^pattern (\\d+)$": "번역 $1"}  (use "" to blank a fragment)
Needs: pip install playwright && playwright install chromium
"""
import runpy
import json
import pathlib
import re
import sys

from playwright.sync_api import sync_playwright

HERE = pathlib.Path(__file__).parent
OUT = HERE.parent
FONTS = ("@import url('https://fonts.googleapis.com/css2?family=Noto+Sans+KR:wght@400;500;700;800&display=block');"
         "@import url('https://cdn.jsdelivr.net/gh/orioncactus/pretendard@v1.3.9/dist/web/static/pretendard.min.css');"
         "body *{word-break:keep-all}")
JS = """([map, rx]) => {
  const miss = [];
  const w = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT);
  const nodes = []; while (w.nextNode()) nodes.push(w.currentNode);
  const re = rx.map(([k, v]) => [new RegExp(k), v]);
  for (const n of nodes) {
    const p = n.parentElement;
    if (!p || ['SCRIPT', 'STYLE'].includes(p.tagName)) continue;
    const m = n.nodeValue.match(/^(\\s*)([\\s\\S]*?)(\\s*)$/);
    const t = m[2].replace(/\\s+/g, ' ');
    if (!t) continue;
    let ko = map[t];
    if (ko === undefined) for (const [r, v] of re) if (r.test(t)) { ko = t.replace(r, v); break; }
    if (ko === undefined) { if (/[A-Za-z]{2,}/.test(t)) miss.push(t); continue; }
    n.nodeValue = m[1] + ko + m[3];
    const f = getComputedStyle(p).fontFamily;
    p.style.fontFamily = f + ', Pretendard, "Noto Sans KR"';
  }
  return miss;
}"""


DUMP = "--dump" in sys.argv
KO = json.loads((HERE / "ko.json").read_text(encoding="utf-8")) if (HERE / "ko.json").exists() else {}
RX = [[k[3:], v] for k, v in KO.items() if k.startswith("re:")]
PLAIN = {k: v for k, v in KO.items() if not k.startswith("re:")}

from playwright.sync_api import Page

_shot = Page.screenshot


def shot(self, *a, **kw):
    path = kw.get("path")
    self.add_style_tag(content=FONTS)
    self.wait_for_load_state("networkidle")
    miss = self.evaluate(JS, [PLAIN, RX])
    name = pathlib.Path(str(path)).stem if path else "?"
    if DUMP:
        print("##", name)
        for m in dict.fromkeys(miss):
            print(json.dumps(m, ensure_ascii=False))
        return b""
    if miss:
        print("UNTRANSLATED", name, sorted(set(miss)))
    self.evaluate("document.fonts.ready")
    self.wait_for_timeout(800)
    if path:
        kw["path"] = str(path)[:-4] + ".ko.png"
        print("wrote", kw["path"])
    return _shot(self, *a, **kw)


Page.screenshot = shot

if __name__ == "__main__":
    sys.argv = ["render.py"] + [a for a in sys.argv[1:] if not a.startswith("--")]
    runpy.run_path(str(HERE / "render.py"), run_name="__main__")
