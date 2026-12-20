#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""쿠팡파트너스 Open API로 오늘의 특가 상품을 받아 data/deals.json을 갱신합니다.

- 인증 키는 환경변수 COUPANG_ACCESS_KEY / COUPANG_SECRET_KEY 로만 읽습니다.
  (키 값은 출력·파일·저장소 어디에도 남기지 않습니다.)
- 호출:
    골드박스  GET /v2/providers/affiliate_open_api/apis/openapi/products/goldbox
    카테고리 베스트  GET /v2/providers/affiliate_open_api/apis/openapi/products/bestcategories/{categoryId}
- 병합 원칙:
    1) 기존 토스·네이버·수기 쿠팡(custom=true) 카드는 지우지 않습니다.
    2) API 상품은 productId 기준으로 중복 없이 추가/갱신합니다. (같은 productId가 여러 번 오면 먼저 온 순위를 씁니다)
    3) 정가·할인율은 API가 주지 않으므로 지어내지 않고 비워 둡니다.
    4) 기존 수기 쿠팡 카드와 productId·itemId가 모두 일치하고 정가·할인율이 비어 있는 경우에만
       판매가를 API 값으로 보강합니다. (다른 상품과 잘못 매칭하지 않기 위해)
    5) 가격이 비정상이거나 이미지·링크가 비었거나 내 제휴 태그(AF2687507)가 없는 상품은 제외합니다.

표준 라이브러리만 사용합니다.
"""
import argparse
import hashlib
import hmac
import json
import os
import re
import sys
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEALS_PATH = os.path.join(BASE_DIR, "data", "deals.json")

KST = timezone(timedelta(hours=9))
API_HOST = "https://api-gateway.coupang.com"
GOLD_BOX_PATH = "/v2/providers/affiliate_open_api/apis/openapi/products/goldbox"
BEST_CATEGORY_PATH = "/v2/providers/affiliate_open_api/apis/openapi/products/bestcategories/%s"

ACCESS_ENV = "COUPANG_ACCESS_KEY"
SECRET_ENV = "COUPANG_SECRET_KEY"
PARTNER_TAG = "AF2687507"

# 호출 간 대기(초). 쿠팡파트너스 API 한도는 분당 50회 수준이라 5회 호출에 1.2초 간격이면 충분히 안전합니다.
REQUEST_GAP_SEC = 1.2
GOLD_BOX_LIMIT = 100
BEST_CATEGORY_LIMIT = 20

# (카테고리ID, 표시이름) — 2026-12-21 확인한 주요 카테고리
BEST_CATEGORIES = [
    ("1012", "식품"),
    ("1014", "생활용품"),
    ("1016", "가전디지털"),
    ("1013", "주방용품"),
]

MIN_PRICE = 100          # 원
MAX_PRICE = 2_000_000    # 원 — 이 밖의 가격은 특이 가격으로 보고 제외

# API categoryName → 사이트 품목 키(data/categories.json)
CATEGORY_MAP = {
    "식품": "food",
    "로켓프레시": "food",
    "헬스/건강식품": "food",
    "주방용품": "kitchen",
    "가전디지털": "kitchen",
    "생활용품": "living",
    "가구/홈인테리어": "living",
    "출산/유아": "living",
    "반려/애완용품": "living",
    "자동차용품": "living",
    "스포츠/레저": "living",
    "뷰티": "beauty",
    "패션의류": "fashion",
    "패션잡화": "fashion",
    "유아동패션": "fashion",
    "도서/음반": "etc",
    "완구/취미": "etc",
    "문구/오피스": "etc",
    "국내투어": "etc",
    "해외투어": "etc",
    "여행/티켓": "etc",
}


# ------------------------------------------------------------------ HMAC 인증
def _authorization(method, path, query, access_key, secret_key):
    """CEA HMAC-SHA256 서명 헤더를 만든다. (서명 시각은 매 호출 UTC 기준)"""
    signed_date = time.strftime("%y%m%dT%H%M%SZ", time.gmtime())
    message = signed_date + method + path + query
    signature = hmac.new(secret_key.encode("utf-8"), message.encode("utf-8"), hashlib.sha256).hexdigest()
    return "CEA algorithm=HmacSHA256, access-key=%s, signed-date=%s, signature=%s" % (
        access_key, signed_date, signature
    )


def api_get(path, params=None, retries=3, timeout=30):
    access_key = os.environ.get(ACCESS_ENV, "")
    secret_key = os.environ.get(SECRET_ENV, "")
    if not access_key or not secret_key:
        raise RuntimeError("환경변수 %s / %s 가 비어 있습니다." % (ACCESS_ENV, SECRET_ENV))
    query = urllib.parse.urlencode(params) if params else ""
    url = API_HOST + path + (("?" + query) if query else "")
    last = None
    for attempt in range(retries):
        try:
            headers = {
                "Authorization": _authorization("GET", path, query, access_key, secret_key),
                "Content-Type": "application/json;charset=UTF-8",
                "User-Agent": "today-deal-coupang-api/1.0",
            }
            req = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                body = resp.read().decode("utf-8", "replace")
            data = json.loads(body)
            if str(data.get("rCode")) != "0":
                raise RuntimeError("rCode=%s rMessage=%s" % (data.get("rCode"), data.get("rMessage")))
            return data.get("data")
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt + 1 < retries:
                time.sleep(1.5 * (attempt + 1))
    raise RuntimeError("%s 호출 실패: %s" % (path, last))


# ------------------------------------------------------------------ 상품 검증·변환
def _parse_query(url):
    try:
        return urllib.parse.parse_qs(urllib.parse.urlparse(url).query)
    except Exception:  # noqa: BLE001
        return {}


def _first(values):
    return (values or [""])[0].strip()


def normalize_price(value):
    try:
        price = float(value)
    except (TypeError, ValueError):
        return None
    if price != price or price <= 0:  # NaN/0 이하
        return None
    price = int(round(price))
    if price < MIN_PRICE or price > MAX_PRICE:
        return None
    return price


def validate(item):
    """(정규화 결과, 제외사유) — 문제가 없으면 사유는 None."""
    if not isinstance(item, dict):
        return None, "형식 오류"
    pid = str(item.get("productId") or "").strip()
    if not pid.isdigit():
        return None, "productId 없음"
    name = str(item.get("productName") or "").strip()
    if len(name) < 2:
        return None, "상품명 없음"
    price = normalize_price(item.get("productPrice"))
    if price is None:
        return None, "특이 가격"
    image = str(item.get("productImage") or "").strip()
    if not image.startswith("http"):
        return None, "빈 이미지"
    url = str(item.get("productUrl") or "").strip()
    if not url.startswith("https://link.coupang.com/"):
        return None, "빈 링크"
    query = _parse_query(url)
    if PARTNER_TAG not in _first(query.get("lptag")) and ("lptag=" + PARTNER_TAG) not in url:
        return None, "내 제휴링크 아님"
    page_key = _first(query.get("pageKey"))
    if page_key and page_key != pid:
        return None, "productId 불일치 링크"
    item_id = _first(query.get("itemId"))
    vendor_item_id = _first(query.get("vendorItemId"))
    return {
        "product_id": pid,
        "item_id": item_id,
        "vendor_item_id": vendor_item_id,
        "name": name,
        "price": price,
        "image": image,
        "url": url,
        "category_name": str(item.get("categoryName") or "").strip(),
        "rank": int(item.get("rank") or 0),
        "is_rocket": bool(item.get("isRocket")),
        "is_free_shipping": bool(item.get("isFreeShipping")),
    }, None


def build_card(clean, meta, now):
    is_gold = meta["key"] == "goldbox"
    note_parts = []
    if is_gold:
        note_parts.append("쿠팡 골드박스")
    elif clean["category_name"]:
        note_parts.append(clean["category_name"] + " 베스트")
    else:
        note_parts.append(meta["label"] + " 베스트")
    if clean["is_rocket"]:
        note_parts.append("로켓배송")
    if clean["is_free_shipping"]:
        note_parts.append("무료배송")
    card = {
        "id": "coupang-" + clean["product_id"],
        "shop": "coupang",
        "product_id": clean["product_id"],
        "item_id": clean["item_id"],
        "vendor_item_id": clean["vendor_item_id"],
        "name": clean["name"],
        "price": clean["price"],
        "badges": ["골드박스"] if is_gold else ["베스트"],
        "image": clean["image"],
        "url": clean["url"],
        "affiliate": True,
        "custom": False,
        "pick": False,
        "note": " · ".join(dict.fromkeys(p for p in note_parts if p)),
        "priceCheckedAt": now.strftime("%Y-%m-%d"),
        "priceSource": "쿠팡파트너스 Open API %s KST" % now.strftime("%Y-%m-%d %H:%M"),
        "apiSource": meta["key"],
        "apiRank": clean["rank"],
        "apiFetchedAt": now.isoformat(timespec="seconds"),
    }
    cat = CATEGORY_MAP.get(clean["category_name"])
    if cat:
        card["category"] = cat
    return card


# ------------------------------------------------------------------ 기존 카드 매칭
_VP_RE = re.compile(r"coupang\.com/vp/products/(\d+)(?:\?[^\s]*?itemId=(\d+))?")


def card_ids(card):
    """기존 쿠팡 카드에서 (productId, itemId)를 찾는다. 브랜드커넥트 카드는 note의 상품 URL에서 읽는다."""
    pid = str(card.get("product_id") or "").strip()
    iid = str(card.get("item_id") or "").strip()
    if not pid:
        match = _VP_RE.search(str(card.get("note") or ""))
        if match:
            pid = match.group(1)
            iid = iid or (match.group(2) or "")
    if not pid:
        card_id = str(card.get("id") or "")
        if card_id.startswith("coupang-") and card_id[len("coupang-"):].isdigit():
            pid = card_id[len("coupang-"):]
    return pid, iid


def prioritize_coupang(deals):
    """쿠팡 상품을 data/deals.json 배열 앞쪽으로 모은다(각 판매처 안의 상대 순서는 그대로)."""
    coupang = [d for d in deals if isinstance(d, dict) and d.get("shop") == "coupang"]
    others = [d for d in deals if not (isinstance(d, dict) and d.get("shop") == "coupang")]
    return coupang + others


def enrich_manual_card(card, clean, now):
    """기존 수기 카드 보강 — productId·itemId가 모두 같고 정가·할인율이 비어 있을 때만 판매가를 갱신한다."""
    old_price = card.get("price")
    old_price_num = old_price if isinstance(old_price, (int, float)) and not isinstance(old_price, bool) else None
    notes = []
    if old_price_num != clean["price"]:
        if old_price_num is not None:
            notes.append("이전 확인가 %s원" % format(int(old_price_num), ","))
        elif isinstance(old_price, str) and old_price.strip():
            notes.append("이전 표기 '%s'" % old_price.strip())
    card["price"] = clean["price"]
    card["priceCheckedAt"] = now.strftime("%Y-%m-%d")
    card["priceSource"] = "쿠팡파트너스 Open API %s KST — 판매가 %s원(정가·할인율은 API 미제공)" % (
        now.strftime("%Y-%m-%d %H:%M"), format(clean["price"], ",")
    ) + ((" · " + " · ".join(notes)) if notes else "")
    # 이후 실행에서 바로 매칭되도록 상품번호를 채워 둔다(원래 없던 경우만)
    card.setdefault("product_id", clean["product_id"])
    if clean["item_id"] and not card.get("item_id"):
        card["item_id"] = clean["item_id"]
    if clean["vendor_item_id"] and not card.get("vendor_item_id"):
        card["vendor_item_id"] = clean["vendor_item_id"]
    card["apiEnrichedAt"] = now.isoformat(timespec="seconds")


def main():
    parser = argparse.ArgumentParser(description="쿠팡파트너스 Open API 상품을 data/deals.json에 병합")
    parser.add_argument("--dry-run", action="store_true", help="deals.json을 쓰지 않고 결과만 출력")
    args = parser.parse_args()

    now = datetime.now(KST)
    iso = now.isoformat(timespec="seconds")

    with open(DEALS_PATH, "r", encoding="utf-8") as fp:
        data = json.load(fp)
    deals = data.get("deals") or []

    # 호출 계획: 골드박스 → 카테고리 베스트 순
    plan = [({"key": "goldbox", "label": "골드박스"}, GOLD_BOX_PATH, {"limit": GOLD_BOX_LIMIT})]
    for cid, label in BEST_CATEGORIES:
        plan.append(({"key": "bestcategories:" + cid, "label": label}, BEST_CATEGORY_PATH % cid,
                     {"limit": BEST_CATEGORY_LIMIT}))

    fetched = []  # (meta, raw item) — 우선순위 순서
    source_counts = []
    errors = []
    for idx, (meta, path, params) in enumerate(plan):
        try:
            result = api_get(path, params)
            rows = result if isinstance(result, list) else []
            if meta["key"] != "goldbox":
                rows = sorted(rows, key=lambda r: (r.get("rank") is None, r.get("rank") or 0))
            rows = [r for r in rows if isinstance(r, dict)]
            source_counts.append({"source": meta["key"], "count": len(rows)})
            for r in rows:
                fetched.append((meta, r))
            print("[조회] %-18s %3d건" % (meta["key"], len(rows)))
        except Exception as exc:  # noqa: BLE001
            errors.append("%s: %s" % (meta["key"], exc))
            print("[오류] %-18s %s" % (meta["key"], exc))
        if idx + 1 < len(plan):
            time.sleep(REQUEST_GAP_SEC)

    if not fetched:
        print("[실패] API에서 상품을 하나도 받지 못했습니다.")
        for err in errors:
            print("  -", err)
        return 1

    # 기존 쿠팡 카드 인덱스
    pid_index = {}
    for i, card in enumerate(deals):
        if not isinstance(card, dict) or card.get("shop") != "coupang":
            continue
        pid, iid = card_ids(card)
        if pid and pid not in pid_index:
            pid_index[pid] = (i, iid)

    added = updated = enriched = preserved = 0
    skipped = {}
    new_cards = []
    seen_pids = set()

    for meta, raw in fetched:
        clean, reason = validate(raw)
        if reason:
            skipped[reason] = skipped.get(reason, 0) + 1
            continue
        pid = clean["product_id"]
        if pid in seen_pids:
            skipped["중복"] = skipped.get("중복", 0) + 1
            continue
        seen_pids.add(pid)

        existing = pid_index.get(pid)
        if existing is not None:
            idx, existing_iid = existing
            card = deals[idx]
            # itemId가 양쪽 다 있고 다르면 다른 옵션 상품이므로 건드리지 않는다
            if existing_iid and clean["item_id"] and existing_iid != clean["item_id"]:
                skipped["itemId 불일치"] = skipped.get("itemId 불일치", 0) + 1
                continue

            is_manual = bool(card.get("custom")) or bool(card.get("priceManual")) or card.get("apiSource") is None
            if is_manual:
                price_bad = not (isinstance(card.get("price"), (int, float)) and not isinstance(card.get("price"), bool)
                                 and card.get("price") > 0)
                no_discount = card.get("originalPrice") in (None, 0) and card.get("discountRate") in (None, 0)
                if (price_bad or no_discount) and clean["item_id"] and existing_iid == clean["item_id"]:
                    changed = (card.get("price") != clean["price"]) or (not card.get("product_id"))
                    enrich_manual_card(card, clean, now)
                    if changed:
                        enriched += 1
                        print("[보강] %s | %s → %s원" % (card.get("id"), card.get("name"), format(clean["price"], ",")))
                    else:
                        preserved += 1
                else:
                    preserved += 1
                continue

            # API가 관리하는 카드: 최신 값으로 갱신(자리 유지)
            fresh = build_card(clean, meta, now)
            fresh["id"] = card.get("id") or fresh["id"]
            fresh["pick"] = bool(card.get("pick"))
            deals[idx] = fresh
            updated += 1
            continue

        card = build_card(clean, meta, now)
        new_cards.append(card)
        added += 1

    deals.extend(new_cards)
    deals = prioritize_coupang(deals)

    coupang_total = sum(1 for c in deals if isinstance(c, dict) and c.get("shop") == "coupang")
    toss_total = sum(1 for c in deals if isinstance(c, dict) and c.get("shop") == "toss")
    naver_total = sum(1 for c in deals if isinstance(c, dict) and c.get("shop") == "naver")
    affiliate_total = sum(1 for c in deals if isinstance(c, dict) and c.get("affiliate") is True)

    data["deals"] = deals
    data["updatedAt"] = iso
    stats = data.setdefault("stats", {})
    stats["tossTotal"] = toss_total
    stats["naverTotal"] = naver_total
    stats["coupangTotal"] = coupang_total
    stats["affiliateTotal"] = affiliate_total
    stats["coupangApi"] = {
        "updatedAt": iso,
        "sources": source_counts,
        "fetched": len(fetched),
        "uniqueValid": len(seen_pids),
        "added": added,
        "updated": updated,
        "enriched": enriched,
        "preservedExisting": preserved,
        "skipped": dict(sorted(skipped.items(), key=lambda kv: -kv[1])),
    }

    print("------------------------------------------------------------")
    print("API 수신 %d건 · 유효 고유 %d건" % (len(fetched), len(seen_pids)))
    print("신규 %d건 · 갱신 %d건 · 기존 수기 보강 %d건 · 기존 수기 보존 %d건" % (
        added, updated, enriched, preserved))
    if skipped:
        print("제외: " + ", ".join("%s %d" % (k, v) for k, v in skipped.items()))
    if errors:
        print("호출 오류: " + " / ".join(errors))
    print("전체 상품 %d개 (토스 %d · 쿠팡 %d · 네이버 %d) · updatedAt %s" % (
        len(deals), toss_total, coupang_total, naver_total, iso))

    if added or updated:
        sample = new_cards[:5]
        for card in sample:
            print("  예시: %s | %s | %s원" % (card["id"], card["name"][:40], format(card["price"], ",")))

    if args.dry_run:
        print("[dry-run] data/deals.json을 쓰지 않았습니다.")
        return 0

    tmp_path = DEALS_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
        fp.write("\n")
    os.replace(tmp_path, DEALS_PATH)
    print("[저장] %s" % DEALS_PATH)
    return 0


if __name__ == "__main__":
    sys.exit(main())
