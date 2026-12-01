#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
오늘특가 픽 — 매일 토스쇼핑 인기 BEST 목록을 확인해 **현기 님 제휴 링크가 연결된 상품만** 갱신합니다.

노출 정책 (2026-12-01 변경)
- 사이트에 나가는 상품은 data/share_links.json 의 현기 님 토스쇼핑 쉐어(제휴)링크 상품뿐입니다.
  · 앞으로 링크를 추가하면 다음 갱신 때 자동으로 카드가 생깁니다.
  · 쿠팡파트너스·네이버 등 다른 판매처 상품(shop != toss)은 손대지 않고 그대로 유지합니다.
- 수집원 https://todaydeal.brandkr.com/toss/best-selling/ (투데모아, 매일 07:00 갱신)에서
  BEST 20개를 읽어, 제휴 상품과 같은 상품이 목록에 있으면 그 카드의
  가격·할인율·순위·별점·리뷰·썸네일을 최신 값으로 덮어씁니다.
- 제휴 링크가 없는 일반 BEST 상품은 사이트에 넣지 않습니다.
  개수(unlinkedBestCount)와 상품명만 로그·stats 에 내부 참고용으로 남깁니다.
- 제휴 상품이 그날 BEST 목록에 없으면 카드는 그대로 두고, 상품 페이지(toss.shopping/t/<번호>)의
  제목·별점·리뷰·이미지만 새로 읽습니다. 가격은 앱에서만 보이므로 지어내지 않고 비워 둡니다.

링크 처리
- 투데모아의 '구매하기' 링크(/go/...)는 투데모아 제휴 키가 붙어 있어 쓰지 않습니다.
- 현기 님 쉐어링크(https://toss.shopping/_m/...)는 절대 덮어쓰지 않습니다.

외부 라이브러리 없이 파이썬 표준 라이브러리만 사용합니다(GitHub Actions 기본 환경에서 바로 실행).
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


def normalize_name(name):
    return re.sub(r"\s+", "", name or "")


# ---------------------------------------------------------------- 수집: BEST 목록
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


# ---------------------------------------------------------------- 수집: 제휴 상품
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


def build_picks(previous_items):
    """쉐어링크 → 제휴 상품 카드. 링크 주소는 그대로 두고 상품 정보만 새로 읽는다."""
    prev_by_url = {
        (item.get("url") or "").strip(): item
        for item in previous_items
        if (item.get("url") or "").strip()
    }
    picks = []
    for link in load_share_links():
        url = (link.get("url") or "").strip()
        if not url:
            continue
        if "toss.shopping" not in url and "toss.im" not in url:
            print(
                f"[건너뜀] 토스쇼핑 링크가 아님: {url} — "
                "다른 판매처 제휴 상품은 data/deals.json 에 직접 추가하세요.",
                file=sys.stderr,
            )
            continue
        pid = str(link.get("product_id") or "").strip() or product_id_from(
            resolve_location(url)
        )
        old = prev_by_url.get(url) or {}
        item = {
            "id": f"pick-{pid or url[-8:]}",
            "shop": "toss",
            "product_id": pid or None,
            "url": url,
            "affiliate": True,
            "custom": True,
            "pick": True,
            "rank": None,
            "badges": old.get("badges") or ["추천픽"],
        }
        if old.get("hidden"):
            item["hidden"] = True
        # 수기로 넣은 가격만 유지한다(자동 수집값은 BEST 목록에서 새로 채우므로 여기서 이어받지 않음)
        if old.get("priceManual"):
            for key in (
                "priceManual",
                "price",
                "originalPrice",
                "discountRate",
                "priceCheckedAt",
            ):
                if key in old:
                    item[key] = old[key]
        # share_links.json 에 적어 둔 가격이 있으면 그 값을 우선한다(사람이 확인한 실제 판매가)
        if isinstance(link.get("price"), (int, float)):
            item["priceManual"] = True
            item["price"] = int(link["price"])
            item["originalPrice"] = link.get("originalPrice")
            item["discountRate"] = link.get("discountRate")
            if link.get("priceCheckedAt"):
                item["priceCheckedAt"] = link["priceCheckedAt"]
        if pid:
            try:
                meta = fetch_product_meta(pid)
                for key in ("name", "rating", "reviews", "image", "note"):
                    if meta.get(key):
                        item[key] = meta[key]
            except Exception as exc:  # noqa: BLE001
                print(f"[경고] 상품 정보 확인 실패 {pid}: {exc}", file=sys.stderr)
        for key, value in old.items():
            if key in ("name", "note") and not item.get(key):
                item[key] = value
        item.setdefault("name", old.get("name"))
        if not item.get("name"):
            print(
                f"[경고] 상품명을 확인하지 못했습니다: {url} — 카드가 표시되지 않을 수 있습니다.",
                file=sys.stderr,
            )
        item.setdefault("price", None)
        item.setdefault("originalPrice", None)
        item.setdefault("discountRate", None)
        picks.append(item)
        print(f"[제휴] {item.get('name') or pid} ← {url}")
    return picks


# ---------------------------------------------------------------- 병합
def pick_index(picks):
    """제휴 상품을 상품번호/상품명으로 찾을 수 있게 색인한다."""
    by_pid, by_name = {}, {}
    for pick in picks:
        pid = str(pick.get("product_id") or "").strip()
        if pid:
            by_pid[pid] = pick
        name_key = normalize_name(pick.get("name"))
        if name_key:
            by_name[name_key] = pick
    return by_pid, by_name


def previous_index(previous):
    idx = {}
    for item in (previous.get("deals") or []) + (previous.get("hidden") or []):
        pid = str(item.get("product_id") or "").strip()
        if pid:
            idx[("pid", pid)] = item
        name_key = normalize_name(item.get("name"))
        if name_key:
            idx[("name", name_key)] = item
    return idx


def find_previous(idx, item):
    pid = str(item.get("product_id") or "").strip()
    if pid and ("pid", pid) in idx:
        return idx[("pid", pid)]
    name_key = normalize_name(item.get("name"))
    if name_key and ("name", name_key) in idx:
        return idx[("name", name_key)]
    return None


def build_deals(best_items, picks, previous):
    """제휴 링크 상품만 남긴다. BEST 는 가격·순위 등 최신 값을 채우는 데만 쓴다."""
    by_pid, by_name = pick_index(picks)
    prev_idx = previous_index(previous)

    deals, hidden, matched = [], [], set()
    unlinked = []

    for item in best_items:  # BEST 순위 순서
        pid = str(item.get("product_id") or "").strip()
        name_key = normalize_name(item.get("name"))
        pick = by_pid.get(pid) if pid else None
        if pick is None:
            pick = by_name.get(name_key)
        if pick is None:
            unlinked.append(item)
            continue

        card = dict(item)
        card.update(
            {
                "id": pick["id"],
                # 상품번호는 현기 님 쉐어링크가 열리는 상품을 그대로 둔다
                # (BEST 목록이 같은 이름의 다른 판매상품 번호로 잡히는 경우가 있음)
                "product_id": pick.get("product_id") or pid,
                "name": item.get("name") or pick.get("name"),
                "url": pick["url"],
                "affiliate": True,
                "custom": True,
                "pick": True,
                "rank": item.get("rank"),
                "badges": item.get("badges") or ["추천픽"],
            }
        )
        if pick.get("note"):
            card["note"] = pick["note"]
        elif item.get("note"):
            card["note"] = item["note"]
        # 이미지·별점·리뷰는 BEST 값이 있으면 BEST, 없으면 상품 페이지 값
        for key in ("rating", "reviews", "image"):
            if not card.get(key) and pick.get(key):
                card[key] = pick[key]
        # BEST 목록에 가격이 없을 때만 확인해 둔 가격으로 메운다
        # (BEST 값이 있으면 그날 수집가를 그대로 쓰고, 없으면 빈칸 대신 수기 가격을 노출)
        if card.get("price") is None and pick.get("price") is not None:
            for key in (
                "price",
                "originalPrice",
                "discountRate",
                "priceManual",
                "priceCheckedAt",
            ):
                if key in pick:
                    card[key] = pick[key]
        matched.add(pick["id"])
        deals.append(card)

    for pick in picks:  # BEST 목록에 없는 제휴 상품
        if pick["id"] in matched:
            continue
        card = dict(pick)
        prev = find_previous(prev_idx, card)
        if prev and prev.get("priceManual") and prev.get("price") is not None:
            for key in ("price", "originalPrice", "discountRate", "priceManual"):
                if key in prev:
                    card[key] = prev[key]
        card["rank"] = None
        card["badges"] = card.get("badges") or ["추천픽"]
        deals.append(card)

    # 수기로 숨긴 상품은 목록에서 빼고 hidden 에 보존
    visible = []
    for item in deals:
        prev = find_previous(prev_idx, item)
        if (prev and prev.get("hidden")) or item.get("hidden"):
            hidden.append(item)
        else:
            visible.append(item)

    # 토스쇼핑 이외 판매처(쿠팡·네이버 등)의 제휴 상품은 직접 넣은 항목을 그대로 유지
    keep_shops = [
        item
        for item in (previous.get("deals") or [])
        if item.get("shop") and item.get("shop") != "toss" and item.get("affiliate")
    ]
    if keep_shops:
        print(f"[유지] 다른 판매처 제휴 상품 {len(keep_shops)}개")
    visible.extend(keep_shops)

    stats = {
        "bestTotal": len(best_items),
        "bestLinked": len(matched),
        "unlinkedBestCount": len(unlinked),
        "tossTotal": len([item for item in visible if item.get("shop") == "toss"]),
        "affiliateTotal": len(visible),
    }
    return visible, hidden, stats, unlinked


def main():
    parser = argparse.ArgumentParser(description="제휴 링크 상품만 골라 갱신")
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 출력")
    args = parser.parse_args()

    previous = {}
    if os.path.exists(DEALS_PATH):
        with open(DEALS_PATH, encoding="utf-8") as fp:
            previous = json.load(fp)

    best_items, source_updated = fetch_best_selling()
    picks = build_picks(
        list(previous.get("deals") or []) + list(previous.get("hidden") or [])
    )
    if not picks:
        raise RuntimeError(
            "data/share_links.json 에 제휴 링크가 없습니다. 노출할 상품이 없어 갱신을 중단합니다."
        )

    deals, hidden, stats, unlinked = build_deals(best_items, picks, previous)

    print(
        f"[노출] 제휴 링크 상품 {stats['affiliateTotal']}개 "
        f"(토스쇼핑 {stats['tossTotal']}개 · BEST 매칭 {stats['bestLinked']}개)"
    )
    if unlinked:
        print(f"[참고] 제휴 링크 없는 BEST {len(unlinked)}개는 노출하지 않음")
        for item in unlinked[:5]:
            print(f"   - {item['rank']}위 {item['name']}")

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
        "policy": "affiliate_only",
        "source": {
            "name": "투데모아 토스쇼핑 인기 BEST",
            "url": SOURCE_URL,
            "sourceUpdatedAt": source_updated,
        },
        "stats": stats,
        "shops": shops,
        "deals": deals,
        "hidden": hidden,
    }

    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:4000])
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
