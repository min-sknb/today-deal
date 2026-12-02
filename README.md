# 오늘특가 픽

토스쇼핑 인기 특가를 매일 아침 자동으로 모아 보여주는 **정적 웹사이트**입니다.
GitHub Pages에 그대로 올려 쓸 수 있고, 매일 07:00(KST)에 상품 목록이 자동으로 갱신됩니다.

- 실제 수집 데이터: 투데모아 토스쇼핑 인기 **BEST 20개 전부**를 현기 님 토스쇼핑 쉐어링크로 자동 변환해 노출 (링크 발급만 실패한 상품은 제외) + 현기 님이 직접 넣은 추천픽 + 쿠팡 골드박스 6개
- 수집원: `https://todaydeal.brandkr.com/toss/best-selling/` (투데모아, 하루 여러 번 갱신) — 상품 목록·가격·할인율·순위·별점·리뷰·썸네일
- 링크: 토스 쉐어링크 Open API `POST /openapi/links` (키는 저장소 밖 `work/toss-openapi/`)
- 디자인: 화이트·네이비·코랄 / 모바일 2열 ~ PC 4열 카드형

## 화면 구성 (2026-12-03 개편)

- **① 판매처**: 전체 · 토스쇼핑 · 쿠팡 · 네이버 (상품 수 배지)
- **② 특가**: 전체 특가 · 선착순특가 · 오늘특가 · 인기 BEST · 가격혜택 · TD PICK · 추천 PICK · 50% 이상 할인 · 리뷰 1만+ — 지금 고른 판매처·품목 안에 실제로 있는 항목만 보입니다
- **③ 품목**: 전체 품목 · 식품·음료 · 뷰티·바디 · 생필품·생활 · 패션·잡화 · 주방·가전 · 기타
- **④ 정렬·검색**: 추천순 · 할인율 높은순 · 낮은 가격순 · 리뷰 많은순, 상단 검색(품목명으로도 검색됩니다)
- 모바일에서는 필터 줄이 가로로 스크롤되고, 검색·정렬이 필터 위에 옵니다.

품목 분류는 `data/categories.json` 의 키워드 규칙을 `app.js` 가 읽어서 상품명에 적용합니다.
키워드는 정규식도 되고(예: `콜라(?!겐|비)`), 상품명에서 가장 길게 일치한 키워드의 품목이 선택됩니다.
`categories.json` 을 못 읽으면 `app.js` 안의 기본 목록으로 동작합니다.
분류 결과는 `python3 scripts/classify_report.py` (`--all`: 상품별, `--json`: 기계용)로 확인합니다.
`deals.json` 스키마는 그대로라서 매일 갱신 스크립트와 PC 업로더는 수정 없이 동작합니다.

## 폴더 구조

```
today-deal-site/
├── index.html                 화면 뼈대 (헤더·필터·약관 모달)
├── styles.css                 디자인
├── app.js                     화면 로직 (사이트 이름 기본값도 여기 상단에 있음)
├── config.json                사이트 이름·문구 설정
├── data/
│   ├── deals.json             상품 데이터 (스크립트가 자동 갱신)
│   └── share_links.json       현기 님 토스쇼핑 쉐어링크 목록 (손으로 관리)
├── scripts/fetch_toss_best.py 매일 갱신 스크립트 (파이썬 표준 라이브러리만 사용)
├── .github/workflows/update-deals.yml  매일 07:00 갱신 + Pages 배포
└── .nojekyll                  GitHub Pages가 파일을 그대로 올리도록
```

## 로컬에서 보기

`index.html`은 상품 데이터를 `fetch`로 읽기 때문에 파일을 더블클릭해서 열면 안 되고,
간단한 서버로 열어야 합니다.

```bash
cd today-deal-site
python3 -m http.server 8765
# 브라우저에서 http://localhost:8765 접속
```

## 배포 상태 (2026-12-01 기준)

- **사이트**: https://min-sknb.github.io/today-deal/
- **저장소**: https://github.com/min-sknb/today-deal (Public)
- **Pages 설정**: `Deploy from a branch` → `gh-pages` 브랜치 `/` (build_type: legacy)
- `main` 과 `gh-pages` 는 항상 같은 내용입니다. 사이트가 서비스되는 쪽은 `gh-pages` 입니다.

### 왜 GitHub Actions 를 쓰지 않나

Pickle GitHub 연결(깃허브 앱)에는 `workflows`·`pages` 쓰기 권한이 없어서
`.github/workflows/update-deals.yml` 을 푸시하면
`refusing to allow a GitHub App to create or update workflow ... without 'workflows' permission`
으로 거부되고, Pages 설정 API 도 403 이 납니다. 그래서 Pages 는 브랜치 배포로 켰고(그 브랜치를 푸시하면 자동 활성화됨),
매일 갱신은 GitHub Actions 대신 Pickle 예약 작업이 `scripts/daily_update.sh` 로 처리합니다.

## 매일 자동 갱신

`scripts/daily_update.sh` (Pickle 예약 작업 `🛒 오늘특가 픽 데이터 갱신` 이 매일 07:20 KST 실행)

1. `scripts/fetch_toss_best.py` 로 **BEST 20개 전체에 현기 님 쉐어링크를 자동 발급**하고 최신 정보를 새로 받고
2. 바뀐 내용을 커밋해 `main`·`gh-pages` 에 푸시하고
3. `https://min-sknb.github.io/today-deal/` 이 200이고 배포된 `updatedAt` 이 방금 값과 같아질 때까지 확인합니다.

로컬에서 미리 확인: `python3 scripts/fetch_toss_best.py --dry-run`
링크 발급 없이(수기 링크만) 돌리려면: `python3 scripts/fetch_toss_best.py --no-links`

### 쉐어링크 자동 발급 (2026-12-01 추가)

- 각 BEST 상품의 `tacaId` 로 `POST https://sharelink.toss.im/openapi/links` 를 호출해 `toss.shopping/_m/...` 링크를 받습니다.
- 키·토큰 캐시·발급 링크 캐시는 **공개 저장소 밖** `work/toss-openapi/` 에만 둡니다(`keys.json`, `token_cache.json`, `link_cache.json`). 저장소 안에 복사하지 마세요.
  경로는 `TOSS_OPENAPI_DIR` / `TOSS_OPENAPI_KEYS` 환경변수로 바꿀 수 있습니다.
- 토큰은 1시간짜리라 만료 2분 전에 자동 재발급하고, 발급한 `tacaId → shortUrl` 은 캐시에 남겨 재호출을 줄입니다(같은 상품 재호출은 같은 링크가 돌아와 안전).
- 투데모아가 오래된 상품 그룹 번호를 줄 때는 상품 페이지에 박힌 현재 `tacaId` 로 한 번 더 시도합니다(예: 2560758099 → 805182907).
- 키가 없는 환경(예: GitHub Actions)에서는 자동 발급을 건너뛰고 `data/share_links.json` 상품만 갱신합니다.

### GitHub 쪽에서 직접 갱신하고 싶다면

`deploy/update-deals.yml` 을 GitHub 웹에서 `.github/workflows/update-deals.yml` 로 새로 만들어
내용을 그대로 붙여넣으면 매일 07:00 KST 에 GitHub Actions 가 갱신합니다.
(이때는 저장소 Settings → Pages → Source 를 `GitHub Actions` 로 바꾸면 됩니다.)

## 링크 처리 원칙

- **노출 상품은 제휴 링크가 연결된 것뿐입니다.** BEST 상품은 스크립트가 쉐어링크를 자동 발급해 연결하고,
  발급이 안 된 상품만 빼서 `data/deals.json` 의 `stats.unlinkedBestCount` 와 실행 로그에 남깁니다.
- **투데모아의 `구매하기` 링크(`/go/...`)는 쓰지 않습니다.** 그 링크에는 투데모아의 제휴 키가 붙어 있어
  수수료가 엉뚱한 곳으로 가기 때문입니다. 대신 상품 고유 주소 `https://toss.shopping/t/<상품번호>` 로 바꿔 넣습니다.
- 현기 님 쉐어링크(`https://toss.shopping/_m/...`)는 `data/share_links.json` 에서 읽어 **추천픽**으로 붙이며,
  갱신 스크립트가 절대 덮어쓰지 않습니다.
- 그 상품이 그날의 BEST 목록에 들어오면, 별도 카드를 만들지 않고 그 카드에 쉐어링크를 그대로 연결합니다.

## 쉐어링크 추가하기

토스쇼핑 앱에서 새 쉐어링크를 받으면 `data/share_links.json` 의 `links` 에 한 줄만 추가하면 됩니다.

```json
{ "url": "https://toss.shopping/_m/새코드" }
```

- 상품 번호(`product_id`)는 비워 두어도 스크립트가 링크를 열어 자동으로 확인합니다.
- 다음 갱신(또는 수동 실행) 때 **추천픽** 카드로 사이트에 나타납니다.
- 쉐어링크 상품 페이지는 가격이 앱에서만 보이므로, 사이트에는 가격을 지어내지 않고
  **"가격은 링크에서 확인"** 으로 표시합니다. (`config.json` 의 `priceUnknownLabel` 로 문구 변경 가능)

## 쿠팡 · 네이버 탭 채우기

두 탭은 지금 **"준비 중" 안내 슬롯**으로 비어 있습니다.
쿠팡파트너스·네이버 쇼핑 커넥트 가입 후 실제 제휴 링크가 생기면,
`data/deals.json` 의 `deals` 배열에 아래 형식으로 넣는 순간 그 탭이 자동으로 살아납니다.
(갱신 스크립트는 `shop` 이 `toss` 가 아닌 항목을 건드리지 않고 그대로 보존합니다.)

```json
{
  "id": "coupang-상품코드",
  "shop": "coupang",
  "name": "상품명 그대로",
  "price": 9900,
  "originalPrice": 19900,
  "discountRate": 50,
  "badges": ["특가"],
  "rating": 4.5,
  "reviews": 120,
  "image": "https://이미지주소",
  "url": "https://link.coupang.com/a/발급받은링크",
  "affiliate": true,
  "pick": false,
  "rank": null
}
```

- `shop`: `coupang` 또는 `naver`
- `affiliate`: `true` 면 구매 버튼 링크에 제휴 표시(`rel="sponsored"`)가 붙습니다.
- 없어진 상품은 항목을 지우면 됩니다.

## 디자인·문구 바꾸기

| 무엇을 | 어디서 |
| --- | --- |
| 사이트 이름·한 줄 소개 | `config.json` 의 `title`, `tagline` (없으면 `app.js` 상단 `DEFAULT_CONFIG`) |
| 제휴 안내 문구 | `config.json` 의 `disclosure` |
| 푸터 안내 문구 | `config.json` 의 `footerNote` |
| 문의 이메일 | `config.json` 의 `contactEmail` (비우면 표시 안 함) |
| 색상 | `styles.css` 상단 `:root` 의 `--navy`, `--coral` 등 |

## 꼭 들어간 법적·수익화 요소

- 상단·하단 제휴 문구: "이 페이지의 일부 링크는 제휴 활동의 일환으로 일정액의 수수료를 제공받습니다…"
- 푸터의 **이용약관**·**개인정보처리방침** 모달(회원가입·결제·개인정보 수집 없음, 판매처 책임 안내 포함)
- 가격·재고가 수집 시점 기준이며 바뀔 수 있다는 안내

> 이용약관·개인정보처리방침은 일반적인 정보 제공 서비스 기준으로 작성한 초안입니다.
> 사업자 정보(상호·연락처)가 생기면 푸터와 개인정보처리방침 문의처에 추가하는 것을 권합니다.
