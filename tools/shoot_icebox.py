#!/usr/bin/env python3
"""아이스박스 경로 빠른 화면 확인 (390x844)"""
import functools, http.server, pathlib, socketserver, threading, time
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8903
BASE = f"http://127.0.0.1:{PORT}/packing-practice.html"

class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(("127.0.0.1", PORT), functools.partial(Q, directory=str(ROOT)))
threading.Thread(target=httpd.serve_forever, daemon=True).start()

def tap(pg, txt, w=1.2):
    pg.click(f'.card button:has-text("{txt}")')
    time.sleep(w)

def run(page, cross=True, prefix=""):
    page.goto(BASE, wait_until="networkidle"); time.sleep(0.8)
    tap(page, "쿠키 세트 포장하기", 1.4)
    tap(page, "아이스박스", 1.6)
    page.screenshot(path=f"{prefix}ice-empty.png")
    tap(page, "종이완충재 깔기", 1.8)
    tap(page, "에어캡 감싸기", 1.9)
    tap(page, "아이스팩 넣기", 1.7)
    page.screenshot(path=f"{prefix}ice-open.png")
    tap(page, "안내 엽서 넣기", 3.0)
    page.screenshot(path=f"{prefix}ice-step6.png")
    tap(page, "네 면 꼼꼼히" if cross else "옆면에 일자로", 1.8)
    page.screenshot(path=f"{prefix}ice-sealed.png")
    tap(page, "고객이 직접 열어볼게요", 2.2)
    page.screenshot(path=f"{prefix}ice-open1.png")
    time.sleep(1.3); page.screenshot(path=f"{prefix}ice-open2.png")
    time.sleep(1.6); page.screenshot(path=f"{prefix}ice-open3.png")
    time.sleep(2.6); page.screenshot(path=f"{prefix}ice-done.png")

with sync_playwright() as p:
    b = p.chromium.launch()
    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    page = ctx.new_page()
    page.on("pageerror", lambda e: print("PAGEERROR:", e))
    page.on("console", lambda m: print("CONSOLE:", m.type, m.text) if m.type == "error" else None)
    run(page, True, "")
    time.sleep(0.4)
    run(page, False, "line-")
    ctx.close(); b.close()
httpd.shutdown()
