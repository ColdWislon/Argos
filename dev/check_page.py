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
        # Serve the local bytes in memory, including reloads of links to individual simulations.
        url = "http://localhost/index.html"
        pg.route(url, lambda route: route.fulfill(path=pathlib.Path(page).resolve(), content_type="text/html"))
        pg.add_init_script("navigator.clipboard.writeText = async text => { window.copiedCommand = text }")
        pg.goto(url)
        tabs = pg.eval_on_selector_all("[role=tab]", "l => l.map(x => x.id)")
        if not tabs:
            bad.append(name + ": no tab found")
        proofs = pg.locator("#proof details")
        pending = proofs.count() - pg.locator('#proof details[data-state="ok"]').count()
        pg.locator("#proof button").last.click()
        if pg.locator("#proof details:visible").count() != pending or pg.locator('#proof [data-state="ok"]:visible').count():
            bad.append(name + ": sign-off filter returned the wrong proofs")
        pg.locator("#proof button").first.click()
        owner = pg.get_by_role("combobox", name="Filter actions by owner")
        if owner.count():
            for value in owner.locator("option").evaluate_all("options => options.slice(1).map(o=>o.value)"):
                owner.select_option(value)
                if pg.locator(".owner:visible").evaluate_all("rows=>rows.map(r=>r.dataset.owner)") != [value]:
                    bad.append(name + ": action filter " + value)
            owner.select_option("")
        if pg.locator(".measurement").count():
            pg.locator('.metrics a[href="#inconclusive"]').click()
            pg.locator("#inconclusive").wait_for(state="visible")
            first = pg.locator(".measurement").first
            first.locator("button").click()
            if pg.evaluate("window.copiedCommand") != first.locator("code").text_content():
                bad.append(name + ": copied a different retry command")
            first.locator("a").click()
            pg.locator(".picked a[href='#inconclusive']").wait_for(state="visible")
            pg.click("#t-result")
        if pg.locator("#versions").count():
            snapshots = pg.locator("#versions select")
            snapshots.select_option(index=0)
            if pg.locator("#versions tbody tr").count() < 5:
                bad.append(name + ": incomplete comparison")
        if pg.locator("#coverage").count():
            pg.click("#t-timing")
            pg.locator("#coverage").wait_for(state="visible")
        if pg.locator("#triples").count():
            pg.click("#t-timing")
            pg.locator("#triples select").select_option("all")
            search = pg.locator("#triples input")
            search.fill("no-such-event-in-the-report")
            if pg.locator("#triples tbody tr").count():
                bad.append(name + ": triple search failed")
            search.fill("")
            pg.locator("#triples select").select_option("open")
            link = pg.locator("#triples tbody a").first
            if link.count():
                link.click()
                pg.locator(".picked a[href='#triples']").wait_for(state="visible")
        if pg.locator("#spec-audit").count():
            pg.click("#t-quality")
            pg.locator("#spec-audit").wait_for(state="visible")
            findings = pg.locator(".findings article")
            if findings.count():
                total = findings.count()
                chooser = pg.get_by_role("combobox", name="Filter specification findings")
                chooser.select_option(label="Open")
                pending = findings.count()
                chooser.select_option(label="Resolved")
                if pending + findings.count() != total or findings.locator("blockquote").count() < findings.count():
                    bad.append(name + ": inconsistent audit filters or missing citations")
                chooser.select_option(label="All")
                source = findings.locator('a[href^="#u-"]').first
                if source.count():
                    source.click()
                    pg.locator("#spec").wait_for(state="visible")
                    if not pg.evaluate("!!document.getElementById(decodeURIComponent(location.hash.slice(1)))"):
                        bad.append(name + ": citation did not open the correct source")
        if pg.locator("#monitor").count():
            pg.click("#t-tests")
            pg.locator("#monitor").wait_for(state="visible")
        for t in tabs:
            pg.click("#" + t)
            pg.wait_for_timeout(120)
            if pg.evaluate("document.documentElement.scrollWidth > innerWidth"):
                bad.append("%s: %s is wider than the screen" % (name, t))
            if shots:
                os.makedirs(shots, exist_ok=True)
                pg.screenshot(path=os.path.join(shots, "%s_%s.png" % (name, t)), full_page=True)
        runs = pg.locator(".runs button")
        if runs.count():
            pg.click("#t-tests")
            search = pg.get_by_role("searchbox", name="Search simulations")
            total = runs.count()
            search.fill("no-such-simulation-in-the-report")
            if runs.count() or pg.locator(".run-detail").is_visible():
                bad.append(name + ": unmatched simulation filter")
            pg.click(".run-browser .btn")
            if runs.count() != total:
                bad.append(name + ": resetting the filter lost simulations")
            runs.last.click()
            command = pg.locator(".run-detail .cmd code").text_content()
            if pg.evaluate("window.copiedCommand") != command:
                bad.append(name + ": copied a different simulation command")
            pg.reload()
            if not pg.locator(".run-detail").is_visible() or pg.locator(".run-detail .cmd code").text_content() != command:
                bad.append(name + ": the link opened a different simulation")
        print(name, len(tabs), "tabs")
    b.close()
print("\n".join(bad) or "no error")
sys.exit(1 if bad else 0)
