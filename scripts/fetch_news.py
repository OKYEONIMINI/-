#!/usr/bin/env python3
"""Fetch latest Gyeongnam local news from 8 newspapers (Direct RSS + Google News RSS merge, stdlib only)."""

from __future__ import annotations

import datetime as dt
import email.utils
import hashlib
import html
import json
import pathlib
import re
import ssl
import sys
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET

ROOT = pathlib.Path(__file__).resolve().parent.parent
DATA_FILE = ROOT / "data" / "news.json"

KST = dt.timezone(dt.timedelta(hours=9))
REFRESH_INTERVAL_MINUTES = 120  # 2-hour cron ("0 */2 * * *")

BROWSER_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": (
        "application/rss+xml, application/xml, text/xml;q=0.9, "
        "text/html, application/xhtml+xml;q=0.8, */*;q=0.5"
    ),
    "Accept-Language": "ko-KR,ko;q=0.9,en-US;q=0.8,en;q=0.7",
    "Cache-Control": "no-cache",
    "Pragma": "no-cache",
}

def gnews_urls(domain: str) -> list[str]:
    q_recent = urllib.parse.quote(f"site:{domain} when:7d")
    q_jinju = urllib.parse.quote(f"site:{domain} 진주 when:7d")
    q_west = urllib.parse.quote(f"site:{domain} (사천 OR 산청 OR 함양 OR 거창 OR 합천 OR 하동 OR 남해) when:7d")
    q_major = urllib.parse.quote(f"site:{domain} (창원 OR 김해 OR 통영 OR 거제 OR 밀양 OR 양산) when:7d")
    return [
        f"https://news.google.com/rss/search?q={q}&hl=ko&gl=KR&ceid=KR:ko"
        for q in (q_recent, q_jinju, q_west, q_major)
    ]

# (name, site_url, domain, direct_rss_urls, html_list_urls, href_pattern)
NEWSPAPERS = [
    (
        "투데이서경",
        "https://www.todayscs.com/",
        "todayscs.com",
        ["https://www.todayscs.com/rss/allArticle.xml"],
        ["https://www.todayscs.com/news/articleList.html"],
        r"articleView\.html\?idxno=\d+",
    ),
    (
        "경남일보",
        "https://www.gnnews.co.kr/",
        "gnnews.co.kr",
        ["https://www.gnnews.co.kr/rss/allArticle.xml"],
        ["https://www.gnnews.co.kr/news/articleList.html"],
        r"articleView\.html\?idxno=\d+",
    ),
    (
        "경남신문",
        "https://www.knnews.co.kr/autoi/index.php",
        "knnews.co.kr",
        [],  # blocks overseas runner IPs; fetched via Google News RSS below
        [],
        r"articleView\.php\?idxno=\d+",
    ),
    (
        "경남도민신문",
        "http://www.gndomin.com/",
        "gndomin.com",
        [
            "http://www.gndomin.com/rss/allArticle.xml",
            "https://www.gndomin.com/rss/allArticle.xml",
        ],
        [
            "http://www.gndomin.com/news/articleList.html",
            "https://www.gndomin.com/news/articleList.html",
        ],
        r"articleView\.html\?idxno=\d+",
    ),
    (
        "뉴스경남",
        "https://www.newsgn.com/",
        "newsgn.com",
        ["https://www.newsgn.com/rss/allArticle.xml"],
        ["https://www.newsgn.com/news/articleList.html"],
        r"articleView\.html\?idxno=\d+",
    ),
    (
        "경남미디어",
        "https://www.mediagn.co.kr/",
        "mediagn.co.kr",
        ["https://www.mediagn.co.kr/rss/allArticle.xml"],
        ["https://www.mediagn.co.kr/news/articleList.html"],
        r"articleView\.html\?idxno=\d+",
    ),
    (
        "경남매일",
        "https://www.gnmaeil.com/",
        "gnmaeil.com",
        ["https://www.gnmaeil.com/rss/allArticle.xml"],
        ["https://www.gnmaeil.com/news/articleList.html"],
        r"articleView\.html\?idxno=\d+",
    ),
    (
        "경남도민일보",
        "https://www.idomin.com/",
        "idomin.com",
        ["https://www.idomin.com/rss/allArticle.xml"],
        ["https://www.idomin.com/news/articleList.html"],
        r"articleView\.html\?idxno=\d+",
    ),
                (
        "서경방송",
        "https://www.iscs.co.kr/",
        "iscs.co.kr",
        [],
        [
            "https://www.iscs.co.kr/ch8/?bct=03&mct=02",
            "https://www.iscs.co.kr/ch8/?bct=03&mct=02&sct=01",
            "https://www.iscs.co.kr/ch8/?bct=03&mct=01&sct=01",
        ],
        r"seq=\d+",
    ),


        (
        "MBC경남",
        "https://mbcgn.kr/",
        "mbcgn.kr",
        [],
                [
            f"https://mbcgn.kr/01_new/new01_3.asp?to_date={d}&ndate={d}&calp=&list=N"
            for d in [
                (dt.datetime.now(KST) - dt.timedelta(days=i)).strftime("%Y-%m-%d")
                for i in range(3)
            ]
        ],

        r"new01_view\.asp\?.*idx=\d+",
    ),


        (
        "KBS창원",
        "https://news.kbs.co.kr/",
        "news.kbs.co.kr",
        [],
        [
            "https://news.kbs.co.kr/",
        ],
        r"ncd=\d+",
    ),
    (
        "KNN",
        "https://news.knn.co.kr/",
        "news.knn.co.kr",
        [],
        [
            "https://news.knn.co.kr/",
        ],
        r"news/article/\d+",
    ),
    (
        "LG헬로비전 경남",
        "https://news.lghellovision.net/",
        "news.lghellovision.net",
        [],
        [
            "https://news.lghellovision.net/news/articleList.html?sc_area_code=A1N5&view_type=sm",
        ],
        r"articleView\.html\?idxno=\d+",
    ),


]

GYEONGNAM_REGIONS = [
    "진주시", "창원시", "김해시", "양산시", "통영시", "사천시",
    "밀양시", "거제시", "의령군", "함안군", "창녕군", "고성군",
    "남해군", "하동군", "산청군", "함양군", "거창군", "합천군",
]

REGION_ALIASES = {r[:-1]: r for r in GYEONGNAM_REGIONS}

DATE_PATTERNS = (
    re.compile(r"(20\d{2})[-./](\d{1,2})[-./](\d{1,2})[T\s]+(\d{1,2}):(\d{2})(?::(\d{2}))?"),
    re.compile(r"(20\d{2})[-./](\d{1,2})[-./](\d{1,2})"),
)

MAX_ITEMS_PER_SOURCE = 200
REQUEST_TIMEOUT = 20


def make_id(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:20]


def clean_text(raw: str | None) -> str:
    if not raw:
        return ""
    text = html.unescape(raw)
    text = re.sub(r"<!\[CDATA\[(.*?)\]\]>", r"\1", text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def strip_source_suffix(title: str, source_name: str) -> str:
    """Remove trailing ' - 경남신문' style suffix added by Google News RSS."""
    return re.sub(rf"\s*[-|]\s*{re.escape(source_name)}\s*$", "", title).strip()


def title_key(source_name: str, title: str) -> tuple[str, str]:
    base = strip_source_suffix(title, source_name)
    norm = re.sub(r"[\s\"'“”‘’\[\](),.·…\-|!?:;]", "", base).lower()
    return (source_name, norm)


def is_gnews_url(url: str) -> bool:
    return "news.google.com/" in (url or "")


def normalize_category(raw: str | None, title: str = "") -> str:
    text = f"{raw or ''} {title}".strip()
    if any(k in text for k in ("정치", "자치", "의회", "행정", "선거", "도의회", "시의회", "군의회")):
        return "정치"
    if any(k in text for k in ("경제", "산업", "기업", "금융", "부동산", "농업", "수산", "투자", "수출")):
        return "경제"
    if any(k in text for k in ("사회", "사건", "사고", "교육", "노동", "경찰", "소방", "재판", "검찰")):
        return "사회"
    if any(k in text for k in ("문화", "예술", "전시", "공연", "시민기자", "축제", "도서", "문학", "영화")):
        return "문화"
    if any(k in text for k in ("스포츠", "체육", "야구", "축구", "농구", "배구", "마라톤", "대회")):
        return "스포츠"
    if any(k in text for k in ("지역", "정보", "행사", "나눔", "동정", "인사", "기탁", "장학")) or any(
        alias in text for alias in REGION_ALIASES
    ):
        return "지역"
    return "미분류"


def detect_regions(title: str, desc: str = "") -> list[str]:
    hay = f"{title} {desc}"
    found: list[str] = []
    for full in GYEONGNAM_REGIONS:
        short = full[:-1]
        if (
            short == "고성"
            and re.search(r"강원(?:도|특별자치도)?\s*고성", hay)
            and not re.search(r"경남\s*고성|경상남도\s*고성", hay)
        ):
            continue
        pattern = (
            rf"(?<![가-힣]){re.escape(short)}"
            r"(?:시|군|에서|에|의|로|과|와|서|은|는|이|가|도|을|를|·|,|\.|\s|\]|\)|$)"
        )
        if full in hay or re.search(pattern, hay):
            found.append(full)
    return found


def parse_pubdate(raw: str | None) -> str:
    now_iso = dt.datetime.now(KST).isoformat(timespec="seconds")
    if not raw:
        return now_iso
    text = clean_text(raw)
    if not text:
        return now_iso

    if re.match(r"^\d{4}-\d{2}-\d{2}T", text):
        try:
            iso = text.replace("Z", "+00:00")
            parsed = dt.datetime.fromisoformat(iso)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=KST)
            return parsed.astimezone(KST).isoformat(timespec="seconds")
        except ValueError:
            pass

    try:
        parsed = email.utils.parsedate_to_datetime(text)
        if parsed is not None:
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=KST)
            return parsed.astimezone(KST).isoformat(timespec="seconds")
    except Exception:
        pass

    for pat in DATE_PATTERNS:
        m = pat.search(text)
        if not m:
            continue
        parts = [int(p) if p is not None else 0 for p in m.groups()]
        year, month, day = parts[0], parts[1], parts[2]
        hour = parts[3] if len(parts) > 3 else 0
        minute = parts[4] if len(parts) > 4 else 0
        second = parts[5] if len(parts) > 5 else 0
        try:
            return dt.datetime(year, month, day, hour, minute, second, tzinfo=KST).isoformat(
                timespec="seconds"
            )
        except ValueError:
            continue

    return now_iso


def decode_bytes(raw: bytes, content_type: str = "") -> str:
    candidates: list[str] = []
    m = re.search(r"charset=([A-Za-z0-9_\-]+)", content_type, flags=re.I)
    if m:
        candidates.append(m.group(1).lower())
    head = raw[:1024].decode("ascii", errors="ignore")
    m2 = re.search(r'encoding=["\']([A-Za-z0-9_\-]+)["\']', head, flags=re.I)
    if m2:
        candidates.append(m2.group(1).lower())
    candidates.extend(["utf-8", "cp949", "euc-kr"])

    seen: set[str] = set()
    for enc in candidates:
        if enc in seen:
            continue
        seen.add(enc)
        try:
            return raw.decode(enc)
        except (LookupError, UnicodeDecodeError):
            continue
    return raw.decode("utf-8", errors="replace")


def http_get_text(url: str, referer: str, timeout: int = REQUEST_TIMEOUT) -> str:
    headers = dict(BROWSER_HEADERS)
    headers["Referer"] = referer
    req = urllib.request.Request(url, headers=headers)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            raw = resp.read()
            ctype = resp.headers.get("Content-Type", "")
            return decode_bytes(raw, ctype)
    except urllib.error.URLError as exc:
        if isinstance(exc.reason, ssl.SSLError):
            ctx = ssl.create_default_context()
            ctx.check_hostname = False
            ctx.verify_mode = ssl.CERT_NONE
            with urllib.request.urlopen(req, timeout=timeout, context=ctx) as resp:
                raw = resp.read()
                ctype = resp.headers.get("Content-Type", "")
                return decode_bytes(raw, ctype)
        raise


def sanitize_xml(text: str) -> str:
    text = re.sub(r"[\x00-\x08\x0B\x0C\x0E-\x1F]", "", text)
    text = re.sub(r"&(?!amp;|lt;|gt;|quot;|apos;|#\d+;|#x[0-9a-fA-F]+;)", "&amp;", text)
    return text.lstrip("\ufeff \t\r\n")


def parse_rss_items(xml_text: str, source_name: str, base_url: str, is_gnews: bool = False) -> list[dict]:
    items: list[dict] = []
    seen_urls: set[str] = set()

    def add_item(
        title_raw: str,
        link_raw: str,
        pub_raw: str | None,
        cat_raw: str | None,
        desc_raw: str | None,
    ) -> None:
        title = clean_text(title_raw)
        if is_gnews:
            title = strip_source_suffix(title, source_name)
        link = html.unescape((link_raw or "").strip())
        if not title or not link:
            return
        link = urllib.parse.urljoin(base_url, link)
        if link in seen_urls:
            return
        seen_urls.add(link)
        desc = clean_text(desc_raw)
        regions = detect_regions(title, "" if is_gnews else desc)
        items.append(
            {
                "id": make_id(link),
                "source": source_name,
                "url": link,
                "title": title,
                "published": parse_pubdate(pub_raw),
                "category": normalize_category(clean_text(cat_raw), title),
                "jinju": "진주시" in regions,
                "regions": regions,
            }
        )

    cleaned = sanitize_xml(xml_text)
    parsed_ok = False
    try:
        root = ET.fromstring(cleaned)
        for item in root.findall(".//item"):
            add_item(
                item.findtext("title") or "",
                item.findtext("link") or "",
                item.findtext("pubDate") or item.findtext("{http://purl.org/dc/elements/1.1/}date"),
                item.findtext("category"),
                item.findtext("description"),
            )
            if len(items) >= MAX_ITEMS_PER_SOURCE:
                break
        parsed_ok = True
    except ET.ParseError:
        parsed_ok = False

    if not parsed_ok or not items:
        for block in re.findall(r"<item\b[^>]*>(.*?)</item>", xml_text, flags=re.S | re.I):
            def tag(name: str) -> str:
                m = re.search(rf"<{name}\b[^>]*>(.*?)</{name}>", block, flags=re.S | re.I)
                return m.group(1) if m else ""

            add_item(
                tag("title"),
                tag("link"),
                tag("pubDate") or tag("dc:date"),
                tag("category"),
                tag("description"),
            )
            if len(items) >= MAX_ITEMS_PER_SOURCE:
                break

    return items


def parse_html_list(html_text: str, source_name: str, base_url: str, href_pattern: str) -> list[dict]:
    items: list[dict] = []
    seen_urls: set[str] = set()
    link_re = re.compile(
        rf'<a\b[^>]*href=["\']([^"\']*{href_pattern}[^"\']*)["\'][^>]*>(.*?)</a>',
        flags=re.S | re.I,
    )
    now_iso = dt.datetime.now(KST).isoformat(timespec="seconds")

    for m in link_re.finditer(html_text):
        href = html.unescape(m.group(1).strip())
        title = clean_text(m.group(2))
        if len(title) < 6 or title in ("전체기사", "더보기", "기사보기", "이전", "다음"):
            continue
        link = urllib.parse.urljoin(base_url, href)
        if link in seen_urls:
            continue
        seen_urls.add(link)

        snippet = html_text[m.start() : min(len(html_text), m.end() + 400)]
        pub_iso = now_iso
        for pat in DATE_PATTERNS:
            dm = pat.search(clean_text(snippet))
            if dm:
                pub_iso = parse_pubdate(dm.group(0))
                break

        regions = detect_regions(title, "")
        items.append(
            {
                "id": make_id(link),
                "source": source_name,
                "url": link,
                "title": title,
                "published": pub_iso,
                "category": normalize_category("", title),
                "jinju": "진주시" in regions,
                "regions": regions,
            }
        )
        if len(items) >= MAX_ITEMS_PER_SOURCE:
            break

    return items


def fetch_newspaper(
    name: str,
    site_url: str,
    domain: str,
    direct_rss_urls: list[str],
    html_list_urls: list[str],
    href_pattern: str,
) -> tuple[list[dict], str, str]:
    errors: list[str] = []
    direct_items: list[dict] = []
    gnews_items: list[dict] = []

    # 1) Direct RSS (preferred for clean URLs and exact timestamps)
    for rss_url in direct_rss_urls:
        try:
            body = http_get_text(rss_url, referer=site_url)
            if "<item" not in body.lower():
                errors.append(f"RSS {rss_url}: no <item> tags")
                continue
            items = parse_rss_items(body, name, site_url, is_gnews=False)
            if items:
                direct_items = items
                break
            errors.append(f"RSS {rss_url}: parsed 0 items")
        except urllib.error.HTTPError as exc:
            errors.append(f"RSS {rss_url}: HTTP {exc.code} {exc.reason}")
        except Exception as exc:
            errors.append(f"RSS {rss_url}: {type(exc).__name__}: {exc}")

    # 2) HTML fallback if direct RSS gave nothing
    if not direct_items:
        for list_url in html_list_urls:
            try:
                body = http_get_text(list_url, referer=site_url)
                items = parse_html_list(body, name, site_url, href_pattern)
                if items:
                    direct_items = items
                    break
                errors.append(f"HTML {list_url}: parsed 0 items")
            except urllib.error.HTTPError as exc:
                errors.append(f"HTML {list_url}: HTTP {exc.code} {exc.reason}")
            except Exception as exc:
                errors.append(f"HTML {list_url}: {type(exc).__name__}: {exc}")

    # 3) Always merge Google News RSS queries to broaden archive & catch older articles
    for gurl in gnews_urls(domain):
        try:
            body = http_get_text(gurl, referer="https://news.google.com/")
            if "<item" not in body.lower():
                continue
            items = parse_rss_items(body, name, site_url, is_gnews=True)
            gnews_items.extend(items)
        except Exception as exc:
            errors.append(f"GNews: {type(exc).__name__}: {exc}")

    # Deduplicate inside this source (prefer direct URLs over Google News URLs)
    combined: list[dict] = []
    seen_url: set[str] = set()
    seen_title: set[tuple[str, str]] = set()
    for art in direct_items + gnews_items:
        u = art["url"]
        tk = title_key(name, art["title"])
        if u in seen_url or (tk[1] and tk in seen_title):
            continue
        seen_url.add(u)
        if tk[1]:
            seen_title.add(tk)
        combined.append(art)

    if combined:
        parts = []
        if direct_items:
            parts.append(f"원문 {len(direct_items)}건")
        if gnews_items:
            parts.append(f"구글뉴스 보강 {len(gnews_items)}건")
        detail = f"{' + '.join(parts)} 병합 (중복 제거 후 {len(combined)}건)"
        mode = "both" if (direct_items and gnews_items) else ("rss" if direct_items else "gnews")
        return combined, mode, detail

    return [], "error", " | ".join(errors) if errors else "No data returned"


def load_existing_data() -> dict:
    if DATA_FILE.exists():
        try:
            loaded = json.loads(DATA_FILE.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                return loaded
        except Exception as exc:
            print(f"[WARN] Failed to read existing {DATA_FILE}: {exc}")
    return {
        "updatedAt": "",
        "refreshIntervalMinutes": REFRESH_INTERVAL_MINUTES,
        "dates": [],
        "sources": [],
        "articles": [],
    }


def main() -> int:
    data = load_existing_data()
    existing_articles: list[dict] = data.get("articles") or []

    # Index existing articles by URL and (source, normalized_title); prefer direct URLs
    by_url: dict[str, dict] = {}
    by_title: dict[tuple[str, str], str] = {}
    for a in existing_articles:
        u = a.get("url")
        if not u:
            continue
        src = a.get("source", "")
        title = strip_source_suffix(a.get("title", ""), src)
        a["title"] = title
        tk = title_key(src, title)
        if tk[1] and tk in by_title:
            old_u = by_title[tk]
            if is_gnews_url(old_u) and not is_gnews_url(u):
                by_url.pop(old_u, None)
                by_url[u] = a
                by_title[tk] = u
            continue
        by_url[u] = a
        if tk[1]:
            by_title[tk] = u

    sources_by_name: dict[str, dict] = {
        s["name"]: s for s in (data.get("sources") or []) if s.get("name")
    }

    now_iso = dt.datetime.now(KST).isoformat(timespec="seconds")
    total_fetched = 0
    total_added = 0
    succeeded_sources = 0

    print(f"[START] Fetching {len(NEWSPAPERS)} Gyeongnam newspapers at {now_iso}")
    print("-" * 72)

    for name, site_url, domain, direct_rss_urls, html_list_urls, href_pattern in NEWSPAPERS:
        items, mode, detail = fetch_newspaper(
            name, site_url, domain, direct_rss_urls, html_list_urls, href_pattern
        )
        prev_src = sources_by_name.get(name, {})

        if items:
            succeeded_sources += 1
            total_fetched += len(items)
            added_here = 0
            for art in items:
                u = art["url"]
                tk = title_key(name, art["title"])
                if u in by_url:
                    continue
                if tk[1] and tk in by_title:
                    old_u = by_title[tk]
                    # Upgrade Google News redirect link to direct newspaper link if found
                    if is_gnews_url(old_u) and not is_gnews_url(u):
                        by_url.pop(old_u, None)
                        by_url[u] = art
                        by_title[tk] = u
                    continue
                by_url[u] = art
                if tk[1]:
                    by_title[tk] = u
                added_here += 1
            total_added += added_here
            sources_by_name[name] = {
                "name": name,
                "url": site_url,
                "status": "partial",
                "detail": detail,
                "checked": now_iso,
                "lastSuccess": now_iso,
                "completeDate": None,
            }
            print(f"[OK]   {name:<8} | mode={mode:<5} | fetched={len(items):>3} | new={added_here:>3} | {detail}")
        else:
            sources_by_name[name] = {
                "name": name,
                "url": site_url,
                "status": prev_src.get("status", "error"),
                "detail": prev_src.get("detail") or f"수집 실패: {detail[:180]}",
                "checked": now_iso,
                "lastSuccess": prev_src.get("lastSuccess"),
                "completeDate": prev_src.get("completeDate"),
            }
            print(f"[FAIL] {name:<8} | fetched=  0 | {detail}")

    print("-" * 72)
    print(
        f"[SUMMARY] Sources OK: {succeeded_sources}/{len(NEWSPAPERS)} | "
        f"Total fetched this run: {total_fetched} | Newly added: {total_added} | "
        f"Total stored: {len(by_url)}"
    )

    if total_fetched == 0:
        print("[GUARD] Total fetched articles == 0. Leaving data/news.json untouched.")
        return 0

    merged = sorted(
        (
            a
            for a in by_url.values()
            if "news.iscs.co.kr" not in str(a.get("url") or "")
            and not re.fullmatch(r"seq=\d+", str(a.get("title") or "").strip())
            and not (a.get("source") in ("서경방송", "MBC경남") and "news.google.com" in str(a.get("url") or ""))

            and (
                a.get("source") not in ("KBS창원", "KNN", "LG헬로비전 경남")
                or bool(a.get("regions"))
                or any(k in str(a.get("title") or "") for k in ("경남", "경상남도", "부울경", "서부경남", "동부경남"))
            )
        ),
        key=lambda a: str(a.get("published") or ""),
        reverse=True,
    )

    for a in merged:
        u = str(a.get("url") or "")
        if "iscs.co.kr/?" in u:
            a["url"] = u.replace("iscs.co.kr/?", "iscs.co.kr/ch8/?", 1)
        if a.get("source") == "서경방송":
            t = re.sub(r"\s+", " ", str(a.get("title") or "")).strip()
            t = re.split(r"\s*(?:\[앵커\]|\[기자\]|\(남\)|\(여\)|\(앵커\))", t, maxsplit=1)[0].strip()
            if len(t) > 70:
                t = re.split(r"(?<=[.!?])\s+", t, maxsplit=1)[0].strip()
            if len(t) > 70:
                t = t[:68].rstrip() + "..."
            a["title"] = t

    seen_mbc = {a.get("url") for a in merged}
    for i in range(3):
        d = (dt.datetime.now(KST) - dt.timedelta(days=i)).strftime("%Y-%m-%d")
        list_url = f"https://mbcgn.kr/01_new/new01_3.asp?to_date={d}&ndate={d}&calp=&list=N"
        try:
            req = urllib.request.Request(list_url, headers=BROWSER_HEADERS)
            raw_html = urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT).read().decode("utf-8", "ignore")
            for idx, title in re.findall(r'NewsViewFunc\((\d+)\)"\s*title="([^"]+)"', raw_html):
                art_url = f"https://mbcgn.kr/01_new/new01_view.asp?idx={idx}"
                if art_url in seen_mbc:
                    continue
                clean_title = html.unescape(title).strip()
                seen_mbc.add(art_url)
                merged.append({
                    "id": make_id(art_url),
                    "source": "MBC경남",
                    "url": art_url,
                    "title": clean_title,
                    "published": f"{d}T12:00:00+09:00",
                    "category": "미분류",
                    "jinju": "진주" in clean_title,
                    "regions": [r for r in GYEONGNAM_REGIONS if r[:-1] in clean_title],
                })
        except Exception as e:
            print(f"[WARN] MBC경남 {d} fetch failed: {e}")
    merged.sort(key=lambda a: str(a.get("published") or ""), reverse=True)

    dates = sorted(
        {
            str(a.get("published") or "")[:10]
            for a in merged
            if re.match(r"^\d{4}-\d{2}-\d{2}", str(a.get("published") or ""))
        },
        reverse=True,
    )

    data["updatedAt"] = now_iso
    data["refreshIntervalMinutes"] = REFRESH_INTERVAL_MINUTES
    data["dates"] = dates
    data["sources"] = [sources_by_name[name] for name, *_ in NEWSPAPERS if name in sources_by_name]
    data["articles"] = merged

    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    DATA_FILE.write_text(
        json.dumps(data, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[DONE] Saved {len(merged)} articles across {len(dates)} dates to {DATA_FILE}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
