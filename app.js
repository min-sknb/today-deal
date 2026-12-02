/* 오늘특가 픽 — 화면 로직
   사이트 이름·문구는 아래 DEFAULT_CONFIG 또는 config.json 에서 바꿀 수 있습니다.
   품목 분류 규칙은 data/categories.json 을 읽고, 읽지 못하면 아래 FALLBACK_CATEGORIES 로 동작합니다. */

const DEFAULT_CONFIG = {
  title: "오늘특가 픽",
  tagline: "매일 아침 확인하는 토스쇼핑·쿠팡·네이버 인기 특가",
  disclosure: "이 페이지는 쿠팡 파트너스 및 네이버 쇼핑 커넥트 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다. 토스쇼핑 쉐어링크 활동으로도 일정액의 수수료를 제공받으며, 구매 가격에는 영향이 없습니다.",
  priceUnknownLabel: "판매처에서 가격 확인",
  footerNote: "표시된 가격·재고·배송 조건은 수집 시점 기준이며 실시간으로 바뀔 수 있습니다. 구매 전 판매처 페이지에서 꼭 확인해 주세요.",
  contactEmail: ""
};

const SHOP_LABELS = { all: "전체", toss: "토스쇼핑", coupang: "쿠팡", naver: "네이버" };
const SHOP_BADGE = { toss: "토스", coupang: "쿠팡", naver: "네이버" };

/* 특가(코너) 노출 순서. data/deals.json 의 sectionLabel·alsoIn 과 같은 이름을 씁니다. */
const CORNER_ORDER = ["선착순특가", "오늘특가", "인기 BEST", "가격혜택", "TD PICK"];
const EXTRA_DEALS = [
  { key: "pick", label: "추천 PICK", test: (item) => Boolean(item.pick) },
  { key: "hot", label: "50% 이상 할인", test: (item) => Number(item.discountRate) >= 50 },
  { key: "reviews", label: "리뷰 1만+", test: (item) => Number(item.reviews) >= 10000 }
];

/* categories.json 을 못 읽었을 때 쓰는 최소 규칙(같은 형식·같은 점수 방식). */
const FALLBACK_CATEGORIES = [
  { key: "food", label: "식품·음료", emoji: "🍚", keywords: ["생수", "음료", "콜라(?!겐|비)", "커피", "김치", "한우", "삼겹살", "사과", "감귤", "치즈", "크래커", "즙", "올리브오일", "햅쌀", "쌀", "비타민", "어묵", "만두", "라면", "떡"] },
  { key: "beauty", label: "뷰티·바디", emoji: "💄", keywords: ["뷰티", "크림", "세럼", "로션", "샴푸", "립밤", "손톱", "면도", "가글", "스타일러", "드라이기", "헤어"] },
  { key: "living", label: "생필품·생활", emoji: "🧺", keywords: ["세제", "섬유유연제", "화장지", "물티슈", "생리대", "탈취제", "방향제", "건전지", "핫팩", "마스크", "이불", "러그", "차량용", "배변패드"] },
  { key: "fashion", label: "패션·잡화", emoji: "👕", keywords: ["집업", "후드", "후디", "패딩", "양말", "키링", "인형", "가방", "신발"] },
  { key: "kitchen", label: "주방·가전", emoji: "🍳", keywords: ["프라이팬", "후라이팬", "식기", "밥솥", "전자레인지", "에어프라이어", "스핀다지기", "용기", "멀티탭", "이어폰", "헤드셋", "보조배터리", "히터", "온풍기", "가습기", "공기청정기", "청소기", "탄소매트", "무드등"] },
  { key: "etc", label: "기타", emoji: "🎁", keywords: ["여행", "리조트", "호텔", "숙박", "풀빌라", "레저", "티켓", "이용권"] }
];

const FALLBACK_IMG =
  "data:image/svg+xml;charset=utf-8," +
  encodeURIComponent(
    '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 400">' +
      '<rect width="400" height="400" fill="#eef2f8"/>' +
      '<g fill="none" stroke="#c3cddd" stroke-width="9" stroke-linejoin="round" stroke-linecap="round">' +
      '<path d="M132 152h136l-12 112a22 22 0 0 1-22 20h-68a22 22 0 0 1-22-20l-12-112Z"/>' +
      '<path d="M168 152v-14a32 32 0 0 1 64 0v14"/></g>' +
      '<text x="200" y="330" font-family="sans-serif" font-size="20" fill="#9fadc2" text-anchor="middle">이미지 준비 중</text>' +
    "</svg>"
  );

const state = { shop: "all", deal: "all", cat: "all", query: "", sort: "popular" };
let CONFIG = { ...DEFAULT_CONFIG };
let DATA = null;
let CATS = [];
const catCache = new Map();

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

/* ------------------------------------------------------------------ 유틸 */
const isNumber = (value) => typeof value === "number" && Number.isFinite(value);

const won = (value) => (isNumber(value) ? `${Math.round(value).toLocaleString("ko-KR")}원` : "");

const count = (value) => (isNumber(value) ? value.toLocaleString("ko-KR") : "");

const escapeHtml = (text = "") =>
  String(text).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));

const escapeRegExp = (text) => String(text).replace(/[.*+?^${}()|[\]\\]/g, "\\$&");

/* 상품명 끝에 붙은 'ㅣ'·'|' 같은 잔글자를 화면에서만 정리한다(데이터는 그대로). */
const cleanName = (name) =>
  String(name || "").replace(/[\s|｜ㅣ]+$/g, "").replace(/\s{2,}/g, " ").trim();

function formatDateTime(iso) {
  if (!iso) return "";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  const pad = (n) => String(n).padStart(2, "0");
  return `${date.getFullYear()}.${pad(date.getMonth() + 1)}.${pad(date.getDate())} ` +
    `${pad(date.getHours())}:${pad(date.getMinutes())}`;
}

/* ------------------------------------------------------------------ 설정·데이터 */
async function loadConfig() {
  try {
    const res = await fetch("config.json", { cache: "no-store" });
    if (res.ok) CONFIG = { ...DEFAULT_CONFIG, ...(await res.json()) };
  } catch (err) {
    /* config.json 이 없으면 기본값으로 동작 */
  }
}

async function loadCategories() {
  const list = FALLBACK_CATEGORIES;
  try {
    const res = await fetch("data/categories.json", { cache: "no-store" });
    if (!res.ok) return list;
    const json = await res.json();
    const categories = Array.isArray(json?.categories) ? json.categories : [];
    return categories.length ? categories : list;
  } catch (err) {
    return list;
  }
}

async function loadData() {
  const res = await fetch("data/deals.json", { cache: "no-store" });
  if (!res.ok) throw new Error(`deals.json ${res.status}`);
  return res.json();
}

function applyConfig() {
  document.title = `${CONFIG.title} · 토스쇼핑·쿠팡·네이버 인기 특가 모음`;
  $("#siteTitle").textContent = CONFIG.title;
  $("#siteTagline").textContent = CONFIG.tagline;
  $("#footerTitle").textContent = CONFIG.title;
  if (CONFIG.disclosure) {
    $("#disclosureText").textContent = CONFIG.disclosure;
    $("#footerDisclosure").textContent = CONFIG.disclosure;
  }
  if (CONFIG.footerNote) $("#footerNote").textContent = CONFIG.footerNote;
  if (CONFIG.contactEmail) {
    $("#privacyContact").innerHTML = `문의: <a href="mailto:${escapeHtml(CONFIG.contactEmail)}">${escapeHtml(CONFIG.contactEmail)}</a>`;
  }
  $("#copyYear").textContent = new Date().getFullYear();
}

/* ------------------------------------------------------------------ 품목 분류 */
function buildCategoryIndex(categories) {
  return categories.map((cat, index) => ({
    key: cat.key,
    label: cat.label || cat.key,
    emoji: cat.emoji || "",
    index,
    patterns: (cat.keywords || []).map((keyword) => {
      let re;
      try {
        re = new RegExp(keyword, "i");
      } catch (err) {
        re = new RegExp(escapeRegExp(keyword), "i");
      }
      return { keyword, re };
    })
  }));
}

/* 상품명에서 가장 길게 일치한 키워드의 품목을 고른다. 길이가 같으면 위쪽 품목이 이긴다. */
function categoryOf(item) {
  const cacheKey = item.id || item.name;
  if (catCache.has(cacheKey)) return catCache.get(cacheKey);

  let key = "etc";
  if (item.category && CATS.some((cat) => cat.key === item.category)) {
    key = item.category;
  } else {
    const hay = String(item.name || "");
    let bestScore = 0;
    let bestIndex = CATS.length;
    for (const cat of CATS) {
      for (const { re } of cat.patterns) {
        const match = re.exec(hay);
        if (!match) continue;
        const score = match[0].length;
        if (score > bestScore || (score === bestScore && cat.index < bestIndex)) {
          bestScore = score;
          bestIndex = cat.index;
          key = cat.key;
        }
      }
    }
  }
  catCache.set(cacheKey, key);
  return key;
}

const categoryLabel = (key) => (CATS.find((cat) => cat.key === key) || { label: "기타" }).label;

/* ------------------------------------------------------------------ 특가(코너) */
function cornersOf(item) {
  if (item.__corners) return item.__corners;
  const set = new Set();
  if (item.sectionLabel) set.add(item.sectionLabel);
  (item.alsoIn || []).forEach((label) => label && set.add(label));
  (item.badges || []).forEach((badge) => {
    if (CORNER_ORDER.includes(badge)) set.add(badge);
  });
  item.__corners = set;
  return set;
}

function matchesDeal(item, key) {
  if (key === "all") return true;
  const extra = EXTRA_DEALS.find((deal) => deal.key === key);
  if (extra) return extra.test(item);
  return cornersOf(item).has(key);
}

const dealLabel = (key) =>
  key === "all" ? "전체" :
  (EXTRA_DEALS.find((deal) => deal.key === key)?.label || key);

/* ------------------------------------------------------------------ 필터·정렬 */
/* 제휴 링크가 연결된 상품만 노출한다(데이터에 일반 상품이 섞여도 화면에는 올리지 않음) */
function visibleItems() {
  return (DATA?.deals || []).filter((item) => item && item.name && item.affiliate === true);
}

const passShop = (item) => state.shop === "all" || item.shop === state.shop;

function matchesQuery(item, query) {
  if (!query) return true;
  const haystack = [
    item.name, item.note, categoryLabel(categoryOf(item)),
    ...(item.badges || []), SHOP_LABELS[item.shop] || ""
  ].filter(Boolean).join(" ").toLowerCase();
  return query.toLowerCase().split(/\s+/).every((word) => haystack.includes(word));
}

const passQuery = (item) => matchesQuery(item, state.query.trim());
const passCat = (item) => state.cat === "all" || categoryOf(item) === state.cat;

const priceOf = (item) => (isNumber(item.price) && item.price > 0 ? item.price : Infinity);

function sortItems(items) {
  const sorted = [...items];
  const sectionRank = (item) => (isNumber(item.sectionRank) ? item.sectionRank : 999);
  switch (state.sort) {
    case "discount":
      sorted.sort((a, b) =>
        (Number(b.discountRate) || -1) - (Number(a.discountRate) || -1) ||
        (b.reviews || 0) - (a.reviews || 0));
      break;
    case "reviews":
      sorted.sort((a, b) => (b.reviews || 0) - (a.reviews || 0) || priceOf(a) - priceOf(b));
      break;
    case "price":
      sorted.sort((a, b) => priceOf(a) - priceOf(b) || (b.discountRate || 0) - (a.discountRate || 0));
      break;
    default:
      /* 추천순: 운영자가 고른 추천픽 → 각 코너 순위 → 리뷰 많은 순 */
      sorted.sort((a, b) =>
        (a.pick ? 0 : 1) - (b.pick ? 0 : 1) ||
        sectionRank(a) - sectionRank(b) ||
        (b.reviews || 0) - (a.reviews || 0));
  }
  return sorted;
}

/* ------------------------------------------------------------------ 필터 옵션 */
function dealOptions(items) {
  const options = [{ key: "all", label: "전체 특가", count: items.length }];
  CORNER_ORDER.forEach((label) => {
    const n = items.filter((item) => cornersOf(item).has(label)).length;
    if (n) options.push({ key: label, label, count: n });
  });
  EXTRA_DEALS.forEach((deal) => {
    const n = items.filter(deal.test).length;
    if (n) options.push({ key: deal.key, label: deal.label, count: n });
  });
  return options;
}

function categoryOptions(items) {
  const counts = new Map();
  items.forEach((item) => {
    const key = categoryOf(item);
    counts.set(key, (counts.get(key) || 0) + 1);
  });
  const options = [{ key: "all", label: "전체 품목", count: items.length }];
  CATS.forEach((cat) => {
    const n = counts.get(cat.key) || 0;
    if (n) options.push({ key: cat.key, label: cat.label, emoji: cat.emoji, count: n });
  });
  return options;
}

/* ------------------------------------------------------------------ 렌더 */
function chipsHtml(options, activeKey, dataAttr) {
  return options.map((option) => {
    const active = option.key === activeKey;
    const emoji = option.emoji ? `<span class="chip-emoji" aria-hidden="true">${option.emoji}</span>` : "";
    return `<button type="button" class="filter-chip${active ? " is-active" : ""}" data-${dataAttr}="${escapeHtml(option.key)}" aria-pressed="${active}">${emoji}${escapeHtml(option.label)}<span class="chip-count">${count(option.count)}</span></button>`;
  }).join("");
}

function renderMeta() {
  const updated = formatDateTime(DATA?.updatedAt);
  $("#updatedAt").textContent = updated ? `최종 업데이트 ${updated}` : "";
  const line = $("#sourceLine");
  if (!line) return;
  if (state.shop === "naver" && (DATA?.deals || []).some((d) => d.shop === "naver")) {
    const stamp = formatDateTime(DATA?.stats?.naverUpdatedAt || DATA?.updatedAt);
    line.innerHTML = `출처: <a href="https://brandconnect.naver.com/" target="_blank" rel="noopener noreferrer">네이버 쇼핑 커넥트</a>${
      stamp ? ` · 수집 ${escapeHtml(stamp)}` : ""}`;
    return;
  }
  if (state.shop === "coupang" && (DATA?.deals || []).some((d) => d.shop === "coupang")) {
    const stamp = formatDateTime(DATA?.stats?.coupangUpdatedAt || DATA?.updatedAt);
    line.innerHTML = `출처: <a href="https://partners.coupang.com/" target="_blank" rel="noopener noreferrer">쿠팡파트너스 골드박스</a>${
      stamp ? ` · 수집 ${escapeHtml(stamp)}` : ""}`;
    return;
  }
  const source = DATA?.source;
  if (source) {
    const parts = [`출처: <a href="${escapeHtml(source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(source.name)}</a>`];
    if (source.sourceUpdatedAt) parts.push(`원본 갱신 ${escapeHtml(source.sourceUpdatedAt)}`);
    line.innerHTML = parts.join(" · ");
  }
}

/* 카드에 붙일 짧은 꼬리표: 특가 코너명·추천픽·수수료·판매처 분류명은 빼고 한 개만 */
const NOTE_SKIP = new Set([
  "추천픽", "골드박스", "생활/건강", "뷰티", "가전·디지털", ...CORNER_ORDER
]);

function badgeChipOf(item) {
  const badge = (item.badges || []).find((b) =>
    b && !NOTE_SKIP.has(b) && !/^수수료/.test(b) && !/PICK$/.test(b));
  return badge || item.note || "";
}

function cardHtml(item) {
  const isPick = Boolean(item.pick);
  const hasPrice = isNumber(item.price) && item.price > 0;
  const name = cleanName(item.name);
  const catKey = categoryOf(item);

  const shopBadge = SHOP_BADGE[item.shop]
    ? `<span class="shop-badge is-${item.shop}">${escapeHtml(SHOP_BADGE[item.shop])}</span>`
    : "";
  const discountHtml = isNumber(item.discountRate) && item.discountRate > 0
    ? `<span class="discount-badge">${item.discountRate}%</span>` : "";
  const pickHtml = isPick ? '<span class="pick-badge">추천픽</span>' : "";

  const note = badgeChipOf(item);
  const chips = `<span class="chip is-cat">${escapeHtml(categoryLabel(catKey))}</span>${
    note ? `<span class="chip is-note">${escapeHtml(note)}</span>` : ""}`;

  const priceHtml = hasPrice
    ? `<div class="price"><strong>${won(item.price)}</strong>${
        isNumber(item.originalPrice) && item.originalPrice > item.price
          ? `<s>${won(item.originalPrice)}</s>` : ""}</div>`
    : `<div class="price"><span class="price-ask">${escapeHtml(CONFIG.priceUnknownLabel)}</span></div>`;

  const ratingHtml = isNumber(item.rating)
    ? `<div class="meta"><span class="star" aria-hidden="true">★</span><b>${item.rating.toFixed(1)}</b>${
        isNumber(item.reviews) ? `<span>리뷰 ${count(item.reviews)}</span>` : ""}</div>`
    : (isNumber(item.reviews) && item.reviews > 0
      ? `<div class="meta"><span>리뷰 ${count(item.reviews)}</span></div>` : "");

  const url = item.url || "#";
  const rel = item.affiliate ? "sponsored noopener noreferrer" : "noopener noreferrer";

  return `
    <article class="card" data-id="${escapeHtml(item.id || "")}" data-cat="${escapeHtml(catKey)}">
      <div class="thumb">
        <img src="${escapeHtml(item.image || FALLBACK_IMG)}" alt="${escapeHtml(name)}"
             loading="lazy" decoding="async" referrerpolicy="no-referrer">
        ${shopBadge}${discountHtml}${pickHtml}
      </div>
      <div class="card-body">
        <div class="chip-row">${chips}</div>
        <h3 class="card-name">${escapeHtml(name)}</h3>
        ${priceHtml}
        ${ratingHtml}
        <a class="buy" href="${escapeHtml(url)}" target="_blank" rel="${rel}"
           aria-label="${escapeHtml(name)} 구매 페이지로 이동">
          구매하기
          <svg viewBox="0 0 24 24" fill="none" aria-hidden="true"><path d="M7 17 17 7M9 7h8v8" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"/></svg>
        </a>
      </div>
    </article>`;
}

function bindImageFallback(root) {
  $$(".thumb img", root).forEach((img) => {
    img.addEventListener("error", () => {
      if (img.dataset.fallback === "1") return;
      img.dataset.fallback = "1";
      img.src = FALLBACK_IMG;
    }, { once: true });
  });
}

function render() {
  if (!DATA) return;

  const all = visibleItems();

  /* ① 판매처 탭: 필터와 무관한 전체 개수 */
  const shopCounts = {
    all: all.length,
    toss: all.filter((item) => item.shop === "toss").length,
    coupang: all.filter((item) => item.shop === "coupang").length,
    naver: all.filter((item) => item.shop === "naver").length
  };
  $$("#shopTabs [data-shop]").forEach((chip) => {
    const active = chip.dataset.shop === state.shop;
    chip.classList.toggle("is-active", active);
    chip.setAttribute("aria-pressed", active ? "true" : "false");
    const badge = $(".chip-count", chip);
    if (badge) badge.textContent = count(shopCounts[chip.dataset.shop] || 0);
  });

  /* ② 특가: 지금 고른 판매처·품목·검색어 안에서 실제로 있는 항목만 */
  const dealBase = all.filter((item) => passShop(item) && passQuery(item) && passCat(item));
  const dealOpts = dealOptions(dealBase);
  if (!dealOpts.some((option) => option.key === state.deal)) state.deal = "all";

  /* ③ 품목: 지금 고른 판매처·특가·검색어 안에서 실제로 있는 항목만 */
  const catBase = all.filter((item) => passShop(item) && passQuery(item) && matchesDeal(item, state.deal));
  const catOpts = categoryOptions(catBase);
  if (!catOpts.some((option) => option.key === state.cat)) state.cat = "all";

  const dealRow = $("#dealRow");
  const catRow = $("#catRow");
  dealRow.hidden = dealOpts.length <= 1;
  catRow.hidden = catOpts.length <= 1;
  $("#dealFilters").innerHTML = chipsHtml(dealOpts, state.deal, "deal");
  $("#catFilters").innerHTML = chipsHtml(catOpts, state.cat, "cat");

  /* ④ 목록 */
  const filtered = sortItems(catBase.filter(passCat));
  const grid = $("#deals");
  grid.innerHTML = filtered.map(cardHtml).join("");
  bindImageFallback(grid);

  const empty = $("#emptyState");
  const notice = $("#shopNotice");
  const shopTotal = shopCounts[state.shop] || 0;
  const isShopSlot = state.shop === "coupang" || state.shop === "naver";
  const shopMeta = (DATA.shops && DATA.shops[state.shop]) || {};

  grid.hidden = filtered.length === 0;
  empty.hidden = filtered.length > 0 || (isShopSlot && shopTotal === 0);
  notice.hidden = !(isShopSlot && shopTotal === 0);

  if (isShopSlot && shopTotal === 0) {
    const label = shopMeta.label || SHOP_LABELS[state.shop];
    $("#noticeTitle").textContent = shopMeta.emptyTitle || `${label} 특가를 준비하고 있어요`;
    $("#noticeText").textContent = shopMeta.emptyText || `${label} 상품이 연결되면 이 자리에 바로 표시됩니다.`;
  }

  if (filtered.length === 0 && notice.hidden) {
    $("#emptyTitle").textContent = "조건에 맞는 상품이 없어요";
    $("#emptyText").textContent = "품목이나 특가를 바꾸거나 검색어를 지워 보세요.";
  }

  /* 결과 줄 */
  const activeLabels = [];
  if (state.shop !== "all") activeLabels.push(SHOP_LABELS[state.shop]);
  if (state.deal !== "all") activeLabels.push(dealLabel(state.deal));
  if (state.cat !== "all") activeLabels.push(categoryLabel(state.cat));
  $("#resultCount").innerHTML = isShopSlot && shopTotal === 0
    ? `${escapeHtml(shopMeta.label || SHOP_LABELS[state.shop])} · <em>준비 중</em>`
    : `총 <em>${count(filtered.length)}</em>개 상품${
        activeLabels.length ? `<span class="result-sub">${escapeHtml(activeLabels.join(" · "))}</span>` : ""}`;

  $$("[data-reset]").forEach((button) => {
    button.hidden = !(state.shop !== "all" || state.deal !== "all" || state.cat !== "all" || state.query || state.sort !== "popular");
  });

  /* 검색 초기화 버튼 */
  $("#searchClear").hidden = !state.query;

  /* 토스쇼핑 특가 모음 바로가기: 토스 계열에서만 */
  const quickBanners = $("#quickBanners");
  if (quickBanners) quickBanners.hidden = state.shop === "coupang" || state.shop === "naver";

  renderMeta();
}

/* ------------------------------------------------------------------ 이벤트 */
function setShop(key) {
  state.shop = key;
  if (!dealOptions(visibleItems().filter((item) => passShop(item) && passQuery(item) && passCat(item)))
    .some((option) => option.key === state.deal)) state.deal = "all";
  render();
  const top = $("#main").getBoundingClientRect().top + window.scrollY - 70;
  if (window.scrollY > top) window.scrollTo({ top, behavior: "smooth" });
}

function bindEvents() {
  $("#shopTabs").addEventListener("click", (event) => {
    const chip = event.target.closest("[data-shop]");
    if (chip) setShop(chip.dataset.shop);
  });

  $("#dealFilters").addEventListener("click", (event) => {
    const chip = event.target.closest("[data-deal]");
    if (!chip) return;
    state.deal = chip.dataset.deal;
    render();
  });

  $("#catFilters").addEventListener("click", (event) => {
    const chip = event.target.closest("[data-cat]");
    if (!chip) return;
    state.cat = chip.dataset.cat;
    render();
  });

  const search = $("#searchInput");
  let timer = null;
  search.addEventListener("input", () => {
    clearTimeout(timer);
    timer = setTimeout(() => {
      state.query = search.value;
      render();
    }, 120);
  });
  $("#searchClear").addEventListener("click", () => {
    search.value = "";
    state.query = "";
    render();
    search.focus();
  });

  $("#sortSelect").addEventListener("change", (event) => {
    state.sort = event.target.value;
    render();
  });

  $$("[data-reset]").forEach((button) => {
    button.addEventListener("click", () => {
      state.shop = "all";
      state.deal = "all";
      state.cat = "all";
      state.query = "";
      state.sort = "popular";
      $("#searchInput").value = "";
      $("#sortSelect").value = "popular";
      render();
    });
  });

  document.addEventListener("keydown", (event) => {
    if (event.key === "/" && document.activeElement !== search) {
      event.preventDefault();
      search.focus();
    }
  });

  $$("[data-dialog]").forEach((button) => {
    button.addEventListener("click", () => {
      const dialog = document.getElementById(button.dataset.dialog);
      if (dialog && typeof dialog.showModal === "function") dialog.showModal();
    });
  });

  $$("[data-close]").forEach((button) => {
    button.addEventListener("click", () => button.closest("dialog")?.close());
  });

  $$("dialog.modal").forEach((dialog) => {
    dialog.addEventListener("click", (event) => {
      if (event.target === dialog) dialog.close();
    });
  });

  $$("[data-scroll-top]").forEach((button) => {
    button.addEventListener("click", () => window.scrollTo({ top: 0, behavior: "smooth" }));
  });
}

/* ------------------------------------------------------------------ 시작 */
async function init() {
  bindEvents();
  applyConfig();
  try {
    const [categories] = await Promise.all([loadCategories(), loadConfig()]);
    CATS = buildCategoryIndex(categories);
    applyConfig();
    DATA = await loadData();
    render();
  } catch (error) {
    $("#resultCount").textContent = "상품 정보를 불러오지 못했어요";
    $("#emptyState").hidden = false;
    $("#emptyTitle").textContent = "상품 정보를 불러오지 못했어요";
    $("#emptyText").textContent = "잠시 후 새로고침해 주세요. 계속 안 보이면 인터넷 연결을 확인해 주세요.";
    console.error(error);
  }
}

init();
