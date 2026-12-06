#!/usr/bin/env python3
"""student.html 원가 기능 통합 검증 (Playwright headless Chromium).

확인 항목
1) 예전 저장 데이터(bakery_student_calc_v1, version 1)가 그대로 살아나는지
2) 레시피를 한 번만 적어 두면 원가 탭에 재료가 자동으로 이어지는지
3) 재료비·포장비·택배비·수수료·총원가·순이익·마진율 계산이 정확한지
4) 주문 계산·스티커(50×40mm)·JSON 내보내기/가져오기가 깨지지 않았는지
5) 콘솔 에러 0건, 외부 네트워크 요청 0건, 모바일(390×844) 가로 넘침 0건
"""
import functools
import http.server
import json
import pathlib
import socketserver
import sys
import threading

from playwright.sync_api import sync_playwright

ROOT = pathlib.Path(__file__).resolve().parent.parent
PORT = 8791
BASE = f"http://127.0.0.1:{PORT}/student.html"
STOP = pathlib.Path("/tmp/_student_verify_stop")  # 디버그용(사용 안 함)
problems = []
info = []


def ok(cond, label, detail=""):
    if cond:
        info.append(f"  ✓ {label}" + (f" — {detail}" if detail else ""))
    else:
        problems.append(f"  ✗ {label}" + (f" — {detail}" if detail else ""))
        print(f"  ✗ {label}" + (f" — {detail}" if detail else ""))


# ---------------------------------------------------------------- legacy data
LEGACY = {
    "version": 1,
    "products": [
        {
            "id": "p_a",
            "name": "휘낭시에",
            "baseYield": 20,
            "safetyStock": 5,
            "sample": True,
            "label": {
                "foodType": "빵류",
                "content": "1개입 30g",
                "storage": "냉동보관(-18℃ 이하)",
                "shelfLife": "제조일로부터 냉동 30일 (제조일자 별도 표기)",
                "facilityWarning": True,
            },
            "ingredients": [
                {"name": "아몬드분말", "amount": 200, "unit": "g", "origin": "미국산", "allergen": "아몬드"},
                {"name": "박력쌀가루", "amount": 40, "unit": "g", "origin": "국산", "allergen": ""},
                {"name": "소금", "amount": 2, "unit": "g", "origin": "국산", "allergen": ""},
            ],
        },
        {
            "id": "p_b",
            "name": "말차 스콘",
            "baseYield": 12,
            "safetyStock": 5,
            "sample": True,
            "ingredients": [
                {"name": "박력쌀가루", "amount": 300, "unit": "g", "origin": "국산", "allergen": ""},
                {"name": "코코넛오일", "amount": 90, "unit": "g", "origin": "", "allergen": ""},
            ],
        },
    ],
    "orders": {"p_a": 10, "p_b": 0},
    "safetyOn": {"p_a": True, "p_b": False},
    "settings": {
        "defaultSafety": 5,
        "bakery": {
            "name": "테스트베이커리",
            "contact": "010-0000-0000",
            "address": "서울시 어딘가 00",
            "packaging": "OPP/PE",
            "report": "국번없이 1399",
        },
    },
}

# ------------------------------------------------------------ full cost state
FULL = {
    "version": 2,
    "products": [
        {
            "id": "p_c",
            "name": "초코칩 쿠키",
            "baseYield": 20,
            "safetyStock": 5,
            "sample": False,
            "ingredients": [
                {"name": "박력쌀가루", "amount": 200, "unit": "g"},
                {"name": "비정제 원당", "amount": 100, "unit": "g"},
                {"name": "아몬드분말", "amount": 2, "unit": "개"},
            ],
            "label": {"foodType": "과자류", "content": "1개입 32g"},
            "cost": {
                "unitsPerSale": 2,
                "price": 12000,
                "shipping": 3000,
                "feePct": 5,
                "feeFixed": 500,
                "pack": [{"itemId": "i_bag", "qty": 2}],
            },
        }
    ],
    "orders": {"p_c": 3},
    "safetyOn": {"p_c": True},
    "costItems": [
        {"id": "i_flour", "name": "박력쌀가루", "kind": "재료", "vendor": "온라인몰", "price": 30000, "packQty": 10000, "unit": "g", "note": "10kg"},
        {"id": "i_sugar", "name": "비정제 원당", "kind": "재료", "vendor": "마트", "price": 12000, "packQty": 1000, "unit": "g", "note": "1kg"},
        {"id": "i_almond", "name": "아몬드분말", "kind": "재료", "vendor": "도매상", "price": 8000, "packQty": 30, "unit": "개", "note": "30구"},
        {"id": "i_bag", "name": "실링 봉투", "kind": "포장재", "vendor": "온라인몰", "price": 6000, "packQty": 100, "unit": "매", "note": "100매"},
    ],
    "settings": {"defaultSafety": 5, "bakery": {"name": "테스트베이커리", "contact": "010-1111-2222"}},
}

EXPECTED = {
    # 200*3 + 100*12 + 2*(8000/30) = 2333.333 / 20 = 116.667 → x2 = 233.333
    "saleMat": (200 * 3 + 100 * 12 + 2 * (8000 / 30)) / 20 * 2,
    "pack": 60 * 2,
    "shipping": 3000,
    "fee": 12000 * 0.05 + 500,
}
EXPECTED["total"] = EXPECTED["saleMat"] + EXPECTED["pack"] + EXPECTED["shipping"] + EXPECTED["fee"]
EXPECTED["profit"] = 12000 - EXPECTED["total"]
EXPECTED["margin"] = EXPECTED["profit"] / 12000 * 100


def won(v):
    return f"{round(v):,}원"


def new_page(browser, storage=None, width=1280, height=1000):
    ctx = browser.new_context(viewport={"width": width, "height": height})
    page = ctx.new_page()
    errors, requests = [], []

    def on_console(msg):
        if msg.type == "error":
            errors.append("console: " + msg.text)

    page.on("pageerror", lambda e: errors.append("pageerror: " + str(e)))
    page.on("console", on_console)
    page.on("request", lambda r: requests.append(r.url))
    page.on("dialog", lambda d: d.accept())
    if storage is not None:
        page.add_init_script(
            "window.localStorage.setItem('bakery_student_calc_v1', "
            + json.dumps(json.dumps(storage, ensure_ascii=False))
            + ");"
        )
    page.goto(BASE, wait_until="load")
    page.wait_for_timeout(200)
    return ctx, page, errors, requests


def main():
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(ROOT))
    socketserver.TCPServer.allow_reuse_address = True
    httpd = socketserver.TCPServer(("127.0.0.1", PORT), handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()

    all_requests = []
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch()

            # ================================================== 1. 예전 데이터 호환
            print("\n[1] 예전 저장 데이터(version 1) 호환")
            ctx, page, errors, requests = new_page(browser, LEGACY)
            all_requests += requests

            ok(page.locator("[data-card]").count() == 2, "주문 카드 2개 유지")
            ok(page.locator('[data-order="p_a"]').input_value() == "10", "저장된 주문 수량 유지")
            total_a = page.locator('[data-total="p_a"]').inner_text()
            ok("15개 생산" in total_a.replace(" ", " ") or "15" in total_a, "주문 10 + 안전 5 = 15개", total_a)
            out = page.locator("#output").inner_text()
            ok("휘낭시에" in out and "아몬드분말" in out, "제품별 계량표 렌더")
            ok("150" in out, "아몬드분말 200g×15/20 = 150g 표시")

            # 스티커 (50×40mm 미리보기)
            page.click('[data-view="sticker"]')
            page.wait_for_timeout(150)
            box = page.locator("#stickerPreview .label-box").first.bounding_box()
            ok(box is not None and 186 <= box["width"] <= 192 and 148 <= box["height"] <= 155,
               "스티커 미리보기 50×40mm", f"{box['width']:.1f}×{box['height']:.1f}px")
            ok("테스트베이커리" in page.locator("#stickerPreview").inner_text(), "업소 정보 유지(제조원)")
            ok(page.locator("#stickerProductSelect option").count() == 2, "스티커 제품 목록 2개")

            # 원가 탭: 레시피 재료가 자동으로 뜨는지
            page.click('[data-view="cost"]')
            page.wait_for_timeout(150)
            rib = page.locator("#recipeIngBox").inner_text()
            ok("레시피에 있는 재료 4가지" in rib, "레시피 재료 4가지 자동 표시", rib.replace("\n", " / "))
            ok(page.locator("#recipeIngBox .ing-chip").count() == 4, "재료 칩 4개")
            ok(page.locator("[data-add-recipe-ings-all]").count() == 1, "비어 있는 재료 한꺼번에 넣기 버튼")

            page.click("[data-add-recipe-ings-all]")
            page.wait_for_timeout(200)
            ok(page.locator("#recipeIngBox .ing-chip.done").count() == 4, "한꺼번에 넣은 뒤 4개 모두 등록 표시")
            ok(page.locator("[data-cost-card]").count() == 4, "단가 카드 4개 생성")

            # 단가 입력 UI (아몬드분말 30,000원 / 10,000g)
            card = page.locator("article.cost-card", has_text="아몬드분말")
            card.locator("[data-edit-cost-item]").click()
            page.fill("#cItemPrice", "30000")
            page.fill("#cItemQty", "10000")
            page.click("[data-cost-save]")
            page.wait_for_timeout(200)
            card = page.locator("article.cost-card", has_text="아몬드분말")
            ok("3원/g" in card.inner_text(), "단가 30,000÷10,000 = 3원/g", card.inner_text().replace("\n", " / "))
            ok(page.locator("#costEditor").is_hidden(), "단가 모달 닫힘")

            # 제품 원가 탭
            page.click('[data-cost-view="prod"]')
            page.wait_for_timeout(200)
            body = page.locator("#costProdBody").inner_text()
            ok("휘낭시에" in page.locator("#costProdChips").inner_text(), "제품 칩에 레시피 제품 표시")
            ok("아몬드분말" in body and "3원/g" in body, "배합표에 단가 연동")
            ok("판매가를 넣으면" in body, "판매가 미입력 안내")
            ok("구매가·용량이 비어 단가를 못 낸 재료" in body, "단가 미입력 재료 경고", body[-160:].replace("\n", " / "))

            # 예전 데이터 보존 확인: localStorage
            stored = json.loads(page.evaluate("localStorage.getItem('bakery_student_calc_v1')"))
            ok(stored.get("version") == 2, "저장 버전 2로 올라감")
            ok(len(stored.get("costItems", [])) == 4, "단가표 4종 저장")
            ok(stored["products"][0]["ingredients"][0]["name"] == "아몬드분말", "레시피 재료 그대로")
            ok(stored["settings"]["bakery"]["name"] == "테스트베이커리", "업소 정보 그대로")

            ok(not errors, "콘솔 에러 0건", "; ".join(errors[:3]))
            ctx.close()

            # ==================================== 2. 원가 계산 정확도 + JSON
            print("\n[2] 원가 계산 정확도 · JSON 내보내기/가져오기")
            ctx, page, errors, requests = new_page(browser, FULL)
            all_requests += requests
            page.click('[data-view="cost"]')
            page.click('[data-cost-view="prod"]')
            page.wait_for_timeout(250)

            m = page.evaluate(
                """() => {
                    const p = window.BakeryCostMath;
                    const state = JSON.parse(localStorage.getItem('bakery_student_calc_v1'));
                    // 화면이 쓰는 값과 같은 상태를 복원해 순수 함수로 계산
                    const raw = { products: state.products, orders: state.orders, safetyOn: state.safetyOn,
                                  costItems: state.costItems, settings: state.settings };
                    return null;
                }"""
            )
            calc = page.evaluate(
                """() => {
                    const raw = JSON.parse(localStorage.getItem('bakery_student_calc_v1'));
                    const prod = raw.products[0];
                    const t = window.BakeryCostMath.calcCost(prod, raw.costItems);
                    return { saleMat: t.saleMat, pack: t.pack, shipping: t.shipping, fee: t.fee,
                             total: t.total, profit: t.profit, margin: t.margin,
                             rows: t.rows.length, missing: t.missing.length };
                }"""
            )
            ok(calc["rows"] == 3, "배합 3줄 계산", str(calc["rows"]))
            ok(abs(calc["saleMat"] - EXPECTED["saleMat"]) < 0.5, "재료비(판매 2개)", f"{calc['saleMat']:.2f} vs {EXPECTED['saleMat']:.2f}")
            ok(abs(calc["pack"] - EXPECTED["pack"]) < 0.01, "포장비 60×2=120", str(calc["pack"]))
            ok(abs(calc["fee"] - EXPECTED["fee"]) < 0.01, "수수료 12,000×5%+500=1,100", str(calc["fee"]))
            ok(abs(calc["total"] - EXPECTED["total"]) < 0.5, "총원가", f"{calc['total']:.2f} vs {EXPECTED['total']:.2f}")
            ok(abs(calc["profit"] - EXPECTED["profit"]) < 0.5, "순이익", f"{calc['profit']:.2f}")
            ok(abs(calc["margin"] - EXPECTED["margin"]) < 0.05, "마진율 62.9%", f"{calc['margin']:.3f}%")
            ok(calc["missing"] == 0, "단가 없는 재료 0건")

            totals = page.locator("#costTotalsBox").inner_text()
            ok(f"{EXPECTED['margin']:.1f}".rstrip("0").rstrip(".") in totals or "62.9" in totals, "화면 마진율 62.9", totals.split("\n")[1] if "\n" in totals else "")
            ok(won(EXPECTED["total"]) in totals, "화면 총원가", won(EXPECTED["total"]))
            ok(won(EXPECTED["profit"]) in totals, "화면 순이익", won(EXPECTED["profit"]))
            ok(won(EXPECTED["saleMat"]) in totals, "화면 재료비", won(EXPECTED["saleMat"]))
            ok("개당 총원가" in totals and "세트 2개" in totals, "세트 2개 기준 개당 안내")

            # 판매가 바꾸면 즉시 다시 계산
            page.fill("#cPrice", "15000")
            page.wait_for_timeout(200)
            t2 = page.evaluate(
                """() => {
                    const raw = JSON.parse(localStorage.getItem('bakery_student_calc_v1'));
                    return null;
                }"""
            )
            page.wait_for_timeout(400)
            stored = json.loads(page.evaluate("localStorage.getItem('bakery_student_calc_v1')"))
            ok(stored["products"][0]["cost"]["price"] == 15000, "판매가 15,000 저장")
            new_totals = page.locator("#costTotalsBox").inner_text()
            total2 = EXPECTED["saleMat"] + EXPECTED["pack"] + EXPECTED["shipping"] + (15000 * 0.05 + 500)
            exp_margin2 = (15000 - total2) / 15000 * 100
            ok(f"{exp_margin2:.1f}" in new_totals, "판매가 변경 시 마진율 재계산", f"기대 {exp_margin2:.1f}%")

            # 1회 생산 수량 바꾸면 주문 계산에도 반영
            page.fill("#cYield", "25")
            page.locator("#cYield").press("Tab")
            page.wait_for_timeout(300)
            stored = json.loads(page.evaluate("localStorage.getItem('bakery_student_calc_v1')"))
            ok(stored["products"][0]["baseYield"] == 25, "1회 생산 수량 25 = 레시피 기준 수량에 반영")

            # JSON 내보내기
            page.click('[data-view="manage"]')
            with page.expect_download() as dl:
                page.click("#exportBtn")
            download = dl.value
            export_path = ROOT / "tools" / "_export_check.json"
            download.save_as(str(export_path))
            data = json.loads(export_path.read_text(encoding="utf-8"))
            ok(len(data.get("products", [])) == 1, "내보내기: 제품 1개")
            ok(len(data.get("costItems", [])) == 4, "내보내기: 단가표 4종 포함")
            ok(data["products"][0].get("cost", {}).get("price") == 15000, "내보내기: 제품 원가 설정 포함")
            ok(data.get("settings", {}).get("bakery", {}).get("name") == "테스트베이커리", "내보내기: 업소 정보 포함")

            # JSON 가져오기 (기존 파일 형태로 되돌려도 깨지지 않는지 + 새 파일도 그대로)
            legacy_file = ROOT / "tools" / "_import_legacy.json"
            legacy_file.write_text(json.dumps(LEGACY, ensure_ascii=False), encoding="utf-8")
            page.set_input_files("#importFile", str(legacy_file))
            page.wait_for_timeout(400)
            stored = json.loads(page.evaluate("localStorage.getItem('bakery_student_calc_v1')"))
            ok(len(stored["products"]) == 2, "예전 JSON 가져오기: 제품 2개")
            ok(len(stored.get("costItems", [])) == 4, "예전 JSON 가져오기: 단가표는 유지")
            ok(stored["products"][1]["cost"]["unitsPerSale"] == 1, "예전 JSON 제품에 기본 원가 설정 생성")

            page.set_input_files("#importFile", str(export_path))
            page.wait_for_timeout(400)
            stored = json.loads(page.evaluate("localStorage.getItem('bakery_student_calc_v1')"))
            ok(len(stored["products"]) == 1 and stored["products"][0]["name"] == "초코칩 쿠키", "새 JSON 다시 가져오기")
            ok(stored["products"][0]["cost"]["pack"][0]["itemId"] == "i_bag", "포장재 연결 유지")

            # 스크린샷용 상태로 되돌리기
            page.evaluate(
                """(raw) => { localStorage.setItem('bakery_student_calc_v1', raw); }""",
                json.dumps(FULL, ensure_ascii=False),
            )
            page.reload(wait_until="load")
            page.wait_for_timeout(300)
            page.click('[data-view="cost"]')
            page.click('[data-cost-view="prod"]')
            page.wait_for_timeout(300)
            page.screenshot(path=str(ROOT / "student-cost-integrated.png"), full_page=True)
            page.click('[data-cost-view="ing"]')
            page.wait_for_timeout(200)
            page.screenshot(path=str(ROOT / "student-cost-ingredients.png"), full_page=True)

            ok(not errors, "콘솔 에러 0건(원가 화면)", "; ".join(errors[:3]))
            ctx.close()

            # ============================================ 3. 모바일 390×844 넘침
            print("\n[3] 모바일 390×844 가로 넘침 · 콘솔/네트워크")
            ctx, page, errors, requests = new_page(browser, FULL, width=390, height=844)
            all_requests += requests
            over = []
            views = [
                ("[data-view='calc']", "주문 계산"),
                ("[data-view='manage']", "레시피 관리"),
                ("[data-view='sticker']", "스티커"),
                ("[data-view='cost']", "원가 계산"),
            ]
            for sel, name in views:
                page.click(sel)
                page.wait_for_timeout(200)
                w = page.evaluate("() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth })")
                if w["sw"] > w["iw"] + 1:
                    over.append(f"{name}: {w['sw']}px > {w['iw']}px")
            page.click('[data-cost-view="prod"]')
            page.wait_for_timeout(250)
            w = page.evaluate("() => ({ sw: document.documentElement.scrollWidth, iw: window.innerWidth })")
            if w["sw"] > w["iw"] + 1:
                over.append(f"제품 원가: {w['sw']}px > {w['iw']}px")
            ok(not over, "모바일 가로 넘침 0건", "; ".join(over))
            ok(not page.locator("#costMsum").is_hidden(), "모바일 하단 마진 요약 표시")
            page.screenshot(path=str(ROOT / "student-cost-integrated-mobile.png"), full_page=False)
            page.evaluate("window.scrollTo(0,0)")
            page.wait_for_timeout(150)
            page.click('[data-cost-view="ing"]')
            page.wait_for_timeout(250)
            page.screenshot(path=str(ROOT / "student-cost-integrated-mobile-ing.png"), full_page=True)

            ok(not errors, "모바일 콘솔 에러 0건", "; ".join(errors[:3]))
            ctx.close()
            browser.close()
    finally:
        httpd.shutdown()

    external = [u for u in all_requests if not u.startswith(f"http://127.0.0.1:{PORT}")]
    ok(not external, "외부 네트워크 요청 0건", ", ".join(external[:5]))

    print("\n".join(info))
    print()
    if problems:
        print("실패:")
        print("\n".join(problems))
        sys.exit(1)
    print("모든 검증 통과")


if __name__ == "__main__":
    main()
