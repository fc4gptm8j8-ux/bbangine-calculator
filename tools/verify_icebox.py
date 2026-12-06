#!/usr/bin/env python3
"""아이스박스 경로 수정 검증 + 프리뷰 (390x844)
- 아이스박스: 날개 없음 / 스티로폼 본체 / 뚜껑 덮임 / 옆면 이음새 테이프 / 거꾸로 언박싱
- 종이박스: 기존 경로 그대로(날개 접기 + 가로·십자 테이프 + 날개 펼치기)
"""
import functools, http.server, pathlib, socketserver, sys, threading, time
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8897
BASE = f"http://127.0.0.1:{PORT}/packing-practice.html"

class Q(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a): pass

socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(("127.0.0.1", PORT), functools.partial(Q, directory=str(ROOT)))
threading.Thread(target=httpd.serve_forever, daemon=True).start()

errs, ext, bad = [], [], []

def chk(c, label, detail=""):
    print(("  OK  " if c else "  NG  ") + label + (f" — {detail}" if detail else ""))
    if not c: bad.append(label)

def wait_card(pg, txt, timeout=16):
    end = time.time() + timeout
    while time.time() < end:
        try:
            cls = pg.get_attribute("#card", "class") or ""
            body = pg.inner_text("#card")
        except Exception:
            cls, body = "", ""
        if txt in body and "is-in" in cls:
            time.sleep(0.45); return True
        time.sleep(0.1)
    return False

def pick(pg, txt, next_txt):
    pg.click(f'.card button:has-text("{txt}")')
    ok = wait_card(pg, next_txt)
    if not ok: chk(False, f"'{txt}' → '{next_txt}' 화면 전환")
    return ok

def hide_card(pg):
    pg.evaluate("document.getElementById('card').style.visibility='hidden'")

def show_card(pg):
    pg.evaluate("document.getElementById('card').style.visibility=''")

with sync_playwright() as p:
    b = p.chromium.launch()

    # ---------- 반응형 폭 ----------
    for w in (320, 360, 390, 430):
        ctx = b.new_context(viewport={"width": w, "height": 844})
        pg = ctx.new_page(); pg.goto(BASE, wait_until="networkidle"); time.sleep(0.4)
        sw = pg.evaluate("document.documentElement.scrollWidth")
        chk(sw <= w + 1, f"{w}px 가로 넘침 없음", f"scrollWidth={sw}")
        ctx.close()

    ctx = b.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2)
    page = ctx.new_page()
    page.on("pageerror", lambda e: errs.append("pageerror: " + str(e)))
    page.on("console", lambda m: errs.append("console: " + m.text) if m.type == "error" else None)
    page.on("request", lambda r: ext.append(r.url) if not r.url.startswith("http://127.0.0.1") else None)
    page.goto(BASE, wait_until="networkidle"); time.sleep(0.8)

    # ================= 아이스박스 =================
    pick(page, "쿠키 세트 포장하기", "어떤 박스에 담을까요")
    pick(page, "아이스박스", "바닥에 완충재를 깔까요")

    vis = page.evaluate("""(() => {
      const cs = id => getComputedStyle(document.getElementById(id)).display;
      return {flaps:cs('flaps'), lidT:cs('lidT'), lidL:cs('lidL'), paperRim:cs('paperRim'),
              tapeH:cs('tapeH'), body:cs('iceBodyG'), rim:cs('iceRimG'), lid:cs('iceLidG'),
              box:document.getElementById('boxG').getAttribute('data-box')};
    })()""")
    chk(vis["box"] == "ice", "data-box=ice", vis["box"])
    chk(vis["flaps"] == "none" and vis["lidT"] == "none" and vis["lidL"] == "none" and vis["paperRim"] == "none",
        "아이스박스에서 종이 날개·종이 테두리 숨김", str(vis))
    chk(vis["tapeH"] == "none", "종이 테이프 숨김")
    chk(vis["body"] != "none" and vis["rim"] != "none", "스티로폼 본체·테두리 표시", str(vis))
    chk(vis["lid"] != "none", "스티로폼 뚜껑 그룹 표시")

    lid_off = page.evaluate("getComputedStyle(document.getElementById('iceLidG')).opacity")
    chk(float(lid_off) < 0.05, "1~5단계: 뚜껑은 열린 상태(투명)", f"opacity={lid_off}")

    hide_card(page)
    page.screenshot(path="packing-preview-icebox-empty.png")
    show_card(page)

    pick(page, "종이완충재 깔기", "쿠키 세트를 감쌀까요")
    pick(page, "에어캡 감싸기", "아이스팩을 넣을까요")
    pick(page, "아이스팩 넣기", "안내 엽서를 넣을까요")
    page.wait_for_timeout(300)
    hide_card(page)
    page.screenshot(path="packing-preview-icebox-open.png")
    show_card(page)

    # 쿠키·내용물이 아이스박스 안쪽(88~312 / 306~518)에 들어가는지
    geo = page.evaluate("""(() => {
      const svg = document.getElementById('svg');
      const pt = (x,y) => { const m = svg.getScreenCTM(); return [x*m.a+m.e, y*m.d+m.f]; };
      const r = id => document.getElementById(id).getBoundingClientRect();
      const f = b => [Math.round(b.left), Math.round(b.top), Math.round(b.right), Math.round(b.bottom)];
      return {cookie:f(r('cookieG')), air:f(r('wrapAir')), cav:[...pt(88,306), ...pt(312,518)].map(Math.round)};
    })()""")
    chk(geo["cookie"][0] >= geo["cav"][0]-1 and geo["cookie"][2] <= geo["cav"][2]+1,
        "쿠키 세트가 아이스박스 안쪽 폭 안에 들어감", f"{geo['cookie']} / {geo['cav']}")

    # 6단계: 뚜껑이 덮이고 옆면 테이프 선택지
    page.click('.card button:has-text("안내 엽서 넣기")')
    chk(wait_card(page, "테이프는 어떻게"), "6단계 테이프 카드")
    txt6 = page.inner_text(".card")
    chk("스티로폼 뚜껑" in txt6, "6단계 문구가 아이스박스용", txt6.replace("\n", " | ")[:90])
    chk("옆면에 일자로" in txt6 and "네 면" in txt6, "옆면 기준 선택지 라벨", "")
    time.sleep(0.5)
    lid_on = page.evaluate("getComputedStyle(document.getElementById('iceLidG')).opacity")
    chk(float(lid_on) > 0.95, "뚜껑이 본체 위로 내려와 덮임", f"opacity={lid_on}")

    page.click('.card button:has-text("네 면 꼼꼼히")')
    chk(wait_card(page, "포장이 끝났어요"), "포장 완료 카드")
    time.sleep(0.6)
    ring = page.evaluate("getComputedStyle(document.getElementById('iceTapeRing')).opacity")
    chk(float(ring) > 0.95, "네 면 테두리 이음새에 테이프 둘러짐", f"opacity={ring}")
    hide_card(page)
    page.screenshot(path="packing-preview-icebox-sealed.png")
    show_card(page)
    page.screenshot(path="v7-ice-sealed-ui.png")

    # 거꾸로 언박싱 순서
    page.click('.card button:has-text("고객이 직접 열어볼게요")')
    time.sleep(0.5)
    chip = page.evaluate("document.getElementById('chipTxt').textContent")
    chk("옆면 테이프를 뜯" in chip, "언박싱 1단계: 옆면 테이프 뜯기", chip)
    time.sleep(1.2)
    chip2 = page.evaluate("document.getElementById('chipTxt').textContent")
    chk("스티로폼 뚜껑을 들어" in chip2, "언박싱 2단계: 스티로폼 뚜껑 들어 열기", chip2)
    page.screenshot(path="v7-ice-unbox1.png")
    time.sleep(1.6)
    chk(float(page.evaluate("getComputedStyle(document.getElementById('postcard')).opacity")) < 0.2,
        "언박싱 3단계: 안내 엽서 꺼냄")
    page.screenshot(path="v7-ice-unbox2.png")
    time.sleep(1.8)
    chk(float(page.evaluate("getComputedStyle(document.getElementById('icePack')).opacity")) < 0.05,
        "언박싱 4단계: 아이스팩 꺼냄")
    page.wait_for_selector(".card.c-sum", timeout=20000)
    time.sleep(1.0)
    res = page.evaluate("""(() => {
      const g = id => getComputedStyle(document.getElementById(id));
      return {air:g('wrapAir').opacity, cookie:g('cookieG').opacity, bubble:g('doneBubble').opacity};
    })()""")
    chk(float(res["air"]) < 0.05, "언박싱 5단계: 완충재 벗김", f"opacity={res['air']}")
    chk(float(res["bubble"]) > 0.95, "6단계: '하나도 안 깨졌어요!' 완료 화면", f"opacity={res['bubble']}")
    txt = page.inner_text(".card.c-sum")
    chk("아이스박스" in txt and "네 면 빙 둘러" in txt, "요약에 아이스박스·네 면 테이프 표시", txt.replace("\n", " | "))
    page.screenshot(path="v7-ice-done.png")

    # 다시 포장 → 일자 테이프 경로
    page.click('.card button:has-text("다시 포장해보기")')
    chk(wait_card(page, "어떻게 포장할까요"), "처음 화면 복귀")
    pick(page, "쿠키 세트 포장하기", "어떤 박스에 담을까요")
    pick(page, "아이스박스", "바닥에 완충재를 깔까요")
    pick(page, "건너뛰기", "쿠키 세트를 감쌀까요")
    pick(page, "건너뛰기", "아이스팩을 넣을까요")
    pick(page, "넣지 않기", "안내 엽서를 넣을까요")
    pick(page, "건너뛰기", "테이프는 어떻게")
    page.click('.card button:has-text("옆면에 일자로")')
    chk(wait_card(page, "포장이 끝났어요"), "일자 테이프 → 포장 완료")
    time.sleep(0.6)
    st = page.evaluate("""(() => {
      const g = id => getComputedStyle(document.getElementById(id)).opacity;
      return {l:g('iceTapeL'), r:g('iceTapeR'), ring:g('iceTapeRing')};
    })()""")
    chk(float(st["l"]) > 0.95 and float(st["r"]) > 0.95 and float(st["ring"]) < 0.05,
        "일자: 좌우 옆면에만 테이프", str(st))
    hide_card(page)
    page.screenshot(path="packing-preview-icebox-sealed-line.png")
    show_card(page)
    page.click('.card button:has-text("고객이 직접 열어볼게요")')
    page.wait_for_selector(".card.c-sum", timeout=20000)
    time.sleep(0.8)
    t2 = page.inner_text(".card.c-sum")
    chk("옆면 한 줄로 붙임" in t2, "일자 테이프 요약 표시", t2.replace("\n", " | "))

    # ================= 종이박스 회귀 =================
    page.reload(wait_until="networkidle"); time.sleep(0.7)
    pick(page, "쿠키 세트 포장하기", "어떤 박스에 담을까요")
    pick(page, "종이박스", "바닥에 완충재를 깔까요")
    pv = page.evaluate("""(() => {
      const cs = id => getComputedStyle(document.getElementById(id)).display;
      return {flaps:cs('flaps'), body:cs('iceBodyG'), lid:cs('iceLidG'), tapeH:cs('tapeH')};
    })()""")
    chk(pv["flaps"] != "none" and pv["body"] == "none" and pv["lid"] == "none" and pv["tapeH"] != "none",
        "종이박스: 날개·종이 테이프 그대로, 아이스박스 요소 숨김", str(pv))
    pick(page, "건너뛰기", "쿠키 세트를 감쌀까요")
    pick(page, "건너뛰기", "아이스팩을 넣을까요")
    pick(page, "넣지 않기", "안내 엽서를 넣을까요")
    pick(page, "건너뛰기", "테이프는 어떻게")
    t6 = page.inner_text(".card")
    chk("일자로만 붙이기" in t6 and "십자(+) 붙이기" in t6, "종이박스 6단계 라벨 그대로", "")
    time.sleep(0.4)
    chk(page.evaluate("document.getElementById('boxG').classList.contains('cl2')"),
        "종이박스: 뚜껑 날개 접힘(cl1→cl2)")
    page.screenshot(path="v7-paper-step6.png")
    pick(page, "십자(+)", "포장이 끝났어요")
    time.sleep(0.5)
    tp = page.evaluate("""(() => {
      const g = id => getComputedStyle(document.getElementById(id)).opacity;
      return {h:g('tapeH'), v:g('tapeV'), ring:g('iceTapeRing')};
    })()""")
    chk(float(tp["h"]) > 0.9 and float(tp["v"]) > 0.9 and float(tp["ring"]) < 0.05,
        "종이박스: 빨간 가로·세로 테이프", str(tp))
    page.screenshot(path="v7-paper-sealed.png")
    page.click('.card button:has-text("고객이 직접 열어볼게요")')
    time.sleep(4.5)
    chk(page.evaluate("document.getElementById('boxG').classList.contains('cl2')") is False,
        "종이박스 언박싱: 날개 펼쳐짐")
    page.wait_for_selector(".card.c-sum", timeout=20000)
    time.sleep(0.8)
    t3 = page.inner_text(".card.c-sum")
    chk("종이박스" in t3 and "십자(+)로 붙임" in t3, "종이박스 요약", t3.replace("\n", " | ")[:90])

    chk(not ext, "외부 요청 0건", str(ext[:3]))
    chk(not errs, "콘솔/페이지 에러 0건", "; ".join(errs[:3]))
    ctx.close()

    # ---------- 데스크톱 ----------
    ctx = b.new_context(viewport={"width": 1280, "height": 900}, device_scale_factor=1)
    pg = ctx.new_page()
    pg.goto(BASE, wait_until="networkidle"); time.sleep(0.6)
    pick(pg, "쿠키 세트 포장하기", "어떤 박스에 담을까요")
    pick(pg, "아이스박스", "바닥에 완충재를 깔까요")
    pick(pg, "종이완충재 깔기", "쿠키 세트를 감쌀까요")
    pg.screenshot(path="v7-ice-desktop.png")
    ctx.close(); b.close()

httpd.shutdown()
print("\n실패 항목:", bad if bad else "없음")
sys.exit(1 if bad else 0)
