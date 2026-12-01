#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""네이버 쇼핑 커넥트(brandconnect.naver.com)에서 발급한 제휴 링크 20개를
data/deals.json 에 shop="naver" 로 넣습니다.

- 기존 토스쇼핑(69)·쿠팡(20) 항목은 건드리지 않고, 같은 id 의 네이버 항목만 새로 씁니다.
- 가격·할인율·별점·리뷰·이미지는 2026-12-01 네이버 브랜드 커넥트 '상품 찾기' 화면 값입니다.
- 링크는 같은 날 '발급 링크 관리'에서 복사한 naver.me 단축 링크입니다.
"""
import json
import os
from datetime import datetime, timedelta, timezone

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEALS_PATH = os.path.join(BASE_DIR, "data", "deals.json")
KST = timezone(timedelta(hours=9))
CHECKED_AT = "2026-12-01"
SOURCE_NOTE = "네이버 브랜드 커넥트 상품 찾기 2026-12-01 확인"

# (상품ID, 상품명, 스토어, 수수료%, 추가수수료%, 정가, 할인가, 할인율, 별점, 리뷰, 이미지, 단축링크, 카테고리)
ITEMS = [
    ("859649618438978", "리스테린 쿨민트 가글 입냄새제거 구강청결제 1L, 3개", "켄뷰 공식몰", 5, 0,
     35700, 20200, 43, 4.89, 78107,
     "https://shop-phinf.pstatic.net/20260922_124/1790060858928cOfOV_JPEG/52524318042098110_1405340982.jpg",
     "https://naver.me/GDQlpe25", "생활/건강"),
    ("817893016216096", "1+1 더클래스 차량용 방향제 피치바흐 20g 자동차 디퓨저 걸이형 퍼퓸 사쉐 새차선물", "THECLASS 더 클래스", 5, 0,
     21800, 10900, 50, 4.80, 13325,
     "https://shop-phinf.pstatic.net/20260813_127/1786607874243a5RgU_JPEG/114814013035371313_1026029394.jpg",
     "https://naver.me/FNtVTEUd", "생활/건강"),
    ("809827692399174", "에너자이저 맥스플러스 건전지 AA10입+AAA10입 (총 20입)", "Energizer본사직영몰", 5, 0,
     31600, 16700, 47, 4.89, 4698,
     "https://shop-phinf.pstatic.net/20260115_159/1768454154507nbyUh_JPEG/102587085627179837_1158634075.jpg",
     "https://naver.me/Fet3P9dX", "생활/건강"),
    ("889546063134816", "더클래스 안티포그 김서림방지제 120ml, 2개", "THECLASS 더 클래스", 5, 0,
     29800, 19900, 33, 4.61, 1488,
     "https://shop-phinf.pstatic.net/20261119_81/1795078583378JkwNj_JPEG/144562196436982283_1254177743.jpg",
     "https://naver.me/F93C7dH8", "생활/건강"),
    ("981735578446272", "에코버 제로 올인원 식기세척기세제 무향 25개입, 4개", "에코버 공식스토어", 5, 0,
     112000, 68900, 38, 4.93, 1167,
     "https://shop-phinf.pstatic.net/20240926_299/17273269543406uDfw_JPEG/47951883374455844_1842201991.jpg",
     "https://naver.me/FEgA7CDB", "생활/건강"),
    ("806212267370336", "[브랜든] 이불 압축 파우치 세트 XXL 2개 이불 정리 파우치", "Branden", 5, 0,
     156000, 101000, 35, 4.86, 6869,
     "https://shop-phinf.pstatic.net/20250210_25/1739114635317Iv9iM_JPEG/14732703829354229_309110351.jpg",
     "https://naver.me/Fpwyupnu", "생활/건강"),
    ("845898577406014", "이지앤프리 국내생산 이유식용기 튼튼이웨이브킵 3칸 1700ml 1+1 나눔용기", "이지앤프리몰", 5, 0,
     28000, 10900, 61, 4.83, 8924,
     "https://shop-phinf.pstatic.net/20261012_144/1791768487972cBzOI_JPEG/21768941069348854_560091783.jpg",
     "https://naver.me/5WUZPg8k", "생활/건강"),
    ("805923757856624", "비트 캡슐세제 울트라콤팩트 실내건조 40입 2개+5개 더", "라이온코리아 브랜드스토어", 8, 0,
     39500, 19800, 49, 4.83, 19811,
     "https://shop-phinf.pstatic.net/20261107_247/1794015241772FLQmL_JPEG/19508571887308404_1503511431.jpg",
     "https://naver.me/FP8HWXbF", "생활/건강"),
    ("998735293753568", "[슈퍼적립] 아누아 나이아신아마이드 10% TXA 트라넥삼산 다크스팟 미백 세럼 30ml, 2개", "아누아", 5, 3,
     64000, 31500, 50, 4.79, 565,
     "https://shop-phinf.pstatic.net/20261127_174/1795745187209raSgn_PNG/129878050281678081_422723354.png",
     "https://naver.me/51utwBgD", "뷰티"),
    ("1000513900247648", "엄공 하이라이트 전기히터 난로 가정용 사무실 난방기", "엄공", 5, 0,
     218000, 149000, 31, 4.71, 31159,
     "https://shop-phinf.pstatic.net/20261104_18/1793720013164H0z0w_JPEG/16250623033924494_1365308286.jpg",
     "https://naver.me/GmpERHVJ", "가전·디지털"),
    ("885769722955840", "한일의료기 탄소매트 전기매트 온열매트 전자파없는 1인용 전기장판 캠핑 전기요 싱글 프리즘", "한일의료기 온라인 스토어", 5, 0,
     109000, 69000, 36, 4.87, 22708,
     "https://shop-phinf.pstatic.net/20251017_224/1760693003081dcYS3_JPEG/4936977592210533_711927419.jpg",
     "https://naver.me/IGsNn4su", "가전·디지털"),
    ("1000566429395168", "스테나 하토 레인 1L 초음파가습기 탁상용 사무실 소형 미니", "STENA", 12, 0,
     199000, 139000, 30, None, None,
     "https://shop-phinf.pstatic.net/20261117_280/1794881670666h5aLT_JPEG/40986842937837881_561715172.jpg",
     "https://naver.me/GQGQswa2", "가전·디지털"),
    ("907799933243329", "듀플렉스 무드등 초음파 통세척 대용량 무소음 원룸 사무실 가습기 3.5L DP-G50UH", "듀플렉스몰", 16, 0,
     36900, 23800, 35, 4.81, 22281,
     "https://shop-phinf.pstatic.net/20241024_156/1729728775596Dc9IO_JPEG/63861706691149030_1727533048.jpg",
     "https://naver.me/IDkjdSHQ", "가전·디지털"),
    ("805533693956649", "에어메이드 가열 살균 가습기 열풍 건조 세척 아쿠아마린 9002", "에어메이드", 10, 0,
     279000, 169000, 39, 4.86, 25108,
     "https://shop-phinf.pstatic.net/20260430_148/1777549284756UuRys_JPEG/111682223877567140_1971033348.jpg",
     "https://naver.me/5qLGKO5P", "가전·디지털"),
    ("891847573202304", "한일 온풍기 가정용 미니 PTC 사무실 업소용 거실 캠핑 스마트 저소음 히터 26년 신제품", "한일공식스토어", 8, 0,
     89000, 63900, 28, 4.76, 3811,
     "https://shop-phinf.pstatic.net/20261106_271/1793961684046Emc8S_JPEG/25933305734856240_407119481.jpg",
     "https://naver.me/xk9GbShy", "가전·디지털"),
    ("910301672545664", "[12월 네이버PICK] 최다판매 스테디셀러 JMW M5001A PLUS PRO 고성능 터보 항공모터 헤어 드라이기", "엘리첸", 10, 0,
     130000, 85000, 34, 4.88, 16429,
     "https://shop-phinf.pstatic.net/20261201_173/1796085360773OaE60_JPEG/50638889542264470_1059424390.jpg",
     "https://naver.me/FoXL89Sc", "가전·디지털"),
    ("993879979708608", "닥터하르 5L 대용량 미니 듀얼 초음파 미스트 저소음 무드등 아기 신생아 가습기", "닥터하르", 12, 0,
     50000, 29800, 40, 4.93, 1565,
     "https://shop-phinf.pstatic.net/20261020_203/1792460224359XSpRz_JPEG/126593203490225891_45484149.jpg",
     "https://naver.me/xVRqgJj6", "가전·디지털"),
    ("906343307489825", "앤커 사운드코어 P31i(R60i NC) 노이즈캔슬링 무선 블루투스 이어폰 D1202", "앤커 공식스토어", 5, 0,
     59990, 39900, 33, 4.88, None,
     "https://shop-phinf.pstatic.net/20260701_103/1782902796078iwyrv_JPEG/116910516123775576_1380216838.jpg",
     "https://naver.me/Ix0YZwpp", "가전·디지털"),
    ("827521009801043", "[호환] 엘지 LG 공기청정기 필터 교체 퓨리케어 360 기본형 하우스필터", "하우스필터", 10, 0,
     30400, 15800, 48, 4.88, 24772,
     "https://shop-phinf.pstatic.net/20251126_146/1764146601329s6TLs_JPEG/98279486731776721_430917020.jpg",
     "https://naver.me/59lyk67T", "가전·디지털"),
    ("807309008620256", "이노크 탄소매트 전자파없는 EMF 카본 전기 장판 매트 캠핑 전기요 네추럴베이지 미니싱글", "이노크아든공식몰", 5, 0,
     119000, 69000, 42, 4.68, 45735,
     "https://shop-phinf.pstatic.net/20261113_95/1794557900670aeEj3_PNG/141705381459337877_1622721311.png",
     "https://naver.me/5mvoLpDC", "가전·디지털"),
]


def main():
    with open(DEALS_PATH, encoding="utf-8") as fp:
        data = json.load(fp)

    old = [d for d in data["deals"] if d.get("shop") != "naver"]
    cards = []
    for (pid, name, store, rate, extra, orig, price, disc, rating, reviews,
         image, url, category) in ITEMS:
        badge = f"수수료 {rate}%" + (f"+{extra}%" if extra else "")
        card = {
            "id": f"naver-{pid}",
            "shop": "naver",
            "product_id": pid,
            "name": name,
            "store": store,
            "price": price,
            "originalPrice": orig,
            "discountRate": disc,
            "commissionRate": rate,
            "badges": [category, badge],
            "note": store,
            "image": image,
            "url": url,
            "affiliate": True,
            "custom": False,
            "pick": False,
            "rank": None,
            "priceCheckedAt": CHECKED_AT,
            "priceSource": SOURCE_NOTE,
        }
        if extra:
            card["commissionExtraRate"] = extra
        if rating is not None:
            card["rating"] = rating
        if reviews is not None:
            card["reviews"] = reviews
        cards.append(card)

    data["deals"] = old + cards
    now = datetime.now(KST).isoformat(timespec="seconds")
    stats = data.setdefault("stats", {})
    stats["naverTotal"] = len(cards)
    stats["naverUpdatedAt"] = now
    stats["affiliateTotal"] = len(data["deals"])
    shops = data.setdefault("shops", {})
    naver = shops.setdefault("naver", {"label": "네이버"})
    naver.update({
        "label": "네이버",
        "enabled": True,
        "emptyTitle": "네이버 특가를 준비하고 있어요",
        "emptyText": "네이버 쇼핑 커넥트 상품이 연결되면 이 자리에 바로 표시됩니다.",
    })
    shops["naver"] = naver

    with open(DEALS_PATH, "w", encoding="utf-8") as fp:
        json.dump(data, fp, ensure_ascii=False, indent=2)
        fp.write("\n")

    print(f"[완료] 네이버 {len(cards)}개 반영 · 전체 {len(data['deals'])}개 (토스 "
          f"{stats.get('tossTotal')} · 쿠팡 {stats.get('coupangTotal')} · 네이버 {len(cards)})")


if __name__ == "__main__":
    main()
