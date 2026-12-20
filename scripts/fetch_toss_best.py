#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""오늘특가 픽 — 매일 투데모아 토스쇼핑 목록 5종을 **현기 님 토스쇼핑 쉐어링크**로 바꿔 갱신합니다.

노출 정책 (2026-12-01, 5개 코너 전체로 확대)
- 수집원 https://todaydeal.brandkr.com/toss/ 의 5개 목록을 모두 읽습니다.
    /toss/epic-deal/ 선착순특가 · /toss/today-deal/ 오늘특가 · /toss/best-selling/ 인기 BEST
    /toss/good-price/ 가격혜택 · /toss/td-pick/ TD PICK
  (목록마다 상품 카드 20개, 하루에도 여러 번 갱신)
- 같은 상품이 여러 코너에 있으면 한 번만 노출하고, 먼저 나온 코너(선착순특가 → 오늘특가 →
  인기 BEST → 가격혜택 → TD PICK)를 대표 코너로 삼아 카드 배지에 그 이름을 답니다.
  나머지 코너는 `alsoIn` 에 남깁니다.
- 각 상품은 토스 상품 ID(`tacaId`)로 토스 쉐어링크 Open API(`POST /openapi/links`)를 호출해
  현기 님 추적 링크(`shortUrl`, https://toss.shopping/_m/... )를 발급합니다.
- 발급에 성공한 상품은 **전부** 사이트에 노출하고, 셀러·정책 제한 등으로 발급이 안 된 상품만 뺍니다
  (개수는 `stats.unlinkedCount`, 상품명은 로그에 남김).
- `data/share_links.json` 에 현기 님이 직접 넣은 링크(수기 추천픽)는 그대로 유지합니다.
  · 같은 상품이 오늘 목록에 있으면 새 링크를 만들지 않고 그 링크를 그 카드에 붙입니다(중복 카드 방지).
  · 목록 밖 상품은 예전처럼 추천픽 카드로 남고, 상품 페이지에서 제목·별점·리뷰·이미지만 새로 읽습니다.
- 쿠팡·네이버 등 다른 판매처 상품(`shop != toss`)은 손대지 않고 그대로 유지합니다.
- index.html 의 토스쇼핑 특가 모음 배너 3종(오늘특가·신선식품·뷰티)은 정적 링크라 이 스크립트가 건드리지 않습니다.
- 이전에 숨긴 상품(`hidden`)은 계속 숨깁니다.

링크 처리
- 투데모아의 '구매하기' 링크(/go/...)는 투데모아 제휴 키가 붙어 있어 쓰지 않습니다.
  구조화 데이터의 URL 로 리다이렉트만 따라가 상품번호를 확인합니다.
- 현기 님 쉐어링크(https://toss.shopping/_m/...)는 절대 덮어쓰지 않습니다.

보안
- Open API 키(`keys.json`)·토큰 캐시·발급 링크 캐시는 **공개 저장소 밖**(`../toss-openapi/`)에만 둡니다.
  저장소 안으로 복사하지 마세요. 경로는 환경변수 `TOSS_OPENAPI_DIR` / `TOSS_OPENAPI_KEYS` 로 바꿀 수 있습니다.
- 키가 없는 환경(예: GitHub Actions)에서는 링크 발급을 건너뛰고 share_links.json 상품만 갱신합니다.

외부 라이브러리 없이 파이썬 표준 라이브러리만 사용합니다(GitHub Actions 기본 환경에서 바로 실행).
"""

import argparse
import concurrent.futures
import html
import json
import os
import re
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import collect_sources  # noqa: E402  (같은 폴더의 수집 모듈)

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DATA_DIR = os.path.join(BASE_DIR, "data")
DEALS_PATH = os.path.join(DATA_DIR, "deals.json")
SHARE_PATH = os.path.join(DATA_DIR, "share_links.json")

SOURCE_NAME = "투데모아 토스쇼핑 목록 5종"
SOURCE_URL = "https://todaydeal.brandkr.com/toss/"
UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)
KST = timezone(timedelta(hours=9))
TOSS_HOSTS = ("toss.shopping", "toss.im")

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

DEFAULT_SHOPS = {
    "toss": {"label": "토스쇼핑", "enabled": True},
    "coupang": {
        "label": "쿠팡",
        "enabled": False,
        "emptyTitle": "쿠팡 특가를 준비하고 있어요",
        "emptyText": "쿠팡파트너스 상품이 연결되면 이 자리에 바로 표시됩니다.",
    },
    "naver": {
        "label": "네이버",
        "enabled": False,
        "emptyTitle": "네이버 특가를 준비하고 있어요",
        "emptyText": "네이버 쇼핑 커넥트 상품이 연결되면 이 자리에 바로 표시됩니다.",
    },
}

ERROR_HINTS = {
    "SHARELINK_OPENAPI_ACCESS_DENIED": (
        "출발지 IP가 토스에 등록되지 않았습니다. 토스 쉐어링크 어드민(연동 → API 키)의 출발지 IP를 확인하세요."
    ),
    "SHARELINK_OPENAPI_QUOTA_EXCEEDED": "오늘 링크 발급 한도를 모두 썼습니다(자정 KST에 초기화).",
}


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
    - 5개 코너를 한꺼번에 처리하므로 여러 스레드에서 호출해도 안전하도록 잠금을 쓴다.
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
        self.failures = []
        self._lock = threading.Lock()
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

    def configured(self):
        return self.keys is not None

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
        with self._lock:
            if not force and self.token and self.token_expires_at - TOKEN_SAFETY_SEC > time.time():
                return self.token
            if not self.configured():
                return None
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
        """
        try:
            page = collect_sources.fetch_text(f"https://toss.shopping/t/{taca_id}", timeout=20, retries=1)
        except Exception:  # noqa: BLE001
            return None
        hits = re.findall(r'"tacaId\\\\?":(\d+)', page) or re.findall(r'"tacaId":(\d+)', page)
        for hit in hits:
            if hit != str(taca_id):
                return hit
        return hits[0] if hits else None

    def _issue(self, key, token, value):
        payload = {
            "landingType": "PRODUCT",
            "publisherId": self.keys["publisher_id"],
            "tacaId": int(value),
        }
        return _post(
            TOSS_LINK_URL,
            json.dumps(payload).encode(),
            {"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )

    def link_for(self, taca_id):
        """상품의 tacaId 로 쉐어링크를 얻는다. 실패하면 None."""
        if self.keys is None:
            return None
        key = str(taca_id or "").strip()
        if not key:
            return None
        hit = self.links.get(key)
        if hit and hit.get("shortUrl"):
            with self._lock:
                self.cached += 1
            return dict(hit, fromCache=True)

        token = self._ensure_token()
        if not token:
            with self._lock:
                self.failed += 1
            return None

        status, raw = self._issue(key, token, key)
        body = self._parse(raw)
        success = body.get("success") if isinstance(body, dict) else None
        short_url = (success or {}).get("shortUrl") if isinstance(success, dict) else None
        reason = self._reason(body)

        # 오래된 그룹 번호로 거절되면 상품 페이지의 현재 tacaId 로 한 번 더 시도
        if not short_url and "상품 정보를 찾을 수 없습니다" in str(reason):
            live_id = self._resolve_live_taca_id(key)
            if live_id and live_id != key:
                self._log(f"[링크] tacaId {key} → 페이지 기준 {live_id} 로 재시도")
                status, raw = self._issue(live_id, token, live_id)
                body = self._parse(raw)
                success = body.get("success") if isinstance(body, dict) else None
                short_url = (success or {}).get("shortUrl") if isinstance(success, dict) else None
                reason = self._reason(body)
                if short_url:
                    key = live_id

        if status == 401:  # 토큰 만료 → 한 번만 새로 받아 재시도
            token = self._ensure_token(force=True)
            if token:
                status, raw = self._issue(key, token, key)
                body = self._parse(raw)
                success = body.get("success") if isinstance(body, dict) else None
                short_url = (success or {}).get("shortUrl") if isinstance(success, dict) else None
                reason = self._reason(body)

        if status == 200 and short_url:
            entry = {
                "shortUrl": short_url,
                "tacaId": key,
                "tacaItemId": (success or {}).get("tacaItemId"),
                "requestedTacaId": str(taca_id),
                "issuedAt": datetime.now(KST).isoformat(timespec="seconds"),
            }
            with self._lock:
                self.links[key] = entry
                self.links.setdefault(str(taca_id), entry)
                self.issued += 1
            return entry

        hint = self._hint(reason or raw, status)
        with self._lock:
            self.failed += 1
            self.failures.append({"tacaId": key, "status": status,
                                  "reason": reason or str(raw)[:200]})
        self._log(f"[링크 실패] tacaId {key} HTTP {status} {reason or str(raw)[:160]}"
                  + (f" → {hint}" if hint else ""))
        return None

    def issue_many(self, items, workers=4):
        """items 의 각 항목에 url(쉐어링크)·linkCached 를 채운다. 실패하면 url 은 None."""
        total = len(items)
        done = {"n": 0}

        def work(item):
            return item, self.link_for(item.get("product_id"))

        try:
            with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, min(6, workers))) as pool:
                futures = [pool.submit(work, item) for item in items]
                for future in concurrent.futures.as_completed(futures):
                    try:
                        item, entry = future.result()
                    except Exception as exc:  # noqa: BLE001
                        self._log(f"[경고] 링크 발급 중 오류: {exc}")
                        continue
                    item["url"] = (entry or {}).get("shortUrl")
                    item["linkCached"] = bool(entry and entry.get("fromCache"))
                    done["n"] += 1
                    if done["n"] % 10 == 0 or done["n"] == total:
                        self._log(f"  쉐어링크 발급 {done['n']}/{total}")
        finally:
            self.save_link_cache()
        return items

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
        if not err and isinstance(body.get("error"), str):
            err = body["error"]
        return err or ""

    @staticmethod
    def _hint(reason, status):
        text = str(reason or "")
        for code, hint in ERROR_HINTS.items():
            if code in text:
                return hint
        return ""

    def _log(self, message):
        if self.verbose:
            print(message, file=sys.stderr)


# ---------------------------------------------------------------- 수기 추천픽(share_links.json)
def load_share_links():
    if not os.path.exists(SHARE_PATH):
        return []
    with open(SHARE_PATH, encoding="utf-8") as fp:
        payload = json.load(fp)
    return payload.get("links", []) if isinstance(payload, dict) else payload


def previous_items(previous):
    return list(previous.get("deals") or []) + list(previous.get("hidden") or [])


def previous_index(previous):
    by_pid, by_name, by_url = {}, {}, {}
    for item in previous_items(previous):
        pid = str(item.get("product_id") or "").strip()
        if pid:
            by_pid[pid] = item
        name = collect_sources.normalize_name(item.get("name"))
        if name:
            by_name.setdefault(name, item)
        url = (item.get("url") or "").strip()
        if url:
            by_url[url] = item
    return by_pid, by_name, by_url


def manual_links(previous):
    """share_links.json → 매칭용 목록(수기 추천픽)."""
    _, _, by_url = previous_index(previous)
    entries = []
    for link in load_share_links():
        if not isinstance(link, dict):
            continue
        url = (link.get("url") or "").strip()
        if not url:
            continue
        if not any(host in url for host in TOSS_HOSTS):
            print(f"[건너뜀] 토스쇼핑 링크가 아닙니다: {url}", file=sys.stderr)
            continue
        old = by_url.get(url) or {}
        pid = str(link.get("product_id") or old.get("product_id") or "").strip()
        if not pid:
            pid = collect_sources.product_id_from(collect_sources.resolve_redirect(url))
        entries.append(
            {
                "url": url,
                "product_id": pid,
                "name": old.get("name") or "",
                "note": link.get("note") or old.get("note") or "",
                "link": link,
                "old": old,
                "used": False,
            }
        )
    return entries


def manual_price_fields(link, old):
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
        for key in ("priceManual", "price", "originalPrice", "discountRate", "priceCheckedAt"):
            if key in old:
                fields[key] = old[key]
    return fields


def product_meta(product_id):
    """상품 페이지의 구조화 데이터에서 이름·별점·리뷰·이미지를 읽는다(가격은 앱 전용)."""
    if not product_id:
        return {}
    page = collect_sources.fetch_text(f"https://toss.shopping/t/{product_id}", timeout=25, retries=2)
    meta = {}
    match = re.search(r'<script type="application/ld\+json">(.*?)</script>', page, re.S)
    if match:
        try:
            data = json.loads(match.group(1))
        except json.JSONDecodeError:
            data = {}
        if data.get("name"):
            meta["name"] = html.unescape(data["name"])
        rating = data.get("aggregateRating") or {}
        if rating.get("ratingValue"):
            meta["rating"] = float(rating["ratingValue"])
        if rating.get("reviewCount"):
            meta["reviews"] = int(rating["reviewCount"])
        images = data.get("image")
        if isinstance(images, list) and images:
            meta["image"] = images[0]
        elif isinstance(images, str):
            meta["image"] = images
        desc = data.get("description") or ""
        rank_match = re.search(r"([가-힣A-Za-z0-9·\s]+?\d+위)", desc)
        if rank_match:
            meta["note"] = rank_match.group(1).strip()
    return meta


# ---------------------------------------------------------------- 병합
def build(collected, previous, link_stats=None):
    """수집 상품 + 기존 사이트 데이터 → deals.json 내용."""
    by_pid, by_name, _ = previous_index(previous)
    manuals = manual_links(previous)
    manual_by_pid = {m["product_id"]: m for m in manuals if m["product_id"]}
    manual_by_name = {collect_sources.normalize_name(m["name"]): m for m in manuals if m["name"]}
    prev_hidden_pids = {
        str(i.get("product_id") or "") for i in (previous.get("hidden") or []) if i.get("product_id")
    }

    deals, hidden, unlinked = [], [], []
    auto_count = 0
    manual_in_list = 0

    for item in collected:
        pid = str(item.get("product_id") or "").strip()
        manual = manual_by_pid.get(pid) or manual_by_name.get(collect_sources.normalize_name(item.get("name")))
        url = item.get("url")
        if manual:
            manual["used"] = True
            url = manual["url"]
        if not url:
            unlinked.append(item)
            continue

        badges = list(item.get("badges") or [])
        if item.get("sectionLabel") and item["sectionLabel"] not in badges:
            badges.append(item["sectionLabel"])

        card = {
            "id": ("pick-%s" if manual else "toss-%s") % (pid or item.get("sectionRank")),
            "shop": "toss",
            "product_id": pid,
            "name": item.get("name"),
            "price": item.get("price"),
            "originalPrice": item.get("originalPrice"),
            "discountRate": item.get("discountRate"),
            "badges": badges,
            "rating": item.get("rating"),
            "reviews": item.get("reviews"),
            "image": item.get("image"),
            "url": url,
            "affiliate": True,
            "custom": bool(manual),
            "pick": bool(manual),
            "rank": None,
            "section": item.get("section"),
            "sectionLabel": item.get("sectionLabel"),
            "sectionRank": item.get("sectionRank"),
            "alsoIn": item.get("alsoIn") or [],
        }
        if manual:
            manual_in_list += 1
            fields = manual_price_fields(manual["link"], manual["old"])
            if card.get("price") is None and fields.get("price") is not None:
                card.update(fields)
            elif fields.get("priceCheckedAt"):
                card["priceCheckedAt"] = fields["priceCheckedAt"]
            for key in ("rating", "reviews", "image"):
                if not card.get(key) and manual["old"].get(key):
                    card[key] = manual["old"][key]
            if not card.get("note") and manual["note"]:
                card["note"] = manual["note"]
        else:
            card["autoLink"] = True
            if item.get("linkCached"):
                card["linkCached"] = True
            auto_count += 1
        deals.append(card)

    # 수집 목록에 없는 수기 추천픽은 그대로 유지(상품 정보만 새로 읽는다)
    for manual in manuals:
        if manual["used"]:
            continue
        pid = manual["product_id"]
        old = manual["old"]
        card = {
            "id": "pick-%s" % (pid or manual["url"][-8:]),
            "shop": "toss",
            "product_id": pid or None,
            "url": manual["url"],
            "affiliate": True,
            "custom": True,
            "pick": True,
            "rank": None,
            "badges": old.get("badges") or ["추천픽"],
        }
        card.update(manual_price_fields(manual["link"], old))
        meta = {}
        if not manual["name"] and pid:
            try:
                meta = product_meta(pid)
            except Exception as exc:  # noqa: BLE001
                print(f"[경고] 상품 정보 확인 실패 {pid}: {exc}", file=sys.stderr)
        for key in ("name", "rating", "reviews", "image", "note"):
            if meta.get(key):
                card[key] = meta[key]
            elif not card.get(key) and old.get(key):
                card[key] = old[key]
        if manual.get("note") and not card.get("note"):
            card["note"] = manual["note"]
        card.setdefault("price", None)
        card.setdefault("originalPrice", None)
        card.setdefault("discountRate", None)
        if not card.get("name"):
            print(f"[경고] 상품명을 확인하지 못했습니다: {manual['url']}", file=sys.stderr)
        deals.append(card)
        print(f"[수기 추천픽] {card.get('name') or pid or manual['url']}")

    # 숨김 처리(이전에 수기로 숨긴 상품)는 그대로 존중
    visible = []
    for item in deals:
        pid = str(item.get("product_id") or "")
        name = collect_sources.normalize_name(item.get("name"))
        prev_card = by_pid.get(pid) if pid else by_name.get(name)
        was_hidden = pid in prev_hidden_pids or (prev_card and prev_card.get("hidden")) or item.get("hidden")
        if was_hidden:
            item.pop("hidden", None)
            hidden.append(item)
        else:
            visible.append(item)

    # 토스쇼핑 이외 판매처(쿠팡·네이버 등)의 제휴 상품은 직접 넣은 항목을 그대로 유지
    keep = [
        item
        for item in (previous.get("deals") or [])
        if item.get("shop") and item.get("shop") != "toss" and item.get("affiliate")
    ]
    if keep:
        by_shop = {}
        for item in keep:
            by_shop[item.get("shop")] = by_shop.get(item.get("shop"), 0) + 1
        print(f"[유지] 다른 판매처 제휴 상품 {len(keep)}개 "
              f"({', '.join(f'{k} {v}개' for k, v in by_shop.items())})")
    visible.extend(keep)

    # 쿠팡 상품은 배열 앞쪽으로 모은다(사이트 기본 추천순과 같은 순서 유지)
    visible = [d for d in visible if d.get("shop") == "coupang"] + [d for d in visible if d.get("shop") != "coupang"]

    sections = {}
    for card in visible:
        label = card.get("sectionLabel") or "기타"
        sections[label] = sections.get(label, 0) + 1

    # 쿠팡·네이버 요약 지표(개수·수집 시각)는 이 스크립트가 만들지 않으므로 이전 값을 이어받는다
    prev_stats = previous.get("stats") or {}
    carried = {
        key: prev_stats.get(key)
        for key in ("coupangTotal", "coupangUpdatedAt", "naverTotal", "naverUpdatedAt")
        if prev_stats.get(key) is not None
    }

    stats = {
        "collectedTotal": len(collected),
        "linkedCount": len(collected) - len(unlinked),
        "unlinkedCount": len(unlinked),
        "autoLinkedCount": auto_count,
        "manualInListCount": manual_in_list,
        "manualOnlyCount": sum(1 for d in visible if d.get("pick") and not d.get("section")),
        "tossTotal": len([d for d in visible if d.get("shop") == "toss"]),
        "affiliateTotal": len(visible),
        "sections": sections,
        **carried,
    }
    naver_total = len([d for d in visible if d.get("shop") == "naver"])
    if naver_total:
        stats["naverTotal"] = naver_total
    if link_stats:
        stats["linkApi"] = {
            "issued": link_stats.get("issued"),
            "cached": link_stats.get("cached"),
            "failed": link_stats.get("failed"),
        }
    if unlinked:
        stats["unlinkedNames"] = [i.get("name") for i in unlinked][:20]

    return {"deals": visible, "hidden": hidden, "stats": stats, "unlinked": unlinked}


def make_payload(result, previous, report):
    shops = dict(DEFAULT_SHOPS)
    for key, value in (previous.get("shops") or {}).items():
        if isinstance(value, dict):
            shops[key] = {**shops.get(key, {}), **value}

    return {
        "updatedAt": datetime.now(KST).isoformat(timespec="seconds"),
        "policy": "affiliate_only",
        "source": {
            "name": SOURCE_NAME,
            "url": SOURCE_URL,
            "sourceUpdatedAt": report.get("sourceUpdated"),
            "pages": report.get("pages") or [],
        },
        "stats": result["stats"],
        "shops": shops,
        "deals": [
            {k: v for k, v in card.items() if v is not None or k in ("price", "originalPrice", "discountRate")}
            for card in result["deals"]
        ],
        "hidden": result["hidden"],
    }


def main():
    parser = argparse.ArgumentParser(
        description="투데모아 토스쇼핑 목록 5종을 현기 님 쉐어링크로 바꿔 data/deals.json 을 갱신"
    )
    parser.add_argument("--dry-run", action="store_true", help="파일을 쓰지 않고 결과만 출력")
    parser.add_argument(
        "--no-links", action="store_true", help="쉐어링크 발급 없이 share_links.json 상품만 갱신"
    )
    parser.add_argument("--workers", type=int, default=4, help="쉐어링크 발급 동시 요청 수(기본 4)")
    args = parser.parse_args()

    previous = {}
    if os.path.exists(DEALS_PATH):
        with open(DEALS_PATH, encoding="utf-8") as fp:
            previous = json.load(fp)

    client = None if args.no_links else TossLinkClient(verbose=True)
    if client is not None and not client.configured():
        print("[경고] 키가 없어 링크 발급을 건너뜁니다(share_links.json 상품만 갱신)", file=sys.stderr)
        client = None

    collected, report = collect_sources.collect({"workers": 8})
    if not collected and client is None:
        raise RuntimeError(
            "수집 상품도, 쉐어링크 발급도 불가능합니다. 노출할 상품이 없어 갱신을 중단합니다."
        )

    if client is not None:
        # 수기 추천픽(share_links.json)에 이미 있는 상품은 새로 발급하지 않고 그 링크를 쓴다.
        manuals = manual_links(previous)
        manual_pids = {m["product_id"] for m in manuals if m["product_id"]}
        manual_names = {
            collect_sources.normalize_name(m["name"]) for m in manuals if m["name"]
        }
        to_issue = [
            item
            for item in collected
            if str(item.get("product_id") or "") not in manual_pids
            and collect_sources.normalize_name(item.get("name")) not in manual_names
        ]
        print(
            f"[쉐어링크] 상품 {len(collected)}개 중 {len(to_issue)}개 링크를 확인합니다 "
            f"(수기 추천픽 {len(collected) - len(to_issue)}개는 그 링크 유지)"
        )
        client.issue_many(to_issue, workers=args.workers)
        link_stats = {"issued": client.issued, "cached": client.cached, "failed": client.failed}
        print(
            f"[쉐어링크] 새 발급 {client.issued} · 캐시 재사용 {client.cached} · 실패 {client.failed}"
        )
    else:
        link_stats = None

    result = build(collected, previous, link_stats)
    payload = make_payload(result, previous, report)
    stats = payload["stats"]

    print(
        f"[노출] 상품 {stats['affiliateTotal']}개 (토스쇼핑 {stats['tossTotal']}개 · "
        + " · ".join(f"{k} {v}" for k, v in (stats.get("sections") or {}).items())
        + ")"
    )
    if result["unlinked"]:
        print(f"[참고] 링크를 받지 못해 뺀 상품 {len(result['unlinked'])}개")
        for item in result["unlinked"]:
            print(f"   - {item.get('sectionLabel')} {item.get('sectionRank')}위 "
                  f"{item.get('name')} (tacaId {item.get('product_id')})")

    if args.dry_run:
        print(json.dumps(payload, ensure_ascii=False, indent=2)[:6000])
        return

    os.makedirs(DATA_DIR, exist_ok=True)
    tmp_path = DEALS_PATH + ".tmp"
    with open(tmp_path, "w", encoding="utf-8") as fp:
        json.dump(payload, fp, ensure_ascii=False, indent=2)
        fp.write("\n")
    os.replace(tmp_path, DEALS_PATH)
    print(f"[완료] {DEALS_PATH} · 상품 {len(payload['deals'])}개 (숨김 {len(payload['hidden'])}개)")


if __name__ == "__main__":
    main()
