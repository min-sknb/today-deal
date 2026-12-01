#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
오늘특가 픽 — 매일 토스쇼핑 인기 BEST 목록을 받아 data/deals.json 을 갱신합니다.

- 수집원: https://todaydeal.brandkr.com/toss/best-selling/ (투데모아, 매일 07:00 갱신)
  · 상품명·할인가·정가·할인율·배지·별점·리뷰 수·썸네일을 그대로 가져옵니다.
  · '구매하기' 링크는 투데모아의 제휴 리다이렉트(/go/...)이므로 쓰지 않고,
    상품 고유 번호(toss.shopping/t/<id>)로 바꿔 제휴 수수료가 엉뚱한 곳에 가지 않게 합니다.
- 현기 님 토스쇼핑 쉐어링크(data/share_links.json)는 절대 덮어쓰지 않습니다.
  · 링크 상품이 BEST 목록에 들어오면 그 상품 카드에 쉐어링크를 그대로 붙입니다.
  · 목록에 없으면 '추천픽' 카드로 따로 남깁니다(가격은 지어내지 않고 비워 둠).
- 외부 라이브러리 없이 파이썬 표준 라이브러리만 사용합니다(GitHub Actions 기본 환경에서 바로 실행).
"""

import argparse
import html
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DEALS_PATH = os.path.join(DATA_DIR, "deals.json")
SHARE_PATH = os.path.join(DATA_DIR, "share_links.json")

SOURCE_URL = "https://todaydeal.brandkr.com/toss/best-selling/"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
KST = timezone(timedelta(hours=9))


# ---------------------------------------------------------------- HTTP 도우미
def http_get(url, timeout=30, retries=3):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001 - 재시도 후 마지막 오류만 올린다
            last = exc
            time.sleep(1.5 * (attempt + 1))
    raise RuntimeError(f"요청 실패: {url} ({last})")


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


def resolve_location(url):
    """리다이렉트를 따라가지 않고 Location 헤더만 읽는다."""
    opener = urllib.request.build_opener(_NoRedirect)
    try:
        opener.open(
            urllib.request.Request(url, headers={"User-Agent": UA}), timeout=20
        )
        return None
    except urllib.error.HTTPError as exc:
        return exc.headers.get("Location")
    except Exception:  # noqa: BLE001
        return None


def product_id_from(url):
    """https://toss.shopping/t/2533572257?k=... → '2533572257'"""
    m = re.search(r"/t/(\d+)", url or "")
    return m.group(1) if m else None


def official_url(product_id):
    return f"https://toss.shopping/t/{product_id}" if product_id else ""


def to_int(text):
    if not text:
        return None
    digits = re.sub(r"[^0-9]", "", text)
    return int(digits) if digits else None


# ---------------------------------------------------------------- 수집
def fetch_best_selling():
    page = http_get(SOURCE_URL)

    updated = None
    m = re.search(r"최종 업데이트\s*([0-9]{4}\.[0-9]{2}\.[0-9]{2}\s*[0-9]{2}:[0-9]{2})", page)
    if m:
        updated = m.group(1) + " KST"

    cards = re.findall(r'<article class="product-card">(.*?)</article>', page, re.S)
    if not cards:
        raise RuntimeError("상품 카드를 찾지 못했습니다. 페이지 구조가 바뀌었는지 확인하세요.")

    ld_entries = []
    ld_raw = re.findall(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    for block in ld_raw:
        try:
            data = json.loads(block)
        except json.JSONDecodeError:
            continue
        if isinstance(data, dict) and data.get("@type") == "CollectionPage":
            ld_entries = (
                data.get("mainEntity", {}).get("itemListElement", []) or []
            )
    ld_by_pos = {}
    for entry in ld_entries:
        item = entry.get("item", {})
        ld_by_pos[entry.get("position")] = item

    items = []
    for idx, card in enumerate(cards, start=1):
        def grab(pattern):
            hit = re.search(pattern, card, re.S)
            return html.unescape(hit.group(1)).strip() if hit else None

        name = grab(r'<h3 class="product-name">(.*?)</h3>')
        if not name:
            continue
        rating_match = re.search(
            r'<p class="rating">.*?</span>\s*([0-9.]+)\s*·\s*리뷰\s*([0-9,]+)', card, re.S
        )
        ld_item = ld_by_pos.get(idx, {})
        share_url = ld_item.get("url") or ""
        pid = product_id_from(resolve_location(share_url)) if share_url else None

        items.append(
            {
                "id": f"toss-{pid}" if pid else f"toss-rank-{idx}",
                "shop": "toss",
                "product_id": pid,
                "name": name,
                "price": to_int(grab(r'<strong class="sale-price">(.*?)</strong>')),
                "originalPrice": to_int(grab(r'<span class="original-price">(.*?)</span>')),
                "discountRate": to_int(grab(r'<span class="discount-badge">(.*?)</span>')),
                "badges": [
                    html.unescape(b).strip()
                    for b in re.findall(r'<span class="promotion-badge">(.*?)</span>', card)
                ],
                "rating": float(rating_match.group(1)) if rating_match else None,
                "reviews": to_int(rating_match.group(2)) if rating_match else None,
                "image": grab(r'<img class="product-image" src="(.*?)"'),
                "url": official_url(pid) or share_url,
                "affiliate": False,
                "custom": False,
                "pick": False,
                "rank": idx,
            }
        )
    print(f"[수집] BEST 상품 {len(items)}개 (원본 갱신 {updated or '표시 없음'})")
    return items, updated


def fetch_product_meta(product_id):
    """상품 페이지의 구조화 데이터에서 이름·별점·리뷰·이미지를 읽는다(가격은 앱 전용이라 없음)."""
    page = http_get(f"https://toss.shopping/t/{product_id}", timeout=25, retries=2)
    meta = {}
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    if m:
        try:
            ld = json.loads(m.group(1))
        except json.JSONDecodeError:
            ld = {}
        if ld.get("name"):
            meta["name"] = ld["name"]
        rating = ld.get("aggregateRating") or {}
        if rating.get("ratingValue"):
            meta["rating"] = float(rating["ratingValue"])
        if rating.get("reviewCount"):
            meta["reviews"] = int(rating["reviewCount"])
        images = ld.get("image")
        if isinstance(images, list) and images:
            meta["image"] = images[0]
        elif isinstance(images, str):
            meta["image"] = images
        desc = ld.get("description") or ""
        rank_match = re.search(r"([가-힣A-Za-z0-9·\s]+?\d+위)", desc)
        if rank_match:
            meta["note"] = rank_match.group(1).strip()
    return meta


def load_share_links():
    if not os.path.exists(SHARE_PATH):
        return []
    with open(SHARE_PATH, encoding="utf-8") as fp:
        payload = json.load(fp)
    return payload.get("links", []) if isinstance(payload, dict) else payload


def build_picks(existing_picks):
    """쉐어링크 → 추천픽 아이템. 기존 카드의 수기 값(url·가격·문구)은 보존한다."""
    picks = []
    for link in load_share_links():
        url = (link.get("url") or "").strip()
        if not url:
            continue
        pid = str(link.get("product_id") or "").strip() or product_id_from(
            resolve_location(url)
        )
        old = next(
            (p for p in existing_picks if url and p.get("url") == url), None
        )
        item = dict(old) if old else {}
        item.update(
            {
                "id": f"pick-{pid or url[-8:]}",
                "shop": "toss",
                "product_id": pid,
                "url": url,
                "affiliate": True,
                "custom": True,
                "pick": True,
                "rank": None,
                "badges": item.get("badges") or ["추천픽"],
            }
        )
        if pid:
            try:
                meta = fetch_product_meta(pid)
                for key in ("name", "rating", "reviews", "image"):
                    if meta.get(key):
                        item[key] = meta[key]
                if meta.get("note") and not old:
                    item.setdefault("note", meta["note"])
            except Exception as exc:  # noqa: BLE001
                print(f"[경고] 상품 정보 확인 실패 {pid}: {exc}", file=sys.stderr)
        item.setdefault("price", None)
        item.setdefault("originalPrice", None)
        item.setdefault("discountRate", None)
        picks.append(item)
        print(f"[추천픽] {item.get('name') or pid} ← {url}")
    return picks


def merge(best_items, picks, previous):
    """이전 파일의 수기 설정(쉐어링크·숨김·메모·가격)을 새 목록에 옮긴다."""
    prev_by_pid = {}
    for item in previous.get("deals", []):
        pid = str(item.get("product_id") or "")
        if pid:
            prev_by_pid[pid] = item

    pick_by_pid = {str(p.get("product_id")): p for p in picks if p.get("product_id")}
    merged = []
    used_picks = set()

    for item in best_items:
        pid = str(item.get("product_id") or "")
        prev = prev_by_pid.get(pid)
        pick = pick_by_pid.get(pid)
        if pick:  # 내 쉐어링크 상품이 BEST 목록에 들어온 경우
            item["url"] = pick["url"]
            item["affiliate"] = True
            item["custom"] = True
            item["pick"] = True
            for key in ("note", "price", "originalPrice", "discountRate"):
                if pick.get(key) not in (None, ""):
                    item[key] = pick[key]
            used_picks.add(pid)
        if prev:
            # 직접 고친 값은 유지 (쉐어링크 교체·숨김·메모)
            for key in ("url", "affiliate", "custom", "note", "hidden"):
                if key in prev:
                    if prev.get("custom") or prev.get("affiliate"):
                        item[key] = prev[key]
                    elif key in ("note", "hidden") and prev.get(key) not in (None, ""):
                        item[key] = prev[key]
            if prev.get("hidden"):
                item["hidden"] = True
        merged.append(item)

    for pick in picks:
        pid = str(pick.get("product_id") or "")
        if pid and pid in used_picks:
            continue
        merged.append(pick)

    # 토스쇼핑 이외 판매처(쿠팡·네이버 등)는 직접 넣은 항목을 그대로 유지한다
    keep_shops = [
        item
        for item in previous.get("deals", [])
        if item.get("shop") and item.get("shop") != "toss"
    ]
    if keep_shops:
        print(f"[유지] 다른 판매처 상품 {len(keep_shops)}개")
    merged.extend(keep_shops)

    # 숨김 처리된 상품은 목록에서 빼되 데이터는 남긴다
    return [item for item in merged if not item.get("hidden")], [
        item for item in merged if item.get("hidden")
    ]


def main():
    parser = argparse.ArgumentParser(description="토스쇼핑 인기 BEST 갱신")
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 출력")
    args = parser.parse_args()

    previous = {}
    if os.path.exists(DEALS_PATH):
        with open(DEALS_PATH, encoding="utf-8") as fp:
            previous = json.load(fp)
    previous_picks = [
        item for item in previous.get("deals", []) if item.get("pick")
    ]

    best_items, source_updated = fetch_best_selling()
    picks = build_picks(previous_picks)
    deals, hidden = merge(best_items, picks, previous)

    shops = previous.get("shops") or {}
    shops.setdefault("toss", {"label": "토스쇼핑", "enabled": True})
    shops.setdefault(
        "coupang",
        {
            "label": "쿠팡",
            "enabled": False,
            "emptyTitle": "쿠팡 특가를 준비하고 있어요",
            "emptyText": "쿠팡파트너스 상품이 연결되면 이 자리에 바로 표시됩니다.",
        },
    )
    shops.setdefault(
        "naver",
        {
            "label": "네이버",
            "enabled": False,
            "emptyTitle": "네이버 특가를 준비하고 있어요",
            "emptyText": "네이버 쇼핑 커넥트 상품이 연결되면 이 자리에 바로 표시됩니다.",
        },
    )

    payload = {
        "updatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "source": {
            "name": "투데모아 토스쇼핑 인기 BEST",
            "url": SOURCE_URL,
            "sourceUpdatedAt": source_updated,
        },
        "shops": shops,
        "deals": deals,
        "hidden": hidden,
    }

    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:3000])
        return

    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_path = DEALS_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)
        fp.write("\n")
    os.replace(tmp_path, DEALS_PATH)
    print(f"[완료] {DEALS_PATH} · 상품 {len(deals)}개 (숨김 {len(hidden)}개)")


if __name__ == "__main__":
    main()
