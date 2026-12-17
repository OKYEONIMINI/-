#!/usr/bin/env python3
"""Fetch latest Gyeongnam local news and merge into data/news.json (stdlib only)."""

from __future__ import annotations

import datetime as dt
import email.utils
import hashlib
import json
import pathlib
import re
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "news.json"

KST = dt.timezone(dt.timedelta(hours=9))
USER_AGENT = "Mozilla/5.0 (compatible; GyeongnamNewsboardBot/1.0; +https://github.com)"

API_URL = "https://vibe.aitestbed.kr/v2/preview/96a1a7cf-e4d2-4633-a98e-6f2b47123423/api/news"
RSS_FEEDS = [
    ("경남도민일보", "https://www.idomin.com/rss/allArticle.xml", "https://www.idomin.com/"),
]

GYEONGNAM_REGIONS = [
    "진주시", "창원시", "김해시", "양산시", "통영시", "사천시",
    "밀양시", "거제시", "의령군", "함안군", "창녕군", "고성군",
    "남해군", "하동군", "산청군", "함양군", "거창군", "합천군",
]

REGION_ALIASES = {r[:-1]: r for r in GYEONGNAM_REGIONS}


def make_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]


def normalize_category(raw: str | None) -> str:
    text = (raw or "").strip()
    if any(k in text for k in ("정치", "자치", "의회", "행정", "선거")):
        return "정치"
    if any(k in text for k in ("경제", "산업", "기업", "금융", "부동산")):
        return "경제"
    if any(k in text for k in ("사회", "사건", "사고", "교육", "노동")):
        return "사회"
    if any(k in text for k in ("문화", "예술", "전시", "공연", "시민기자")):
        return "문화"
    if any(k in text for k in ("스포츠", "체육", "야구", "축구", "농구")):
        return "스포츠"
    if any(k in text for k in ("지역", "정보", "행사", "나눔")) or any(
        alias in text for alias in REGION_ALIASES
    ):
        return "지역"
    return "미분류"


def detect_regions(title: str, desc: str = "") -> list[str]:
    hay = f"{title} {desc}"
    found: list[str] = []
    for full in GYEONGNAM_REGIONS:
        short = full[:-1]
        if full in hay or re.search(rf"(?<![가-힣]){re.escape(short)}(?:시|군|에서|에|의|로|과|와|서|은|는|이|가|도|을|를|\s|,|\.|$)", hay):
            found.append(full)
    return found


def parse_pubdate(raw: str | None) -> str:
    now_iso = dt.datetime.now(KST).isoformat(timespec="seconds")
    if not raw:
        return now_iso
    text = raw.strip()
    if re.match(r"^\d{4}-\d{2}-\d{2}T", text):
        return text
    try:
        parsed = email.utils.parsedate_to_datetime(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=KST)
        return parsed.astimezone(KST).isoformat(timespec="seconds")
    except Exception:
        return now_iso


def http_get(url: str, timeout: int = 20) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.read()


def fetch_api_news() -> tuple[list[dict], list[dict]]:
    print(f"[INFO] Fetching API: {API_URL}")
    raw = http_get(API_URL)
    payload = json.loads(raw.decode("utf-8"))
    sources = payload.get("sources") or []
    articles = payload.get("articles") or []
    print(f"[INFO] API returned {len(articles)} articles, {len(sources)} sources")
    return articles, sources


def fetch_rss_feed(source_name: str, rss_url: str) -> list[dict]:
    print(f"[INFO] Fetching RSS ({source_name}): {rss_url}")
    raw = http_get(rss_url)
    root = ET.fromstring(raw)
    items: list[dict] = []
    for item in root.findall(".//item"):
        title = (item.findtext("title") or "").strip()
        link = (item.findtext("link") or "").strip()
        pub_raw = item.findtext("pubDate")
        cat_raw = item.findtext("category")
        desc = (item.findtext("description") or "").strip()
        if not title or not link:
            continue
        regions = detect_regions(title, desc)
        items.append(
            {
                "id": make_id(link),
                "source": source_name,
                "url": link,
                "title": title,
                "published": parse_pubdate(pub_raw),
                "category": normalize_category(cat_raw),
                "jinju": "진주시" in regions,
                "regions": regions,
            }
        )
    print(f"[INFO] RSS ({source_name}) parsed {len(items)} items")
    return items


def main() -> None:
    if DATA_FILE.exists():
        data = json.loads(DATA_FILE.read_text(encoding="utf-8"))
    else:
        data = {"updatedAt": "", "refreshIntervalMinutes": 30, "dates": [], "sources": [], "articles": []}

    existing_articles: list[dict] = data.get("articles") or []
    by_url: dict[str, dict] = {a["url"]: a for a in existing_articles if a.get("url")}
    added = 0

    sources_by_name: dict[str, dict] = {s["name"]: s for s in (data.get("sources") or []) if s.get("name")}
    now_iso = dt.datetime.now(KST).isoformat(timespec="seconds")

    # 1. Try public API source
    try:
        api_articles, api_sources = fetch_api_news()
        for src in api_sources:
            if src.get("name"):
                sources_by_name[src["name"]] = src
        for art in api_articles:
            url = (art.get("url") or "").strip()
            if not url or url in by_url:
                continue
            by_url[url] = art
            added += 1
    except Exception as exc:
        print(f"[WARN] API fetch skipped ({exc})")

    # 2. Try RSS feeds
    for name, rss_url, site_url in RSS_FEEDS:
        try:
            items = fetch_rss_feed(name, rss_url)
            sources_by_name[name] = {
                "name": name,
                "url": site_url,
                "status": "partial",
                "detail": f"RSS 피드에서 최근 기사 {len(items)}건을 확인했습니다.",
                "checked": now_iso,
                "lastSuccess": now_iso,
                "completeDate": None,
            }
            for art in items:
                url = art["url"]
                if url in by_url:
                    continue
                by_url[url] = art
                added += 1
        except Exception as exc:
            print(f"[WARN] RSS fetch skipped for {name} ({exc})")

    merged = sorted(by_url.values(), key=lambda a: str(a.get("published") or ""), reverse=True)
    dates = sorted({str(a.get("published") or "")[:10] for a in merged if len(str(a.get("published") or "")) >= 10}, reverse=True)

    data["updatedAt"] = now_iso
    data["dates"] = dates
    data["sources"] = list(sources_by_name.values())
    data["articles"] = merged

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[DONE] Added {added} new articles. Total stored: {len(merged)} across {len(dates)} dates.")


if __name__ == "__main__":
    main()
