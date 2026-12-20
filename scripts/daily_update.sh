#!/usr/bin/env bash
# 오늘특가 픽 — 매일 데이터 갱신 + GitHub push + 배포 확인
# 사용: bash scripts/daily_update.sh
# 동작: 투데모아 토스쇼핑 목록 5종 수집 → 쉐어링크 발급 → data/deals.json 갱신 → main·gh-pages 브랜치 push
#       → https://min-sknb.github.io/today-deal/ 이 200이고 갱신 시각이 반영될 때까지 확인
set -uo pipefail

REPO_DIR="/workspace/work/today-deal-site"
SITE_URL="https://min-sknb.github.io/today-deal/"
GIT_ID=(-c user.name="min-sknb" -c user.email="min.sknb@gmail.com")

cd "$REPO_DIR" || { echo "[실패] 저장소 폴더 없음: $REPO_DIR"; exit 2; }

echo "[1/5] 투데모아 토스쇼핑 5개 코너 수집 + 쉐어링크 발급"
if ! python3 scripts/fetch_toss_best.py; then
  echo "[실패] 수집 스크립트 오류 — 사이트는 이전 데이터로 유지됨"
  exit 3
fi

echo "[1b/5] 쿠팡파트너스 Open API 상품 수집 (키가 있을 때만)"
if [ -n "${COUPANG_ACCESS_KEY:-}" ] && [ -n "${COUPANG_SECRET_KEY:-}" ]; then
  if ! python3 scripts/fetch_coupang_api.py; then
    echo "  [경고] 쿠팡 API 수집 실패 — 기존 쿠팡 상품은 그대로 유지"
  fi
else
  echo "  건너뜀: COUPANG_ACCESS_KEY / COUPANG_SECRET_KEY 환경변수 없음"
fi

echo "[2/5] 변경 확인 및 커밋"
git add -A data/
if git diff --cached --quiet; then
  echo "  변경 없음"
else
  STAMP=$(TZ=Asia/Seoul date +'%Y-%m-%d %H:%M KST')
  git "${GIT_ID[@]}" commit -q -m "chore: 특가 목록 갱신 ${STAMP}"
  echo "  커밋: $(git log --oneline -1)"
fi

echo "[3/5] main 푸시"
if ! git push -q origin main; then
  echo "[실패] main 푸시 거부됨"
  exit 4
fi

echo "[4/5] gh-pages 푸시 (Pages 배포 소스)"
if ! git push -q origin main:gh-pages; then
  echo "[실패] gh-pages 푸시 거부됨"
  exit 5
fi

echo "[5/5] 배포 확인"
LOCAL_TS=$(grep -o '"updatedAt": "[^"]*"' data/deals.json | head -1 | sed 's/.*: "//; s/"$//')
echo "  이번 수집 시각: ${LOCAL_TS}"
CODE=000
LIVE_TS=""
for i in $(seq 1 15); do
  CODE=$(curl -s -o /dev/null -w "%{http_code}" "$SITE_URL")
  LIVE_TS=$(curl -s "$SITE_URL/data/deals.json" | grep -o '"updatedAt": "[^"]*"' | head -1 | sed 's/.*: "//; s/"$//')
  echo "  시도 ${i}: http=${CODE} live=${LIVE_TS}"
  # 사이트가 200이고, 배포된 데이터가 방금 올린 데이터와 같으면 반영 완료
  if [ "$CODE" = "200" ] && [ -n "$LOCAL_TS" ] && [ "$LIVE_TS" = "$LOCAL_TS" ]; then
    break
  fi
  sleep 20
done

if [ "$CODE" != "200" ]; then
  echo "[실패] 사이트 응답 ${CODE}"
  exit 6
fi
echo "[완료] ${SITE_URL} · ${LOCAL_TS}"
