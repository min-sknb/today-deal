#!/usr/bin/env python3
"""오늘특가 픽 — 품목 분류 점검/리포트.

data/categories.json 의 키워드 규칙을 data/deals.json 의 상품명에 적용해
품목별 분포와 '기타'로 빠진 상품을 확인한다. 사이트(app.js)도 같은 규칙 파일을
읽으므로, 이 리포트와 실제 화면 분류가 일치한다.

사용:
  python3 scripts/classify_report.py            # 분포 + 기타 상품
  python3 scripts/classify_report.py --all      # 상품별 분류까지 전부
  python3 scripts/classify_report.py --json     # 기계용 JSON
"""

import json
import re
import sys
from collections import OrderedDict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CATEGORIES_FILE = ROOT / "data" / "categories.json"
DEALS_FILE = ROOT / "data" / "deals.json"


def load_categories():
    data = json.loads(CATEGORIES_FILE.read_text(encoding="utf-8"))
    cats = []
    for index, cat in enumerate(data.get("categories") or []):
        patterns = []
        for keyword in cat.get("keywords") or []:
            try:
                patterns.append((keyword, re.compile(keyword, re.IGNORECASE)))
            except re.error:
                patterns.append((keyword, re.compile(re.escape(keyword), re.IGNORECASE)))
        cats.append((cat["key"], cat["label"], patterns, index))
    return cats


def classify(name, cats):
    """가장 길게 일치한 키워드의 품목을 고른다. 길이가 같으면 위쪽 품목이 이긴다."""
    hay = name or ""
    best = (0, len(cats), None, "etc")
    for key, _label, patterns, index in cats:
        for keyword, pattern in patterns:
            match = pattern.search(hay)
            if not match:
                continue
            score = len(match.group(0))
            if score > best[0] or (score == best[0] and index < best[1]):
                best = (score, index, keyword, key)
    if best[2] is None:
        return ("etc", None)
    return (best[3], best[2])


def main():
    cats = load_categories()
    data = json.loads(DEALS_FILE.read_text(encoding="utf-8"))
    deals = [d for d in data.get("deals") or [] if d.get("name") and d.get("affiliate") is True]

    rows = []
    for item in deals:
        key, kw = classify(item.get("name"), cats)
        rows.append({
            "id": item.get("id"),
            "shop": item.get("shop"),
            "name": item.get("name"),
            "category": key,
            "matched": kw,
            "section": item.get("sectionLabel"),
            "pick": bool(item.get("pick")),
            "price": item.get("price"),
        })

    dist = OrderedDict((c[0], 0) for c in cats)
    for row in rows:
        dist[row["category"]] += 1
    labels = {c[0]: c[1] for c in cats}

    if "--json" in sys.argv:
        print(json.dumps({
            "total": len(rows),
            "distribution": dist,
            "labels": labels,
            "rows": rows,
        }, ensure_ascii=False, indent=1))
        return

    total = len(rows) or 1
    print(f"[품목 분류] 전체 {len(rows)}개 상품")
    for key, value in dist.items():
        print(f"  {labels[key]:<8} {value:>4}개  ({value / total * 100:4.1f}%)")
    print(f"  {'합계':<8} {sum(dist.values()):>4}개")

    etc_rows = [r for r in rows if r["category"] == "etc"]
    print(f"\n[기타] {len(etc_rows)}개")
    for row in etc_rows:
        print(f"  - {row['name'][:60]}")

    if "--all" in sys.argv:
        print("\n[상품별]")
        for row in rows:
            mark = row["matched"] or "-"
            print(f"  {labels[row['category']]:<8} | {mark:<10} | {row['name'][:58]}")

    # 매칭 키워드가 없는(순수 미분류) 상품 점검
    unmatched = [r for r in rows if r["matched"] is None]
    print(f"\n[키워드 미매칭] {len(unmatched)}개")
    for row in unmatched:
        print(f"  - {row['name'][:60]}")


if __name__ == "__main__":
    main()
