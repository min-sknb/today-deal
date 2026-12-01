/* 오늘특가 픽 — 화면 로직
   사이트 이름·문구는 아래 DEFAULT_CONFIG 또는 config.json 에서 바꿀 수 있습니다. */

const DEFAULT_CONFIG = {
  title: "오늘특가 픽",
  tagline: "매일 아침 확인하는 토스쇼핑·쿠팡·네이버 인기 특가",
  disclosure: "이 페이지는 쿠팡 파트너스 및 네이버 쇼핑 커넥트 활동의 일환으로, 이에 따른 일정액의 수수료를 제공받습니다. 토스쇼핑 쉐어링크 활동으로도 일정액의 수수료를 제공받으며, 구매 가격에는 영향이 없습니다.",
  priceUnknownLabel: "가격은 링크에서 확인",
  footerNote: "표시된 가격·재고·배송 조건은 수집 시점 기준이며 실시간으로 바뀔 수 있습니다. 구매 전 판매처 페이지에서 꼭 확인해 주세요.",
  contactEmail: ""
};

const SHOP_LABELS = { toss: "토스쇼핑", coupang: "쿠팡", naver: "네이버" };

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

const state = { shop: "all", query: "", sort: "popular" };
let CONFIG = { ...DEFAULT_CONFIG };
let DATA = null;

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => Array.from(root.querySelectorAll(sel));

/* ------------------------------------------------------------------ 유틸 */
const won = (value) =>
  typeof value === "number" && Number.isFinite(value)
    ? `${Math.round(value).toLocaleString("ko-KR")}원`
    : "";

const count = (value) =>
  typeof value === "number" && Number.isFinite(value)
    ? value.toLocaleString("ko-KR")
    : "";

const escapeHtml = (text = "") =>
  String(text).replace(/[&<>"']/g, (ch) => ({
    "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
  }[ch]));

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

/* ------------------------------------------------------------------ 필터·정렬 */
/* 제휴 링크가 연결된 상품만 노출한다(데이터에 일반 상품이 섞여도 화면에는 올리지 않음) */
function visibleItems() {
  return (DATA?.deals || []).filter((item) => item && item.name && item.affiliate === true);
}

function itemsForCurrentShop() {
  const all = visibleItems();
  if (state.shop === "all") return all;
  if (state.shop === "pick") return all.filter((item) => item.pick);
  return all.filter((item) => item.shop === state.shop);
}

function matchesQuery(item, query) {
  if (!query) return true;
  const haystack = [item.name, item.note, ...(item.badges || []), SHOP_LABELS[item.shop] || ""]
    .filter(Boolean).join(" ").toLowerCase();
  return query.toLowerCase().split(/\s+/).every((word) => haystack.includes(word));
}

function sortItems(items) {
  const byRank = (a, b) => (a.rank ?? 999) - (b.rank ?? 999);
  const byReviews = (a, b) => (b.reviews || 0) - (a.reviews || 0);
  const sorted = [...items];
  switch (state.sort) {
    case "discount":
      sorted.sort((a, b) => (b.discountRate || -1) - (a.discountRate || -1) || byReviews(a, b) || byRank(a, b));
      break;
    case "reviews":
      sorted.sort((a, b) => (b.reviews || 0) - (a.reviews || 0) || byRank(a, b));
      break;
    case "price":
      sorted.sort((a, b) => (a.price ?? Infinity) - (b.price ?? Infinity) || byRank(a, b));
      break;
    default:
      sorted.sort(byRank);
  }
  return sorted;
}

/* ------------------------------------------------------------------ 렌더 */
function tabsOf(items) {
  return {
    all: items.length,
    toss: items.filter((item) => item.shop === "toss").length,
    pick: items.filter((item) => item.pick).length,
    coupang: items.filter((item) => item.shop === "coupang").length,
    naver: items.filter((item) => item.shop === "naver").length
  };
}

function renderTabs() {
  const counts = tabsOf(visibleItems());
  $$("#shopTabs .tab").forEach((tab) => {
    const key = tab.dataset.tab;
    const badge = $(".tab-count", tab);
    badge.textContent = counts[key] ? counts[key] : "";
  });
}

function cardHtml(item) {
  const isPick = Boolean(item.pick);
  const hasPrice = typeof item.price === "number";
  const chips = [];
  (item.badges || []).forEach((badge) => {
    if (badge && !(isPick && badge === "추천픽")) chips.push(`<span class="chip">${escapeHtml(badge)}</span>`);
  });
  if (item.note) chips.push(`<span class="chip is-muted">${escapeHtml(item.note)}</span>`);
  if (!isPick && item.shop === "coupang") chips.push('<span class="chip is-muted">쿠팡</span>');
  if (!isPick && item.shop === "naver") chips.push('<span class="chip is-muted">네이버</span>');

  const rankHtml = Number.isFinite(item.rank)
    ? `<span class="rank-badge${item.rank <= 3 ? " is-top" : ""}">${item.rank}위</span>`
    : "";
  const discountHtml = Number.isFinite(item.discountRate)
    ? `<span class="discount-badge">${item.discountRate}%</span>`
    : "";
  const pickHtml = isPick ? '<span class="pick-badge">추천픽</span>' : "";

  const priceHtml = hasPrice
    ? `<div class="price"><strong>${won(item.price)}</strong>${
        Number.isFinite(item.originalPrice) && item.originalPrice > item.price
          ? `<s>${won(item.originalPrice)}</s>` : ""}</div>`
    : `<div class="price"><span class="price-ask">${escapeHtml(CONFIG.priceUnknownLabel)}</span></div>`;

  const ratingHtml = Number.isFinite(item.rating)
    ? `<div class="meta"><span class="star" aria-hidden="true">★</span><b>${item.rating.toFixed(1)}</b>${
        Number.isFinite(item.reviews) ? `<span>· 리뷰 ${count(item.reviews)}</span>` : ""}</div>`
    : "";

  const url = item.url || "#";
  const rel = item.affiliate ? "sponsored noopener noreferrer" : "noopener noreferrer";

  return `
    <article class="card" data-id="${escapeHtml(item.id || "")}">
      <div class="thumb">
        <img src="${escapeHtml(item.image || FALLBACK_IMG)}" alt="${escapeHtml(item.name)}"
             loading="lazy" decoding="async" referrerpolicy="no-referrer">
        ${rankHtml}${discountHtml}${pickHtml}
      </div>
      <div class="card-body">
        <div class="chip-row">${chips.join("")}</div>
        <h3 class="card-name">${escapeHtml(item.name)}</h3>
        ${priceHtml}
        ${ratingHtml}
        <a class="buy${isPick ? " is-pick" : ""}" href="${escapeHtml(url)}" target="_blank" rel="${rel}"
           aria-label="${escapeHtml(item.name)} ${isPick ? "추천 상품 보기" : "구매 페이지로 이동"}">
          ${isPick ? "추천 상품 보기" : "구매하기"}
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
  renderTabs();
  renderMeta();

  // 토스쇼핑 특가 모음 바로가기(오늘특가·신선식품·뷰티): 토스 계열 탭(전체·토스쇼핑·추천픽)에서만 노출
  const quickBanners = $("#quickBanners");
  if (quickBanners) quickBanners.hidden = state.shop === "coupang" || state.shop === "naver";

  const base = itemsForCurrentShop();
  const filtered = sortItems(base.filter((item) => matchesQuery(item, state.query.trim())));

  const grid = $("#deals");
  const empty = $("#emptyState");
  const notice = $("#shopNotice");

  grid.innerHTML = filtered.map(cardHtml).join("");
  bindImageFallback(grid);

  const isShopSlot = state.shop === "coupang" || state.shop === "naver";
  const shopMeta = (DATA.shops && DATA.shops[state.shop]) || {};

  grid.hidden = filtered.length === 0;
  empty.hidden = filtered.length > 0 || (isShopSlot && base.length === 0);
  notice.hidden = !(isShopSlot && base.length === 0);

  if (isShopSlot && base.length === 0) {
    const label = shopMeta.label || SHOP_LABELS[state.shop];
    $("#noticeTitle").textContent = shopMeta.emptyTitle || `${label} 특가를 준비하고 있어요`;
    $("#noticeText").textContent = shopMeta.emptyText || `${label} 상품이 연결되면 이 자리에 바로 표시됩니다.`;
  }

  if (filtered.length === 0 && notice.hidden) {
    $("#emptyTitle").textContent = "조건에 맞는 상품이 없어요";
    $("#emptyText").textContent = "검색어를 바꾸거나 다른 탭을 눌러 보세요.";
  }

  const total = filtered.length;
  const countText = `총 <em>${count(total)}</em>개 상품`;
  const shopName = state.shop === "all" ? "" : state.shop === "pick" ? "추천픽" : SHOP_LABELS[state.shop];
  if (isShopSlot && base.length === 0) {
    const label = shopMeta.label || SHOP_LABELS[state.shop];
    $('#resultCount').innerHTML = `${escapeHtml(label)} · <em>준비 중</em>`;
  } else {
    $("#resultCount").innerHTML = shopName ? `${escapeHtml(shopName)} · ${countText}` : countText;
  }

  // 검색 초기화 버튼
  $("#searchClear").hidden = !state.query;
}

function renderMeta() {
  const updated = formatDateTime(DATA?.updatedAt);
  $("#updatedAt").textContent = updated ? `최종 업데이트 ${updated}` : "";
  const line = $("#sourceLine");
  if (!line) return;
  // 네이버 탭에서는 네이버 쇼핑 커넥트에서 발급한 링크의 수집 시점을 보여준다
  if (state.shop === "naver" && (DATA?.deals || []).some((d) => d.shop === "naver")) {
    const stamp = formatDateTime(DATA?.stats?.naverUpdatedAt || DATA?.updatedAt);
    line.innerHTML = `출처: <a href="https://brandconnect.naver.com/" target="_blank" rel="noopener noreferrer">네이버 쇼핑 커넥트</a>${
      stamp ? ` · 수집 ${escapeHtml(stamp)}` : ""
    }`;
    return;
  }
  // 쿠팡 탭에서는 토스쇼핑 출처가 아니라 쿠팡파트너스 골드박스 수집 시점을 보여준다
  if (state.shop === "coupang" && (DATA?.deals || []).some((d) => d.shop === "coupang")) {
    const stamp = formatDateTime(DATA?.stats?.coupangUpdatedAt || DATA?.updatedAt);
    line.innerHTML = `출처: <a href="https://partners.coupang.com/" target="_blank" rel="noopener noreferrer">쿠팡파트너스 골드박스</a>${
      stamp ? ` · 수집 ${escapeHtml(stamp)}` : ""
    }`;
    return;
  }
  const source = DATA?.source;
  if (source) {
    const parts = [`출처: <a href="${escapeHtml(source.url)}" target="_blank" rel="noopener noreferrer">${escapeHtml(source.name)}</a>`];
    if (source.sourceUpdatedAt) parts.push(`원본 갱신 ${escapeHtml(source.sourceUpdatedAt)}`);
    line.innerHTML = parts.join(" · ");
  }
}

/* ------------------------------------------------------------------ 이벤트 */
function bindEvents() {
  $$("#shopTabs .tab").forEach((tab) => {
    tab.addEventListener("click", () => {
      state.shop = tab.dataset.tab;
      $$("#shopTabs .tab").forEach((other) => {
        const active = other === tab;
        other.classList.toggle("is-active", active);
        other.setAttribute("aria-selected", active ? "true" : "false");
      });
      render();
      const gridTop = $("#main").getBoundingClientRect().top + window.scrollY - 70;
      if (window.scrollY > gridTop) window.scrollTo({ top: gridTop, behavior: "smooth" });
    });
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

  $("#resetFilters").addEventListener("click", () => {
    state.shop = "all";
    state.query = "";
    state.sort = "popular";
    $("#searchInput").value = "";
    $("#sortSelect").value = "popular";
    $$("#shopTabs .tab").forEach((tab) => {
      const active = tab.dataset.tab === "all";
      tab.classList.toggle("is-active", active);
      tab.setAttribute("aria-selected", active ? "true" : "false");
    });
    render();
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
  await loadConfig();
  applyConfig();
  try {
    DATA = await loadData();
    renderMeta();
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
