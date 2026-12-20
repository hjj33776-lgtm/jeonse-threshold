#!/usr/bin/env python3
"""로컬 서버 + 스크린샷 (전세문턱).  python3 shots.py [widths...]"""
import functools, http.server, os, pathlib, socketserver, sys, threading

os.environ.setdefault("PLAYWRIGHT_BROWSERS_PATH", "/workspace/.pw-browsers")
os.environ.setdefault("LD_LIBRARY_PATH", "/workspace/.libs/root/usr/lib/x86_64-linux-gnu")
os.environ.setdefault("TMPDIR", "/workspace/tmp/pw")
os.environ.setdefault("FONTCONFIG_FILE", "/workspace/work/venture/fonts.conf")
from playwright.sync_api import sync_playwright  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent
SHOTS = ROOT / "screenshots"
PORT = 8967


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass


class Server(socketserver.TCPServer):
    allow_reuse_address = True


def serve():
    httpd = Server(("127.0.0.1", PORT), functools.partial(Quiet, directory=str(ROOT)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    return httpd


def main():
    widths = [int(w) for w in sys.argv[1:]] or [320, 360, 390, 412, 768, 1280, 1440]
    SHOTS.mkdir(exist_ok=True)
    httpd = serve()
    with sync_playwright() as p:
        b = p.chromium.launch(args=["--force-color-profile=srgb"])
        for w in widths:
            ctx = b.new_context(viewport={"width": w, "height": 900 if w < 700 else 950},
                                device_scale_factor=1, locale="ko-KR",
                                is_mobile=w < 700, has_touch=w < 700)
            pg = ctx.new_page()
            errs = []
            pg.on("console", lambda m: errs.append(m.text) if m.type == "error" else None)
            pg.on("pageerror", lambda e: errs.append(str(e)))
            pg.goto(f"http://127.0.0.1:{PORT}/index.html", wait_until="load")
            pg.wait_for_timeout(1100)
            pg.screenshot(path=str(SHOTS / f"w{w}-top.png"))
            pg.evaluate("document.querySelector('#scan').scrollIntoView()")
            pg.wait_for_timeout(900)
            pg.screenshot(path=str(SHOTS / f"w{w}-scan.png"))
            pg.evaluate("document.querySelector('#result').scrollIntoView()")
            pg.wait_for_timeout(700)
            pg.screenshot(path=str(SHOTS / f"w{w}-result.png"))
            pg.evaluate("document.querySelector('#deadline').scrollIntoView()")
            pg.wait_for_timeout(700)
            pg.screenshot(path=str(SHOTS / f"w{w}-deadline.png"))
            pg.evaluate("document.querySelector('#changed').scrollIntoView()")
            pg.wait_for_timeout(700)
            pg.screenshot(path=str(SHOTS / f"w{w}-changed.png"))
            pg.evaluate("document.querySelector('#prepare').scrollIntoView()")
            pg.wait_for_timeout(700)
            pg.screenshot(path=str(SHOTS / f"w{w}-prep.png"))
            try:
                pg.locator("#result").screenshot(path=str(SHOTS / f"w{w}-cards.png"))
            except Exception as e:
                print("cards shot fail", e)
            sw = pg.evaluate("document.documentElement.scrollWidth")
            iw = pg.evaluate("window.innerWidth")
            print(f"{w}px scrollWidth={sw} innerWidth={iw} errors={errs[:3]}")
            ctx.close()
        b.close()
    httpd.shutdown()


if __name__ == "__main__":
    main()
