#!/usr/bin/env python3
import os, pathlib
os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.libs/root/usr/lib/x86_64-linux-gnu")
os.environ.setdefault("TMPDIR", "/workspace/tmp/pw")
os.environ.setdefault("FONTCONFIG_FILE", "/workspace/work/venture/fonts.conf")
from playwright.sync_api import sync_playwright
ROOT = pathlib.Path(__file__).resolve().parent.parent
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
    pg.goto((ROOT / "tools" / "og_jeonse.html").as_uri(), wait_until="networkidle")
    pg.wait_for_timeout(800)
    pg.screenshot(path=str(ROOT / "assets" / "og.png"))
    b.close()
print("og.png written", (ROOT / "assets" / "og.png").stat().st_size)
