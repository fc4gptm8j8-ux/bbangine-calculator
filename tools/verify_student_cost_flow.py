#!/usr/bin/env python3
"""빈 상태에서 수강생이 처음 쓰는 흐름 점검 (제품 추가 → 원가 탭 자동 연동 → 마진 확인)."""
import functools, http.server, pathlib, socketserver, sys, threading
from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8792
BASE = f"http://127.0.0.1:{PORT}/student.html"
bad = []


def ok(c, label, detail=""):
    print(("  ✓ " if c else "  ✗ ") + label + (f" — {detail}" if detail else ""))
    if not c:
        bad.append(label)


handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
socketserver.TCPServer.allow_reuse_address = True
httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
threading.Thread(target=httpd.serve_forever, daemon=True).start()

with sync_playwright() as p:
    browser = p.chromium.launch()
    ctx = browser.new_context(viewport={"width": 390, "height": 844})
    page = ctx.new_page()
    errs = []
    page.on("pageerror", lambda e: errs.append(str(e)))
    page.on("console", lambda m: errs.append("console:" + m.text) if m.type == "error" else None)
    page.on("dialog", lambda d: d.accept())
    page.goto(BASE, wait_until="load")
    page.wait_for_timeout(200)

    print("[빈 상태]")
    ok(page.locator("#orderList .empty-state").count() == 1, "주문 탭 빈 안내")
    page.click('[data-view="cost"]')
    page.wait_for_timeout(200)
    ok("레시피 재료가 아직 없어요" in page.locator("#recipeIngBox").inner_text(), "원가 탭: 레시피 재료 없음 안내")
    ok("아직 등록한 단가가 없어요" in page.locator("#costIngList").inner_text(), "원가 탭: 단가 없음 안내")
    ok("0/0" in page.locator("#costStrip").inner_text(), "요약 0/0", page.locator("#costStrip").inner_text().replace("\n", " / "))
    page.click('[data-cost-view="prod"]')
    page.wait_for_timeout(200)
    ok("아직 계산할 제품이 없어요" in page.locator("#costProdBody").inner_text(), "제품 원가 빈 안내")
    ok(page.locator("#costMsum").is_hidden(), "빈 상태에서 하단 요약 숨김")
    sw = page.evaluate("() => [document.documentElement.scrollWidth, window.innerWidth]")
    ok(sw[0] <= sw[1] + 1, "빈 상태 모바일 넘침 없음", str(sw))

    print("\n[제품 추가 → 원가 연동]")
    page.click('[data-view="manage"]')
    page.click("#addProductBtn")
    page.fill("#fName", "버터 쿠키")
    page.fill("#fYield", "24")
    data = [("무염버터", "120", "g"), ("박력분", "200", "g"), ("설탕", "80", "g"), ("계란", "1", "개")]
    for i, (n, a, u) in enumerate(data):
        if i >= 3:
            page.click("#addIngBtn")
            page.wait_for_timeout(100)
        row = page.locator("#ingRows .ing-row").nth(i)
        row.locator(".ing-name").fill(n)
        row.locator(".ing-amount").fill(a)
        row.locator(".ing-unit").select_option(u)
    page.click('#productForm button[type="submit"]')
    page.wait_for_timeout(400)
    ok(page.locator("[data-mcard]").count() == 1, "레시피 1개 저장")
    ok("버터 쿠키" in page.locator("#manageList").inner_text(), "레시피 목록에 이름")
    ok(page.evaluate("() => document.getElementById('editor').hidden"), "제품 편집 모달 닫힘")

    page.click('[data-view="cost"]')
    page.click('[data-cost-view="ing"]')
    page.wait_for_timeout(200)
    ing = page.locator("#recipeIngBox").inner_text()
    ok("레시피에 있는 재료 4가지" in ing, "원가 탭에 새 레시피 재료 4가지 자동 표시", ing.replace("\n", " / "))

    # 레시피 칩의 ＋단가 버튼으로 하나만 먼저 넣어 보기
    page.locator('[data-add-recipe-ing="계란|개"]').click()
    page.wait_for_timeout(200)
    ok(page.input_value("#cItemName") == "계란", "칩에서 이름·단위 미리 채움")
    ok(page.input_value("#cItemUnit") == "개", "칩에서 단위 '개' 미리 선택")
    page.fill("#cItemPrice", "8000")
    page.fill("#cItemQty", "30")
    page.click("[data-cost-save]")
    page.wait_for_timeout(250)
    card = page.locator("article.cost-card", has_text="계란")
    ok("266.7원/개" in card.inner_text(), "칩에서 단가 등록", card.inner_text().replace("\n", " / "))
    ok(page.locator("#recipeIngBox .ing-chip.done").count() == 1, "등록된 칩만 ✓ 표시")
    ok(page.locator("[data-cost-card]").count() == 1, "단가 카드 1개")

    # 남은 3가지는 한꺼번에 넣기
    page.click("[data-add-recipe-ings-all]")
    page.wait_for_timeout(300)
    ok(page.locator("[data-cost-card]").count() == 4, "남은 3가지 한꺼번에 추가 → 단가 카드 4개")
    ok(page.locator("#recipeIngBox .ing-chip.done").count() == 4, "재료 4가지 모두 등록 표시")

    for name, price, qty in [("무염버터", 12000, 1000), ("박력분", 30000, 10000), ("설탕", 9000, 5000)]:
        page.locator("article.cost-card", has_text=name).locator("[data-edit-cost-item]").click()
        page.wait_for_timeout(120)
        page.fill("#cItemPrice", str(price))
        page.fill("#cItemQty", str(qty))
        page.click("[data-cost-save]")
        page.wait_for_timeout(200)
    ok("4/4" in page.locator("#costStrip").inner_text(), "단가 확인 4/4", page.locator("#costStrip").inner_text().replace("\n", " / "))

    # 포장재 추가
    page.click("#costAddItemBtn")
    page.fill("#cItemName", "실링 봉투")
    page.select_option("#cItemKind", "포장재")
    page.select_option("#cItemUnit", "매")
    page.fill("#cItemPrice", "6000")
    page.fill("#cItemQty", "100")
    page.click("[data-cost-save]")
    page.wait_for_timeout(300)
    ok("실링 봉투" in page.locator("#costIngList").inner_text(), "포장재 단가 추가")
    ok("포장재" in page.locator("#costKindFilter").inner_text(), "종류 필터에 포장재")

    print("\n[제품 원가 계산]")
    page.click('[data-cost-view="prod"]')
    page.wait_for_timeout(250)
    page.fill("#cPrice", "3500")
    page.locator("#cPrice").press("Tab")
    page.wait_for_timeout(300)
    page.click("[data-add-pack]")
    page.wait_for_timeout(250)
    page.wait_for_timeout(300)
    page.select_option('[data-pack-item="0"]', index=1)
    page.wait_for_timeout(300)
    page.fill('[data-pack-qty="0"]', "1")
    page.wait_for_timeout(450)

    # 기대값: (120*12 + 200*3 + 80*1.8 + 1*266.667)/24 = 2450.667/24 = 102.11
    expected_mat = (120 * 12 + 200 * 3 + 80 * 1.8 + 8000 / 30) / 24
    cal = page.evaluate("""() => {
        const raw = JSON.parse(localStorage.getItem('bakery_student_calc_v1'));
        const t = window.BakeryCostMath.calcCost(raw.products[0], raw.costItems);
        return { mat: t.saleMat, pack: t.pack, total: t.total, profit: t.profit, margin: t.margin,
                 hasPrice: t.hasPrice, missing: t.missing.length, fee: t.fee };
    }""")
    ok(abs(cal["mat"] - expected_mat) < 0.2, "개당 재료비", f"{cal['mat']:.2f} vs {expected_mat:.2f}")
    ok(abs(cal["pack"] - 60) < 0.01, "포장비 60원", str(cal["pack"]))
    ok(abs(cal["total"] - (expected_mat + 60)) < 0.3, "총원가 = 재료+포장(택배·수수료 0)", f"{cal['total']:.2f}")
    ok(abs(cal["margin"] - (3500 - cal["total"]) / 3500 * 100) < 0.1, "마진율", f"{cal['margin']:.2f}%")
    txt = page.locator("#costTotalsBox").inner_text()
    ok(f"{(3500 - cal['total']):,.0f}원" in txt, "화면 순이익 표시", txt.replace("\n", " / ")[:140])
    ok("택배비가 0원" in txt and "수수료가 0" in txt, "택배비·수수료 0원 안내")
    ok(page.locator("#costMsum").is_visible(), "모바일 하단 요약 표시")
    ok("마진율" in page.locator("#costMsum").inner_text(), "하단 요약 마진율", page.locator("#costMsum").inner_text().replace("\n", " / "))
    ok(not errs, "콘솔 에러 0건", "; ".join(errs[:3]))

    # 기기 저장: 새로고침해도 그대로
    page.reload(wait_until="load")
    page.wait_for_timeout(300)
    page.click('[data-view="cost"]')
    page.click('[data-cost-view="prod"]')
    page.wait_for_timeout(300)
    txt2 = page.locator("#costTotalsBox").inner_text()
    ok("3,500원" in txt2, "새로고침 뒤에도 판매가·원가 유지", txt2.replace("\n", " / ")[:100])
    ctx.close()
    browser.close()

httpd.shutdown()
print()
if bad:
    print("실패:", ", ".join(bad))
    sys.exit(1)
print("흐름 점검 통과")
