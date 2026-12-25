#!/usr/bin/env python3
"""Open a report in Chrome, go through its tabs (light, dark, phone), and fail on a script error or a page that is too wide.

    pip install playwright && playwright install chromium
    python3 dev/check_page.py [report.html] [folder for the pictures]        default: docs/demo_report.html, no pictures"""
import os
import pathlib
import sys

from playwright.sync_api import sync_playwright

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
page = sys.argv[1] if len(sys.argv) > 1 else os.path.join(ROOT, "docs", "demo_report.html")
shots = sys.argv[2] if len(sys.argv) > 2 else None
bad = []
with sync_playwright() as p:
    b = p.chromium.launch(executable_path=os.environ.get("CHROME") or None, args=["--no-sandbox"])
    for name, w, h, scheme in (("light", 1360, 860, "light"), ("dark", 1360, 860, "dark"), ("phone", 390, 844, "light")):
        pg = b.new_page(viewport={"width": w, "height": h}, color_scheme=scheme)
        pg.on("pageerror", lambda e, name=name: bad.append("%s: %s" % (name, e)))
        pg.goto(pathlib.Path(page).resolve().as_uri())
        tabs = pg.eval_on_selector_all("[role=tab]", "l => l.map(x => x.id)")
        if not tabs:
            bad.append(name + ": no tab found")
        for t in tabs:
            pg.click("#" + t)
            pg.wait_for_timeout(120)
            if pg.evaluate("document.documentElement.scrollWidth > innerWidth"):
                bad.append("%s: %s is wider than the screen" % (name, t))
            if shots:
                os.makedirs(shots, exist_ok=True)
                pg.screenshot(path=os.path.join(shots, "%s_%s.png" % (name, t)), full_page=True)
        print(name, len(tabs), "tabs")
    b.close()
print("\n".join(bad) or "no error")
sys.exit(1 if bad else 0)
