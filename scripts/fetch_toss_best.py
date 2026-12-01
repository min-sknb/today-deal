#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
오늘특가 픽 — 매일 토스쇼핑 인기 BEST 전체를 **현기 님 토스쇼핑 쉐어링크**로 바꿔 갱신합니다.

노출 정책 (2026-12-01 변경)
- 수집원 https://todaydeal.brandkr.com/toss/best-selling/ (투데모아, 하루 여러 번 갱신)에서
  BEST 목록(20개)을 읽고, 각 상품의 토스 상품 ID(`tacaId`)로 토스 쉐어링크 Open API
  (`POST /openapi/links`)를 호출해 현기 님 추적 링크(`shortUrl`, https://toss.shopping/_m/... )를 발급합니다.
- 발급에 성공한 BEST 상품은 **전부** 사이트에 노출하고, 셀러·정책 제한 등으로 발급이 안 된 상품만 뺍니다
  (개수는 `stats.unlinkedBestCount`, 상품명은 로그에 남김).
- `data/share_links.json` 에 현기 님이 직접 넣은 링크(수기 추천픽)는 그대로 유지합니다.
  · 같은 상품이 그날 BEST 에 있으면 새 링크를 만들지 않고 그 링크를 그 카드에 붙입니다(중복 카드 방지).
  · BEST 밖 상품은 예전처럼 추천픽 카드로 남고, 상품 페이지에서 제목·별점·리뷰·이미지만 새로 읽습니다.
- 쿠팡·네이버 등 다른 판매처 상품(`shop != toss`)은 손대지 않고 그대로 유지합니다.
- index.html 의 토스쇼핑 특가 모음 배너 3종(오늘특가·신선식품·뷰티)은 정적 링크라 이 스크립트가 건드리지 않습니다.

링크 처리
- 투데모아의 '구매하기' 링크(/go/...)는 투데모아 제휴 키가 붙어 있어 쓰지 않습니다.
- 현기 님 쉐어링크(https://toss.shopping/_m/...)는 절대 덮어쓰지 않습니다.

보안
- Open API 키(`keys.json`)·토큰 캐시·발급 링크 캐시는 **공개 저장소 밖**(`../toss-openapi/`)에만 둡니다.
  저장소 안으로 복사하지 마세요. 경로는 환경변수 `TOSS_OPENAPI_DIR` / `TOSS_OPENAPI_KEYS` 로 바꿀 수 있습니다.
- 키가 없는 환경(예: GitHub Actions)에서는 링크 발급을 건너뛰고 share_links.json 상품만 갱신합니다.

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
import urllib.parse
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

# ---------------------------------------------------------------- 토스 쉐어링크 Open API
# 키·토큰·링크 캐시는 저장소 밖(work/toss-openapi)에 둔다. 절대 data/ 로 복사하지 말 것.
TOSS_DIR = os.path.abspath(
    os.environ.get("TOSS_OPENAPI_DIR", os.path.join(BASE_DIR, "..", "toss-openapi"))
)
KEYS_PATH = os.environ.get("TOSS_OPENAPI_KEYS", os.path.join(TOSS_DIR, "keys.json"))
TOKEN_CACHE_PATH = os.environ.get(
    "TOSS_OPENAPI_TOKEN_CACHE", os.path.join(TOSS_DIR, "token_cache.json")
)
LINK_CACHE_PATH = os.environ.get(
    "TOSS_OPENAPI_LINK_CACHE", os.path.join(TOSS_DIR, "link_cache.json")
)
TOSS_TOKEN_URL = "https://oauth2.cert.toss.im/token"
TOSS_LINK_URL = "https://sharelink.toss.im/openapi/links"
TOKEN_SAFETY_SEC = 120  # 만료 2분 전부터는 미리 새로 받는다


def _post(url, body, headers, timeout=25):
    req = urllib.request.Request(
        url, data=body, headers={"User-Agent": UA, **(headers or {})}, method="POST"
    )
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status, resp.read().decode("utf-8", "replace")
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read().decode("utf-8", "replace")
    except Exception as exc:  # noqa: BLE001
        return None, f"요청 실패: {exc}"


class TossLinkClient:
    """tacaId → 현기 님 쉐어링크(shortUrl) 발급기.

    - 액세스 토큰은 1시간짜리라 캐시에 남은 유효시간을 보고 만료 전에 자동 재발급한다.
    - 이미 발급한 tacaId 는 로컬 캐시에서 바로 돌려주고(API 호출·한도 절약),
      같은 tacaId 재호출은 토스가 같은 링크를 돌려주므로 안전하다.
    """

    def __init__(self, verbose=True):
        self.verbose = verbose
        self.keys = None
        self.token = None
        self.token_expires_at = 0
        self.links = {}
        self.issued = 0
        self.cached = 0
        self.failed = 0
        self._load_keys()
        self._load_link_cache()

    # -- 키·캐시 ---------------------------------------------------------
    def _load_keys(self):
        try:
            with open(KEYS_PATH, encoding="utf-8") as fp:
                keys = json.load(fp)
        except FileNotFoundError:
            self._log("쉐어링크 Open API 키가 없어 자동 링크 발급을 건너뜁니다")
            return
        except Exception as exc:  # noqa: BLE001
            self._log(f"쉐어링크 Open API 키를 읽지 못했습니다: {exc}")
            return
        if not (keys.get("access_key") and keys.get("secret_key") and keys.get("publisher_id")):
            self._log("keys.json 에 access_key/secret_key/publisher_id 가 없습니다")
            return
        self.keys = keys
        self._load_token_cache()

    def _load_token_cache(self):
        try:
            with open(TOKEN_CACHE_PATH, encoding="utf-8") as fp:
                cache = json.load(fp)
        except Exception:  # noqa: BLE001
            return
        tok = cache.get("access_token")
        try:
            expires_at = int(cache.get("saved_at") or 0) + int(cache.get("expires_in") or 0)
        except (TypeError, ValueError):
            expires_at = 0
        if tok and expires_at - TOKEN_SAFETY_SEC > time.time():
            self.token = tok
            self.token_expires_at = expires_at

    def _save_token_cache(self, token, expires_in):
        try:
            os.makedirs(os.path.dirname(TOKEN_CACHE_PATH), exist_ok=True)
            with open(TOKEN_CACHE_PATH, "w", encoding="utf-8") as fp:
                json.dump(
                    {"access_token": token, "saved_at": int(time.time()), "expires_in": expires_in},
                    fp,
                )
            os.chmod(TOKEN_CACHE_PATH, 0o600)
        except Exception as exc:  # noqa: BLE001
            self._log(f"토큰 캐시 저장 실패(무시하고 계속): {exc}")

    def _load_link_cache(self):
        try:
            with open(LINK_CACHE_PATH, encoding="utf-8") as fp:
                self.links = (json.load(fp) or {}).get("links") or {}
        except Exception:  # noqa: BLE001
            self.links = {}

    def save_link_cache(self):
        try:
            os.makedirs(os.path.dirname(LINK_CACHE_PATH), exist_ok=True)
            with open(LINK_CACHE_PATH, "w", encoding="utf-8") as fp:
                json.dump(
                    {"updatedAt": datetime.now(KST).isoformat(timespec="seconds"),
                     "links": self.links},
                    fp, ensure_ascii=False, indent=2, sort_keys=True)
                fp.write("\n")
            os.chmod(LINK_CACHE_PATH, 0o600)
        except Exception as exc:  # noqa: BLE001
            self._log(f"링크 캐시 저장 실패(무시하고 계속): {exc}")

    # -- 토큰 ------------------------------------------------------------
    def _ensure_token(self, force=False):
        if not force and self.token and self.token_expires_at - TOKEN_SAFETY_SEC > time.time():
            return self.token
        body = urllib.parse.urlencode(
            {
                "grant_type": "client_credentials",
                "client_id": self.keys["access_key"],
                "client_secret": self.keys["secret_key"],
                "scope": "sharelink:read sharelink:write",
            }
        ).encode()
        status, raw = _post(
            TOSS_TOKEN_URL, body, {"Content-Type": "application/x-www-form-urlencoded"}
        )
        try:
            payload = json.loads(raw)
        except Exception:  # noqa: BLE001
            self._log(f"[토큰] HTTP {status} 응답을 읽지 못했습니다: {str(raw)[:200]}")
            return None
        token = payload.get("access_token")
        if not token:
            self._log(f"[토큰] 발급 실패 HTTP {status}: {str(raw)[:200]}")
            return None
        self.token = token
        try:
            expires_in = int(payload.get("expires_in") or 3600)
        except (TypeError, ValueError):
            expires_in = 3600
        self.token_expires_at = int(time.time()) + expires_in
        self._save_token_cache(token, expires_in)
        self._log(f"[토큰] 새로 발급 (유효 {expires_in}초)")
        return token

    # -- 링크 발급 -------------------------------------------------------
    def _resolve_live_taca_id(self, taca_id):
        """상품 페이지에 박힌 현재 tacaId 를 읽는다.

        투데모아가 준 번호가 오래된 그룹 번호라 '상품 정보를 찾을 수 없습니다'로 거절될 때 쓴다.
        (예: 2560758099 → 페이지 안 실제 그룹 805182907)
        """
        try:
            page = http_get(f"https://toss.shopping/t/{taca_id}", timeout=20, retries=1)
        except Exception:  # noqa: BLE001
            return None
        hits = re.findall(r'"tacaId\\\\?":(\d+)', page) or re.findall(r'"tacaId":(\d+)', page)
        for hit in hits:
            if hit != str(taca_id):
                return hit
        return hits[0] if hits else None

    def _issue(self, key, token, payload_field, value):
        payload = {
            "landingType": "PRODUCT",
            "publisherId": self.keys["publisher_id"],
            payload_field: int(value),
        }
        return _post(
            TOSS_LINK_URL,
            json.dumps(payload).encode(),
            {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )

    def link_for(self, taca_id):
        """BEST 상품의 tacaId 로 쉐어링크를 얻는다. 실패하면 None."""
        if self.keys is None:
            return None
        key = str(taca_id).strip()
        if not key:
            return None
        hit = self.links.get(key)
        if hit and hit.get("shortUrl"):
            self.cached += 1
            return hit

        token = self._ensure_token()
        if not token:
            self.failed += 1
            return None

        status, raw = self._issue(key, token, "tacaId", key)
        body = self._parse(raw)
        success = body.get("success") if isinstance(body, dict) else None
        short_url = (success or {}).get("shortUrl") if isinstance(success, dict) else None
        reason = self._reason(body)

        # 오래된 그룹 번호로 거절되면 상품 페이지의 현재 tacaId 로 한 번 더 시도
        if not short_url and "상품 정보를 찾을 수 없습니다" in reason:
            live_id = self._resolve_live_taca_id(key)
            if live_id and live_id != key:
                self._log(f"[링크] tacaId {key} → 페이지 기준 {live_id} 로 재시도")
                status, raw = self._issue(live_id, token, "tacaId", live_id)
                body = self._parse(raw)
                success = body.get("success") if isinstance(body, dict) else None
                short_url = (success or {}).get("shortUrl") if isinstance(success, dict) else None
                reason = self._reason(body)
                if short_url:
                    key = live_id

        if status == 401:  # 토큰 만료 → 한 번만 새로 받아 재시도
            token = self._ensure_token(force=True)
            if token:
                status, raw = self._issue(key, token, "tacaId", key)
                body = self._parse(raw)
                success = body.get("success") if isinstance(body, dict) else None
                short_url = (success or {}).get("shortUrl") if isinstance(success, dict) else None
                reason = self._reason(body)

        if status == 200 and short_url:
            entry = {
                "shortUrl": short_url,
                "tacaId": key,
                "tacaItemId": success.get("tacaItemId"),
                "requestedTacaId": str(taca_id),
                "issuedAt": datetime.now(KST).isoformat(timespec="seconds"),
            }
            self.links[key] = entry
            self.links.setdefault(str(taca_id), entry)
            self.issued += 1
            return entry
        self.failed += 1
        self._log(f"[링크 실패] tacaId {key} HTTP {status} {reason or str(raw)[:160]}")
        return None

    @staticmethod
    def _parse(raw):
        try:
            return json.loads(raw)
        except Exception:  # noqa: BLE001
            return {}

    @staticmethod
    def _reason(body):
        if not isinstance(body, dict):
            return ""
        err = body.get("reason") or body.get("errorCode") or body.get("message") or ""
        if not err and isinstance(body.get("error"), dict):
            err = body["error"].get("reason") or body["error"].get("errorCode") or ""
        success = body.get("success")
        if not err and isinstance(success, dict):
            err = success.get("errorCode") or ""
        return err or ""

    def _log(self, message):
        if self.verbose:
            print(message, file=sys.stderr)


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


def previous_items(previous):
    return list(previous.get("deals") or []) + list(previous.get("hidden") or [])


def build_existing_links(previous):
    """share_links.json 의 수기 링크 + 이전 카드 정보(이름·수기 가격)를 묶는다."""
    prev_by_url = {
        (item.get("url") or "").strip(): item
        for item in previous_items(previous)
        if (item.get("url") or "").strip()
    }
    existing = []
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
        old = prev_by_url.get(url) or {}
        pid = str(link.get("product_id") or "").strip() or product_id_from(
            resolve_location(url)
        )
        existing.append(
            {
                "url": url,
                "product_id": pid or "",
                "name": old.get("name"),
                "note": old.get("note"),
                "link": link,
                "old": old,
            }
        )
    return existing


def manual_price(link, old):
    """share_links.json 에 적힌 가격(사람이 확인한 실제 판매가)을 카드에 옮긴다."""
    fields = {}
    if isinstance(link.get("price"), (int, float)):
        fields.update(
            priceManual=True,
            price=int(link["price"]),
            originalPrice=link.get("originalPrice"),
            discountRate=link.get("discountRate"),
        )
        if link.get("priceCheckedAt"):
            fields["priceCheckedAt"] = link["priceCheckedAt"]
    elif old.get("priceManual") and old.get("price") is not None:
        for key in (
            "priceManual",
            "price",
            "originalPrice",
            "discountRate",
            "priceCheckedAt",
        ):
            if key in old:
                fields[key] = old[key]
    return fields


# ---------------------------------------------------------------- 병합
def find_previous(idx, item):
    pid = str(item.get("product_id") or "").strip()
    if pid and ("pid", pid) in idx:
        return idx[("pid", pid)]
    name_key = normalize_name(item.get("name"))
    if name_key and ("name", name_key) in idx:
        return idx[("name", name_key)]
    return None


def build_previous_index(previous):
    idx = {}
    for item in previous_items(previous):
        pid = str(item.get("product_id") or "").strip()
        if pid:
            idx[("pid", pid)] = item
        name_key = normalize_name(item.get("name"))
        if name_key:
            idx[("name", name_key)] = item
    return idx


def build_deals(best_items, existing, previous, client):
    """BEST 전 상품을 쉐어링크 카드로 만든다. 링크를 못 받은 상품만 뺀다."""
    by_pid = {link["product_id"]: link for link in existing if link.get("product_id")}
    by_name = {
        normalize_name(link["name"]): link for link in existing if link.get("name")
    }
    prev_idx = build_previous_index(previous)

    deals, hidden, unlinked, used = [], [], [], set()
    linked_best = 0

    for item in best_items:  # BEST 순위 순서
        pid = str(item.get("product_id") or "").strip()
        name_key = normalize_name(item.get("name"))
        link = by_pid.get(pid) if pid else None
        if link is None and name_key:
            link = by_name.get(name_key)
        is_manual = link is not None

        if link is not None:
            url = link["url"]
            card_pid = link["product_id"] or pid
            used.add(id(link))
            cached = True
        else:
            entry = client.link_for(pid) if (client and pid) else None
            if not entry:
                unlinked.append(item)
                continue
            url = entry["shortUrl"]
            card_pid = str(entry.get("tacaId") or pid)
            cached = False

        card = dict(item)
        card.update(
            {
                "id": f"pick-{card_pid}" if is_manual else f"toss-{card_pid}",
                # 링크가 열리는 상품 번호를 그대로 둔다
                # (BEST 목록이 같은 이름의 다른 판매상품 번호로 잡히는 경우가 있음)
                "product_id": card_pid or pid,
                "name": item.get("name") or (link or {}).get("name"),
                "url": url,
                "affiliate": True,
                "custom": is_manual,
                "pick": is_manual,
                "rank": item.get("rank"),
                "badges": item.get("badges") or ([ "추천픽" ] if is_manual else []),
            }
        )
        if not is_manual:
            card["autoLink"] = True
            if cached:
                card["linkCached"] = True

        if is_manual:
            fields = manual_price(link["link"], link["old"])
            # BEST 값이 비어 있을 때만 수기 가격으로 메운다
            if card.get("price") is None and fields.get("price") is not None:
                card.update(fields)
            elif fields.get("priceManual") and card.get("price") is not None:
                # BEST 수집가가 있으면 그 값을 쓰되, 수기 확인 이력은 표시로 남긴다
                card["priceCheckedAt"] = fields.get("priceCheckedAt")
            for key in ("rating", "reviews", "image"):
                if not card.get(key) and link["old"].get(key):
                    card[key] = link["old"][key]
            if not card.get("note") and (link.get("note") or link["old"].get("note")):
                card["note"] = link.get("note") or link["old"].get("note")

        if card.get("hidden"):
            card.pop("hidden", None)
        deals.append(card)
        linked_best += 1

    # BEST 목록에 없는 수기 추천픽은 그대로 유지(상품 정보만 새로 읽는다)
    for link in existing:
        if id(link) in used:
            continue
        pid = link["product_id"]
        old = link["old"]
        card = {
            "id": f"pick-{pid or link['url'][-8:]}",
            "shop": "toss",
            "product_id": pid or None,
            "url": link["url"],
            "affiliate": True,
            "custom": True,
            "pick": True,
            "rank": None,
            "badges": old.get("badges") or ["추천픽"],
        }
        card.update(manual_price(link["link"], old))
        if old.get("hidden"):
            card["hidden"] = True
        if pid:
            try:
                meta = fetch_product_meta(pid)
                for key in ("name", "rating", "reviews", "image", "note"):
                    if meta.get(key):
                        card[key] = meta[key]
            except Exception as exc:  # noqa: BLE001
                print(f"[경고] 상품 정보 확인 실패 {pid}: {exc}", file=sys.stderr)
        for key in ("name", "note"):
            if not card.get(key) and old.get(key):
                card[key] = old[key]
        if not card.get("name"):
            print(
                f"[경고] 상품명을 확인하지 못했습니다: {link['url']} — 카드가 표시되지 않을 수 있습니다.",
                file=sys.stderr,
            )
        card.setdefault("price", None)
        card.setdefault("originalPrice", None)
        card.setdefault("discountRate", None)
        deals.append(card)
        print(f"[수기 추천픽] {card.get('name') or pid} ← {link['url']}")

    # 숨김 처리(이전에 수기로 숨긴 상품)는 그대로 존중
    visible = []
    for item in deals:
        prev = find_previous(prev_idx, item)
        if (prev and prev.get("hidden")) or item.get("hidden"):
            item.pop("hidden", None)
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

    auto = [item for item in visible if item.get("autoLink")]
    manual_in_best = [item for item in visible if item.get("pick") and item.get("rank")]
    stats = {
        "bestTotal": len(best_items),
        "bestLinked": linked_best,
        "unlinkedBestCount": len(unlinked),
        "autoLinkedCount": len(auto),
        "manualInBestCount": len(manual_in_best),
        "tossTotal": len([item for item in visible if item.get("shop") == "toss"]),
        "affiliateTotal": len(visible),
    }
    if client:
        stats["linkApi"] = {
            "issued": client.issued,
            "cached": client.cached,
            "failed": client.failed,
        }
    return visible, hidden, stats, unlinked


def main():
    parser = argparse.ArgumentParser(description="토스쇼핑 BEST 전체를 쉐어링크로 바꿔 갱신")
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 출력")
    parser.add_argument(
        "--no-links", action="store_true", help="쉐어링크 발급 없이 share_links.json 상품만 갱신"
    )
    args = parser.parse_args()

    previous = {}
    if os.path.exists(DEALS_PATH):
        with open(DEALS_PATH, encoding="utf-8") as fp:
            previous = json.load(fp)

    client = None if args.no_links else TossLinkClient(verbose=True)

    best_items, source_updated = fetch_best_selling()
    existing = build_existing_links(previous)
    if not existing and client is None:
        raise RuntimeError(
            "쉐어링크 발급도, data/share_links.json 수기 링크도 없습니다. 노출할 상품이 없어 갱신을 중단합니다."
        )

    deals, hidden, stats, unlinked = build_deals(best_items, existing, previous, client)
    if client:
        client.save_link_cache()

    print(
        f"[노출] 상품 {stats['affiliateTotal']}개 (토스쇼핑 {stats['tossTotal']}개 · "
        f"BEST 자동링크 {stats.get('autoLinkedCount', 0)}개 · "
        f"BEST 안 수기 추천픽 {stats.get('manualInBestCount', 0)}개)"
    )
    if client:
        print(
            f"[쉐어링크] 새 발급 {client.issued} · 캐시 재사용 {client.cached} · 실패 {client.failed}"
        )
    if unlinked:
        print(f"[참고] 링크를 받지 못해 뺀 BEST {len(unlinked)}개")
        for item in unlinked:
            print(f"   - {item['rank']}위 {item['name']} (tacaId {item.get('product_id')})")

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
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:6000])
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
