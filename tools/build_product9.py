#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""oven-bbangvegan /product/9 페이지에서 읽은 원문(tools/product9-source.txt)을
계산기용 데이터로 바꿉니다.

- product9-import.json : 계산기 'JSON 가져오기'에서 그대로 읽히는 파일
- index.html 안의 PRODUCT9 SET 블록 : 새 브라우저 기본 세트 + '기본 세트 추가' 버튼이 쓰는 데이터

원문 표기는 그대로 두는 것이 원칙이고, 라벨에 그대로 인쇄되면 문제가 되는
쉼표 오타만 고칩니다(고친 내역은 source.fixed 에 남깁니다).
"""
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "tools" / "product9-source.txt"
OUT_JSON = ROOT / "product9-import.json"
INDEX = ROOT / "index.html"

SOURCE_URL = "https://oven-bbangvegan.web.app/product/9"
READ_AT = "2026-12-02"

CONTENT_350 = "350g ± 5g"
CONTENT_300 = "300g ± 5g"          # 상세설명은 350g, 옵션은 300g → 옵션 기준
CONTENT_320 = "320g ± 5g"
CONTENT_180 = "180g ± 5g"

STORAGE = "실온보관 시 3일 이내, 냉동보관 시 2주 이내"
SHELF_LIFE = "수령일로부터 2주 이내(냉동보관 시)"
FACILITY = "이 제품은 대두, 땅콩, 호두 및 기타 견과류를 사용한 제품과 같은 제조시설에서 제조하고 있습니다."
BAKERY = {
    "name": "비건 빵빵이네",
    "address": "경기 화성시 비봉면 새비봉남로 40 비건빵빵이네",
    "contact": "070-8676-3887",
    "packaging": "",
    "report": "국번 없이 1399",
}

# 라벨에 인쇄되면 오탈자로 보이는 곳만 고칩니다. (원문은 source.text 에 그대로 보관)
FIXES = [
    ("비건 초코칩 3종비정제원당", "비건 초코칩 3종, 비정제원당"),
    ("레몬(칠레)비정제원당", "레몬(칠레), 비정제원당"),
    ("마카다미아 두유", "마카다미아, 두유"),
    ("호지가루(국산) 초코칩", "호지가루(국산), 초코칩"),
    ("아몬드 초코칩", "아몬드, 초코칩"),
]


def read_source():
    return SRC.read_text(encoding="utf-8")


def split_allergens(text):
    """문장 끝의 [대두함유] / [대두함유][호두함유] 같은 알레르기 괄호를 떼어 냅니다.
    [팜유 X] 처럼 '함유'가 없는 괄호는 원재료명의 일부라 그대로 둡니다."""
    allergens = []
    def take(m):
        inner = m.group(1)
        for part in re.split(r"[,，]", inner):
            part = part.replace("함유", "").strip()
            if part and part not in allergens:
                allergens.append(part)
        return ""
    cleaned = re.sub(r"\[\s*([^\[\]]*함유[^\[\]]*)\s*\]", take, text)
    return cleaned.strip(), allergens


def tidy(text):
    """쉼표 앞뒤 공백과 겹친 쉼표를 정리하고, 알려진 오탈자를 고칩니다."""
    fixed = []
    for bad, good in FIXES:
        if bad in text:
            text = text.replace(bad, good)
            fixed.append(f"{bad} → {good}")
    parts = [p.strip() for p in re.split(r"[,，]", text)]
    parts = [p for p in parts if p]
    return ", ".join(parts), fixed


def clean_ingredient(raw):
    no_allergen, allergens = split_allergens(raw)
    text, fixed = tidy(no_allergen)
    return text, allergens, fixed


def make_product(name, content, food_type, raw_ingredient_note, raw, note=""):
    text, allergens, fixed = clean_ingredient(raw)
    src = {"url": SOURCE_URL, "text": raw_ingredient_note}
    if note:
        src["note"] = note
    if fixed:
        src["fixed"] = fixed
    return {
        "id": "p9_" + re.sub(r"[^0-9a-zA-Z]+", "_", str(len(PRODUCTS) + 1).zfill(3)),
        "name": name,
        "baseYield": 1,
        "safetyStock": 0,
        "sample": False,
        "labelOnly": True,
        "ingredients": [],
        "label": {
            "foodType": food_type,
            "content": content,
            "storage": STORAGE,
            "shelfLife": SHELF_LIFE,
            "facilityWarning": True,
            "facilityText": FACILITY,
            "ingredientText": text,
            "allergenText": ", ".join(allergens),
        },
        "source": src,
    }


PRODUCTS = []


def build():
    src = read_source()

    # ---------- 1) 맘모스 계열 ----------
    mam = [
        ("비건 쌀 오리지널 바닐라 맘모스", CONTENT_350, ""),
        ("비건 쌀 황치즈 맘모스", CONTENT_300, "상세설명에는 350g ±5g, 제품 선택 옵션에는 300g+_5g로 적혀 있습니다. 옵션(300g) 기준으로 넣었습니다."),
        ("비건 쌀 말차 호지 맘모스", CONTENT_350, ""),
        ("비건 쌀 두바이 맘모스", CONTENT_350, ""),
    ]
    blocks = re.findall(r"원재료명 : (.*?)\n", src)
    # blocks[0..3] = 맘모스 4종, blocks[4] = 뚱모스/맘모스 스콘키 공통
    assert len(blocks) == 5, blocks
    for (name, content, note), raw in zip(mam, blocks[:4]):
        PRODUCTS.append(make_product(name, content, "빵류", raw, raw, note))
    PRODUCTS.append(make_product("비건 쌀 뚱모스 스콘키", CONTENT_320, "빵류", blocks[4], blocks[4],
                                 "상세설명은 '뚱모스 스콘키 320g / 맘모스 스콘키 180g' 두 사이즈에 같은 원재료명을 씁니다."))
    PRODUCTS.append(make_product("비건 쌀 맘모스 스콘키", CONTENT_180, "빵류", blocks[4], blocks[4],
                                 "뚱모스 스콘키와 원재료명이 같습니다."))

    # ---------- 2) 하프당 20종 ----------
    line_re = re.compile(r"^\d+\.\s+(.+?)\s+내용량:\s*(.+?)\s+원재료명:\s*(.+?)\s+알레르기 정보:\s*(.+)$")
    sugar_names = {"플레인 샤브레", "카카오 샤브레", "플레인 크럼블", "피스타치오 크럼블", "시나몬 크럼블"}
    for line in src.splitlines():
        m = line_re.match(line.strip())
        if not m:
            continue
        name, content, ing, allergen = m.groups()
        # 하프당 20종은 스콘키가 아니므로 모두 과자류(쿠키·스틱)로 둡니다.
        food = "과자류"
        product = make_product(name, content, food, ing + " / 알레르기 정보: " + allergen, ing + " [" + allergen + "]")
        product["source"] = {"url": SOURCE_URL, "text": line.strip().replace(str(line.strip().split(".")[0]) + ". ", "")}
        PRODUCTS.append(product)

    # ---------- 4) 스콘키 ----------
    scone_start = src.index("원재료명 (110+_5G)")
    sc = src[scone_start:]
    seen = {}
    for line in sc.splitlines():
        line = line.strip()
        m = re.match(r"^(.+?)\s*:\s*(쌀가루\(국산\).*)$", line)
        if not m:
            continue
        name, raw = m.group(1), m.group(2)
        name = name.strip()
        if name in seen:
            seen[name] += 1
            name = name + " (디카페인커피)"
            note = "원문에 '얼그레이 스콘키'가 두 번 나옵니다. 두 번째 줄(디카페인커피·초코칩)은 이름 뒤에 표시를 붙여 구분했습니다."
        else:
            seen[name] = 1
            note = ""
        p = make_product(name, "110 ± 5 g", "빵류", raw, raw, note)
        PRODUCTS.append(p)


def validate():
    problems = []
    names = [p["name"] for p in PRODUCTS]
    dupes = {n for n in names if names.count(n) > 1}
    if dupes:
        problems.append(f"이름 중복: {dupes}")
    for p in PRODUCTS:
        if not p["label"]["ingredientText"]:
            problems.append(f"원재료명 비었음: {p['name']}")
        if not p["label"]["allergenText"]:
            problems.append(f"알레르기 비었음: {p['name']}")
        if "," not in p["label"]["ingredientText"]:
            problems.append(f"원재료가 1개뿐: {p['name']}")
        txt = p["label"]["ingredientText"]
        if ",," in txt or " ," in txt or "  " in txt:
            problems.append(f"쉼표/공백 이상: {p['name']} → {txt}")
    return problems


def emit():
    data = {
        "app": "bbang-bakery-recipe-calculator",
        "version": 1,
        "set": "oven-bbangvegan product 9",
        "source": SOURCE_URL,
        "readAt": READ_AT,
        "exportedAt": "2026-12-02T00:00:00+09:00",
        "settings": {"defaultSafety": 0, "bakery": BAKERY},
        "products": PRODUCTS,
    }
    OUT_JSON.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return data


def inject(data):
    html = INDEX.read_text(encoding="utf-8")
    start = "  /* ===== PRODUCT9 SET START ===== */"
    end = "  /* ===== PRODUCT9 SET END ===== */"
    if start not in html or end not in html:
        raise SystemExit("index.html 에 PRODUCT9 SET 마커가 없습니다.")
    body = json.dumps(
        {
            "source": SOURCE_URL,
            "readAt": READ_AT,
            "bakery": BAKERY,
            "products": data["products"],
        },
        ensure_ascii=False,
        indent=2,
    )
    block = start + "\n  var PRODUCT9_SET = " + body + ";\n" + end
    new = re.sub(re.escape(start) + r".*?" + re.escape(end), lambda _: block, html, flags=re.S)
    INDEX.write_text(new, encoding="utf-8")


if __name__ == "__main__":
    build()
    probs = validate()
    data = emit()
    if "--inject" in sys.argv:
        inject(data)
    print(f"제품 {len(PRODUCTS)}종")
    for p in PRODUCTS:
        print("-", p["name"], "|", p["label"]["content"], "|", p["label"]["allergenText"])
        if p["source"].get("fixed"):
            print("   고침:", p["source"]["fixed"])
    if probs:
        print("\n확인 필요:")
        for x in probs:
            print("  *", x)
