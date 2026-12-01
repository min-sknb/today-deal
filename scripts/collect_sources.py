# -*- coding: utf-8 -*-
"""투데모아(todaydeal.brandkr.com) 토스쇼핑 목록 5종을 읽는다.

수집 구조(2026-12-01 확인)
- 투데모아 토스쇼핑 페이지는 목록 5종 + 홈 추천 조합으로 되어 있다.
    /toss/epic-deal/    '선착순특가'
    /toss/today-deal/   '오늘만 이 가격에 살 수 있는 하루 특가'
    /toss/good-price/   '가격 혜택이 좋은 상품'
    /toss/best-selling/ '지금 많이 팔리는 BEST'
    /toss/td-pick/      'TD PICK'
    /toss/              위 5종을 모두 담은 홈(추천 조합 8개 포함)
- 각 목록 페이지는 상품 카드 20개 + 같은 순서의 구조화 데이터(ld+json)를 준다.
  카드의 '구매하기'는 투데모아 제휴 링크(/go/...)라 쓰지 않고, 구조화 데이터의
  url(toss.im/_m/... 또는 toss.shopping/_m/...)을 리다이렉트로 따라가 상품번호
  (tacaId, https://toss.shopping/t/<번호>)만 확인한다. 그 번호로 내 쉐어링크를 새로 발급한다.
- 홈은 카드만 있고 구조화 데이터가 일부만 있어 상품번호를 알 수 없다. 그래서 홈은
  '5개 목록에 없는 상품이 있는지' 교차 확인용으로만 쓴다.
- 같은 상품이 여러 코너에 있으면 먼저 나온 코너(선착순특가 → 오늘특가 → 인기 BEST →
  가격혜택 → TD PICK 순)를 대표로 두고, 나머지는 alsoIn 에 이름만 남긴다.

표준 라이브러리만 사용한다(GitHub Actions·윈도우 기본 파이썬에서 그대로 실행).
"""
import concurrent.futures
import html as htmllib
import json
import re
import time
import urllib.error
import urllib.request

BASE = "https://todaydeal.brandkr.com"
HOME_URL = BASE + "/toss/"

# 우선순위가 낮을수록 화면 앞쪽에 놓인다.
SOURCES = [
    {"key": "epic-deal", "label": "선착순특가", "url": BASE + "/toss/epic-deal/", "priority": 1},
    {"key": "today-deal", "label": "오늘특가", "url": BASE + "/toss/today-deal/", "priority": 2},
    {"key": "best-selling", "label": "인기 BEST", "url": BASE + "/toss/best-selling/", "priority": 3},
    {"key": "good-price", "label": "가격혜택", "url": BASE + "/toss/good-price/", "priority": 4},
    {"key": "td-pick", "label": "TD PICK", "url": BASE + "/toss/td-pick/", "priority": 5},
]

UA = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
    "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
)

_SECTION_RE = re.compile(r'<section[^>]*class="[^"]*deal-section[^"]*"[^>]*>', re.S)
_CARD_RE = re.compile(r'<article class="product-card">(.*?)</article>', re.S)
_LD_RE = re.compile(r'<script type="application/ld\+json">(.*?)</script>', re.S)


# ------------------------------------------------------------------ HTTP
def fetch_text(url, timeout=30, retries=3, log=None):
    last = None
    for attempt in range(retries):
        try:
            req = urllib.request.Request(
                url, headers={"User-Agent": UA, "Accept-Language": "ko-KR,ko;q=0.9"}
            )
            with urllib.request.urlopen(req, timeout=timeout) as resp:
                return resp.read().decode("utf-8", "replace")
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt + 1 < retries:
                time.sleep(1.2 * (attempt + 1))
    raise RuntimeError("페이지를 읽지 못했습니다: %s (%s)" % (url, last))


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def resolve_redirect(url, timeout=15):
    """리다이렉트를 따라가지 않고 Location 만 읽는다(제휴 클릭을 만들지 않는다)."""
    try:
        resp = _OPENER.open(urllib.request.Request(url, headers={"User-Agent": UA}), timeout=timeout)
        return resp.headers.get("Location") or ""
    except urllib.error.HTTPError as exc:
        return exc.headers.get("Location") or ""
    except Exception:  # noqa: BLE001
        return ""


def product_id_from(url):
    match = re.search(r"/t/(\d+)", url or "")
    return match.group(1) if match else ""


# ------------------------------------------------------------------ 파싱
def _text(fragment):
    return htmllib.unescape(re.sub(r"<[^>]+>", "", fragment or "")).strip()


def _int(value):
    if value is None:
        return None
    digits = re.sub(r"[^0-9]", "", str(value))
    return int(digits) if digits else None


def _ld_items(doc):
    for block in _LD_RE.findall(doc):
        try:
            data = json.loads(block)
        except Exception:  # noqa: BLE001
            continue
        if isinstance(data, dict) and data.get("@type") == "CollectionPage":
            return data.get("mainEntity", {}).get("itemListElement", []) or []
    return []


def _parse_card(card, fallback_url=""):
    def grab(pattern):
        hit = re.search(pattern, card, re.S)
        return htmllib.unescape(hit.group(1)).strip() if hit else None

    name = grab(r'<h3 class="product-name">(.*?)</h3>')
    if not name:
        return None
    rating_match = re.search(
        r'<p class="rating">.*?</span>\s*([0-9.]+)\s*·\s*리뷰\s*([0-9,]+)', card, re.S
    )
    go_hit = re.search(r'href="([^"]*/go/[^"]+)"', card)
    return {
        "name": _text(name),
        "price": _int(grab(r'<strong class="sale-price">(.*?)</strong>')),
        "originalPrice": _int(grab(r'<span class="original-price">(.*?)</span>')),
        "discountRate": _int(grab(r'<span class="discount-badge">(.*?)</span>')),
        "badges": [_text(b) for b in re.findall(r'<span class="promotion-badge">(.*?)</span>', card)],
        "rating": float(rating_match.group(1)) if rating_match else None,
        "reviews": _int(rating_match.group(2)) if rating_match else None,
        "image": grab(r'<img class="product-image" src="(.*?)"'),
        "go": go_hit.group(1) if go_hit else "",
        "referralUrl": fallback_url,
    }


def parse_page(doc, source=None):
    """목록 페이지 하나 → 카드 목록(문서 순서) + 섹션 정보."""
    sections = []
    starts = list(_SECTION_RE.finditer(doc))
    for i, match in enumerate(starts):
        end = starts[i + 1].start() if i + 1 < len(starts) else len(doc)
        block = doc[match.start():end]
        sid_match = re.search(r'id="([^"]+)"', match.group(0))
        title_match = re.search(r"<h2[^>]*>(.*?)</h2>", block, re.S)
        sections.append(
            {
                "id": sid_match.group(1) if sid_match else "",
                "title": _text(title_match.group(1)) if title_match else "",
                "cards": [_parse_card(c) for c in _CARD_RE.findall(block)],
            }
        )

    cards = []
    for section in sections:
        for card in section["cards"]:
            if card:
                card["sectionId"] = section["id"]
                card["sectionTitle"] = section["title"]
                cards.append(card)

    # 구조화 데이터(순서 동일)로 제휴 URL 을 붙인다. 개수가 다르면 이름으로 맞춘다.
    ld = _ld_items(doc)
    if len(ld) == len(cards):
        for card, entry in zip(cards, ld):
            item = entry.get("item", {}) if isinstance(entry, dict) else {}
            card["referralUrl"] = item.get("url") or ""
            if not card.get("image"):
                card["image"] = item.get("image")
    elif ld:
        by_name = {}
        for entry in ld:
            item = entry.get("item", {}) if isinstance(entry, dict) else {}
            if item.get("name"):
                by_name[normalize_name(item["name"])] = item
        for card in cards:
            item = by_name.get(normalize_name(card["name"])) or {}
            card["referralUrl"] = item.get("url") or ""

    updated = None
    hit = re.search(
        r"최종 업데이트\s*([0-9]{4}\.[0-9]{2}\.[0-9]{2}\s*[0-9]{2}:[0-9]{2})", doc
    )
    if hit:
        updated = hit.group(1) + " KST"

    return {"source": source or {}, "sections": sections, "cards": cards, "updated": updated,
            "ldCount": len(ld)}


def normalize_name(name):
    return re.sub(r"\s+", "", name or "").lower()


# ------------------------------------------------------------------ 수집
def collect(cfg=None, log=print):
    """5개 목록(+홈 교차 확인)을 모두 읽어 중복 없는 상품 목록을 만든다."""
    cfg = cfg or {}
    selected = set(cfg.get("sources") or [s["key"] for s in SOURCES])
    workers = int(cfg.get("workers") or 8)
    workers = max(1, min(16, workers))

    picked = [s for s in SOURCES if s["key"] in selected]
    if not picked:
        raise RuntimeError("수집할 목록이 하나도 선택되지 않았습니다.")

    log("[수집] 투데모아 토스쇼핑 목록 %d종을 읽습니다" % len(picked))
    pages = []
    for source in picked:
        try:
            doc = fetch_text(source["url"], log=log)
        except Exception as exc:  # noqa: BLE001
            log("[경고] %s 목록을 읽지 못했습니다: %s" % (source["label"], exc))
            continue
        parsed = parse_page(doc, source)
        pages.append(parsed)
        log(
            "  %s · 카드 %d개 (구조화 데이터 %d개, 원본 갱신 %s)"
            % (source["label"], len(parsed["cards"]), parsed["ldCount"], parsed["updated"] or "표시 없음")
        )

    if not pages:
        raise RuntimeError("어떤 목록도 읽지 못했습니다. 인터넷 연결을 확인해 주세요.")

    # 상품번호(tacaId) 확인 — 제휴 단축 URL 의 리다이렉트만 본다
    referral_urls = []
    for page in pages:
        for card in page["cards"]:
            url = card.get("referralUrl") or ""
            if url and (url not in referral_urls):
                referral_urls.append(url)
    log("[수집] 상품번호를 확인합니다 (제휴 링크 %d개)" % len(referral_urls))

    id_map = {}
    if referral_urls:
        done = {"n": 0}

        def work(url):
            return url, product_id_from(resolve_redirect(url))

        with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
            for url, pid in pool.map(work, referral_urls):
                id_map[url] = pid
                done["n"] += 1
                if done["n"] % 25 == 0:
                    log("  상품번호 확인 %d/%d" % (done["n"], len(referral_urls)))
        missing = [u for u, pid in id_map.items() if not pid]
        if missing:
            log("[참고] 상품번호를 확인하지 못한 링크 %d개" % len(missing))

    # 카드 → 상품 후보로 정리(중복 제거)
    candidates = []
    seen = {}
    for page in pages:
        source = page["source"]
        for order, card in enumerate(page["cards"], start=1):
            pid = id_map.get(card.get("referralUrl") or "", "")
            key = pid or ("name:" + normalize_name(card["name"]))
            if key in seen:
                if source["label"] not in seen[key]["alsoIn"]:
                    seen[key]["alsoIn"].append(source["label"])
                continue
            item = {
                "product_id": pid,
                "name": card["name"],
                "price": card.get("price"),
                "originalPrice": card.get("originalPrice"),
                "discountRate": card.get("discountRate"),
                "badges": list(dict.fromkeys([b for b in card.get("badges") or [] if b])),
                "rating": card.get("rating"),
                "reviews": card.get("reviews"),
                "image": card.get("image"),
                "section": source["key"],
                "sectionLabel": _short_label(source, page),
                "sectionRank": order,
                "priority": source["priority"],
                "alsoIn": [],
            }
            seen[key] = item
            candidates.append(item)

    no_id = [c for c in candidates if not c["product_id"]]
    if no_id:
        log("[참고] 상품번호가 없어 링크를 만들 수 없는 상품 %d개(목록에는 있음)" % len(no_id))
    linked = [c for c in candidates if c["product_id"]]

    # 홈 교차 확인 — 5개 목록에 없는 상품이 있는지만 본다(홈은 상품번호를 알 수 없다)
    home_report = {"checked": False, "extra": 0, "extraNames": []}
    if cfg.get("home_cross_check", True):
        try:
            home = parse_page(fetch_text(HOME_URL, log=log), {"key": "home", "label": "홈"})
            known = {normalize_name(c["name"]) for c in candidates}
            extra = []
            for card in home["cards"]:
                name = normalize_name(card["name"])
                if name and name not in known and card["name"] not in extra:
                    extra.append(card["name"])
            home_report = {"checked": True, "extra": len(extra), "extraNames": extra[:10]}
            if extra:
                log("[참고] 홈에만 있는 상품 %d개(상품번호 확인 불가로 제외): %s"
                    % (len(extra), ", ".join(extra[:5])))
            else:
                log("  홈 추천 조합의 상품은 모두 5개 목록에 있습니다.")
        except Exception as exc:  # noqa: BLE001
            log("[경고] 홈 교차 확인을 건너뜁니다: %s" % exc)

    report = {
        "pages": [
            {"key": p["source"]["key"], "label": p["source"]["label"], "cards": len(p["cards"]),
             "updated": p["updated"]}
            for p in pages
        ],
        "cardsTotal": sum(len(p["cards"]) for p in pages),
        "unique": len(candidates),
        "linked": len(linked),
        "noId": len(no_id),
        "noIdNames": [c["name"] for c in no_id][:10],
        "home": home_report,
        "sourceUpdated": next((p["updated"] for p in pages if p["updated"]), None),
    }
    log(
        "[수집] 카드 %d개 → 중복 제거 후 상품 %d개 (상품번호 확인 %d개)"
        % (report["cardsTotal"], report["unique"], report["linked"])
    )
    return linked, report


def _short_label(source, page):
    """섹션 제목이 길면 짧은 이름으로 줄인다."""
    title = ""
    for section in page.get("sections", []):
        if section["id"] == source["key"]:
            title = section["title"] or ""
            break
    if source["key"] == "today-deal" and title:
        return "오늘특가"
    return source["label"]
