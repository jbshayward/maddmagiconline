#!/usr/bin/env python3
"""Build data/feed.json from public Magic news sources.

News on this site used to change only when someone edited index.html by
hand. Those commits are titled "MaddMagicOnline daily update ...". Nothing
in the repo fetched sources, and the Drops tab was a December 1, 2026
snapshot. Secret Lair's December 16 Doomsdrop was announced on December 1
by @MTGSecretLair and on the Secret Lair store, not as a Wizards news
article and not as a Scryfall set, so that hand edit never saw it.

This script reads public RSS and Atom feeds, public YouTube channel feeds,
the public Scryfall sets API, the public Wizards news index and product
pages, and the public Secret Lair store page. It does not log in and it
does not call a private API. Reading new @MTGSecretLair posts (beyond the
saved December 1 post) needs an X API v2 bearer token in X_API_BEARER_TOKEN.

GitHub Actions runs it every four hours and commits data/feed.json only
when the stories or drops change. The page reads that file.
"""

from __future__ import annotations

import html
import json
import os
import re
import sys
import urllib.error
import urllib.request
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FEED_PATH = ROOT / "data" / "feed.json"
SOURCES_PATH = ROOT / "data" / "sources.json"
ANNOUNCED_PATH = ROOT / "data" / "announced-drops.json"
SEEN_PATH = ROOT / "data" / "secret-lair-seen.json"

USER_AGENT = "MaddMagicOnline/1.0 (news updater; +https://github.com/jbshayward/maddmagiconline)"
NEWS_WINDOW_DAYS = 21
HOME_HORIZON_DAYS = 45
MAX_BYTES = 8_000_000
NEWS_LIMIT = 16

MONTHS = {
    "january": 1,
    "february": 2,
    "march": 3,
    "april": 4,
    "may": 5,
    "june": 6,
    "july": 7,
    "august": 8,
    "september": 9,
    "october": 10,
    "november": 11,
    "december": 12,
}
SHORT_MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
LONG_MONTHS = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
]

SKIP_PRODUCTS = {"card-set-archive", "companion-app"}
SKIP_ALTS = {
    "united states",
    "europe",
    "united kingdom",
    "magic the gathering logo",
    "secret lair logo",
    "wizards of the coast logo",
    "instagram",
    "twitter",
    "you're almost there!",
    "low stock!",
}
SET_TYPES = {"expansion", "masters", "draft_innovation", "funny", "alchemy", "commander"}

DROPS_NOTE = (
    "Checked against Wizards product pages, the public Scryfall set list, and the Secret Lair store. "
    "A drop is dated here only when one of those sources, or a saved official post, gives the date. "
    "Sale times and prices are included only when that source states them."
)

ARTICLE_RE = re.compile(
    r'href="(/en/news/(?:announcements|feature|making-magic|mtg-arena|card-preview)/[^"#?]+)"[^>]*>(.*?)</a>',
    re.S,
)
PRODUCT_RE = re.compile(
    r'href="(?:https://magic\.wizards\.com)?(/en/products/[^"#?]+)"[^>]*>(.*?)</a>',
    re.S,
)
RELEASE_RE = re.compile(
    r"Release Date:\s*([A-Za-z]+\s+\d{1,2},?\s+\d{4})",
    re.I,
)
ALT_RE = re.compile(r'alt="([^"]+)"')
HUMAN_DATE_RE = re.compile(
    r"(January|February|March|April|May|June|July|August|September|October|November|December)\s+(\d{1,2}),?\s+(\d{4})",
    re.I,
)


def local(tag):
    return tag.rsplit("}", 1)[-1]


def plain(text, limit=360):
    if not text:
        return ""
    text = re.sub(r"(?is)<(script|style)\b[^>]*>.*?</\1>", " ", text)
    text = re.sub(r"(?s)<[^>]+>", " ", text)
    text = html.unescape(text)
    text = re.sub(r"\s+", " ", text).strip()
    if len(text) <= limit:
        return text
    cut = text[:limit].rsplit(" ", 1)[0].rstrip(".,;:")
    return cut + "…"


def norm_name(value):
    return re.sub(r"[^a-z0-9]+", " ", (value or "").lower()).strip()


def names_match(left, right):
    a, b = norm_name(left), norm_name(right)
    if not a or not b:
        return False
    if a == b:
        return True
    short, long = (a, b) if len(a) <= len(b) else (b, a)
    return len(short) >= 8 and short in long


def parse_human_date(value):
    match = HUMAN_DATE_RE.search(value or "")
    if not match:
        return None
    month = MONTHS[match.group(1).lower()]
    return date(int(match.group(3)), month, int(match.group(2)))


def long_date(value):
    if isinstance(value, str):
        value = date.fromisoformat(value[:10])
    return f"{LONG_MONTHS[value.month - 1]} {value.day}, {value.year}"


def short_date(value):
    if isinstance(value, str):
        value = date.fromisoformat(value[:10])
    return f"{SHORT_MONTHS[value.month - 1]} {value.day}, {value.year}"


def to_iso(value):
    if value is None:
        return None
    if isinstance(value, datetime):
        if value.tzinfo is None:
            value = value.replace(tzinfo=timezone.utc)
        return value.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    if isinstance(value, date):
        return value.isoformat()
    text = str(value).strip()
    if not text:
        return None
    try:
        parsed = parsedate_to_datetime(text)
        return to_iso(parsed)
    except (TypeError, ValueError, IndexError):
        pass
    text = text.replace("Z", "+00:00")
    try:
        return to_iso(datetime.fromisoformat(text))
    except ValueError:
        return None


def fetch(url, accept="*/*"):
    request = urllib.request.Request(
        url,
        headers={"User-Agent": USER_AGENT, "Accept": accept},
    )
    try:
        response_cm = urllib.request.urlopen(request, timeout=30)
    except urllib.error.HTTPError as error:
        if error.code == 429:
            import time
            time.sleep(3)
            response_cm = urllib.request.urlopen(request, timeout=30)
        else:
            raise
    with response_cm as response:
        body = response.read(MAX_BYTES)
        charset = response.headers.get_content_charset() or "utf-8"
        return body.decode(charset, "replace"), response.geturl()


def load_json(path, default):
    if not path.exists():
        return default
    return json.loads(path.read_text())


def write_json(path, payload):
    path.write_text(json.dumps(payload, indent=2, ensure_ascii=False) + "\n")


def child_text(element, name):
    for child in element:
        if local(child.tag) == name:
            return "".join(child.itertext()).strip()
    return ""


def link_of(element):
    for child in element:
        if local(child.tag) != "link":
            continue
        href = child.attrib.get("href")
        rel = child.attrib.get("rel")
        if href and rel in (None, "", "alternate"):
            return href.strip()
    for child in element:
        if local(child.tag) == "link":
            if child.attrib.get("href"):
                return child.attrib["href"].strip()
            if child.text and child.text.strip():
                return child.text.strip()
    for child in element:
        if local(child.tag) == "enclosure" and child.attrib.get("url"):
            return child.attrib["url"].strip()
    guid = child_text(element, "guid")
    if guid.startswith("http://") or guid.startswith("https://"):
        return guid
    return ""


def date_of(element):
    for name in ("published", "pubDate", "updated", "date"):
        raw = child_text(element, name)
        if raw:
            iso = to_iso(raw)
            if iso:
                return iso
    return None


def parse_feed(xml_text, source_name, source_id, limit=12):
    root = ET.fromstring(xml_text)
    items = []
    for element in root.iter():
        if local(element.tag) not in ("item", "entry"):
            continue
        title = plain(child_text(element, "title"), 180)
        url = link_of(element)
        if not title or not url or title == source_name:
            continue
        summary = plain(
            child_text(element, "description")
            or child_text(element, "summary")
            or child_text(element, "content")
        )
        items.append(
            {
                "title": title,
                "url": url,
                "source": source_name,
                "source_id": source_id,
                "published": date_of(element),
                "summary": summary,
                "kind": "video" if "youtube.com" in url or "youtu.be" in url else "article",
                "links": [{"label": source_name, "url": url}],
            }
        )
        if len(items) >= limit:
            break
    return items


def parse_wizards_articles(page):
    found = []
    seen = set()
    for match in ARTICLE_RE.finditer(page):
        path = match.group(1).rstrip("/")
        slug = path.rsplit("/", 1)[-1]
        if slug in {"announcements", "feature", "making-magic", "mtg-arena", "card-preview", "archive"}:
            continue
        title = plain(match.group(2), 180)
        if len(title) < 12 or path in seen:
            continue
        seen.add(path)
        found.append({"path": path, "title": title})
    return found


def parse_article_meta(page):
    def meta(key):
        patterns = [
            rf'<meta[^>]+(?:property|name)="{re.escape(key)}"[^>]+content="([^"]*)"',
            rf'<meta[^>]+content="([^"]*)"[^>]+(?:property|name)="{re.escape(key)}"',
        ]
        for pattern in patterns:
            match = re.search(pattern, page, re.I)
            if match:
                return html.unescape(match.group(1)).strip()
        return ""

    published = None
    dated = re.search(r'"datePublished"\s*:\s*"([^"]+)"', page)
    if dated:
        published = to_iso(dated.group(1))
    return meta("og:title") or meta("twitter:title"), meta("og:description") or meta("description"), published


def parse_product_links(page):
    found = []
    seen = set()
    for match in PRODUCT_RE.finditer(page):
        path = match.group(1).rstrip("/")
        slug = path.rsplit("/", 1)[-1]
        if slug in SKIP_PRODUCTS or path in seen:
            continue
        if path.count("/") < 3:
            continue
        label = plain(match.group(2), 120)
        seen.add(path)
        found.append({"path": path, "label": label})
    return found


def clean_product_name(title, label):
    parts = []
    for part in (title or "").split("|"):
        part = re.sub(r"preorder now!?", "", part, flags=re.I).strip(" -")
        if part and norm_name(part) not in {"magic the gathering", "magic the gathering r"}:
            parts.append(part)
    candidate = parts[-1] if parts else ""
    if candidate and not candidate.isupper():
        return candidate
    label = plain(label, 120)
    if label and norm_name(label) not in {"magic the gathering"}:
        return label
    if candidate:
        return candidate.title()
    return label or title or ""


def parse_release_date(page):
    match = RELEASE_RE.search(page or "")
    if not match:
        return None
    return parse_human_date(match.group(1))


def parse_secret_lair_alts(page):
    names = []
    seen = set()
    for alt in ALT_RE.findall(page or ""):
        alt = html.unescape(alt).strip()
        key = alt.lower()
        if not alt or "{{" in alt or key in SKIP_ALTS or key in seen:
            continue
        seen.add(key)
        names.append(alt)
    return names


def scryfall_drops(payload, source_name, today):
    drops = []
    for card_set in payload.get("data") or []:
        released = card_set.get("released_at") or ""
        try:
            release_date = date.fromisoformat(released)
        except ValueError:
            continue
        if release_date < today:
            continue
        name = card_set.get("name") or ""
        set_type = card_set.get("set_type") or ""
        parent = card_set.get("parent_set_code")
        secret = "secret lair" in name.lower()
        if parent and not secret:
            continue
        if card_set.get("digital") and set_type == "alchemy":
            continue
        if set_type not in SET_TYPES and not secret:
            continue
        if set_type in {"token", "memorabilia", "minigame", "promo"} and not secret:
            continue
        code = card_set.get("code") or ""
        url = f"https://scryfall.com/sets/{code}" if code else "https://scryfall.com/sets"
        drops.append(
            {
                "id": f"scryfall-{code or norm_name(name)}",
                "name": name,
                "date": release_date.isoformat(),
                "source": source_name,
                "source_id": "scryfall-sets",
                "kind": "set",
                "url": url,
                "summary": f"Scryfall lists {name} with a release date of {long_date(release_date)}.",
                "date_line": f"{name} releases, per Scryfall.",
                "links": [{"label": "Scryfall", "url": url}],
            }
        )
    return drops


def product_drop(name, release_date, url):
    return {
        "id": f"wizards-{release_date.isoformat()}-{norm_name(name).replace(' ', '-')}",
        "name": name,
        "date": release_date.isoformat(),
        "source": "Wizards of the Coast",
        "source_id": "wizards-products",
        "kind": "set",
        "url": url,
        "summary": f"Wizards' product page lists the release date as {long_date(release_date)}.",
        "date_line": f"{name} releases. Wizards' product page lists {long_date(release_date)}.",
        "links": [{"label": "Wizards product page", "url": url}],
    }


def news_from_drop(drop):
    published = drop.get("announced") or drop["date"]
    if len(published) == 10:
        published = published + "T00:00:00Z"
    return {
        "title": f"{drop['name']} arrives {long_date(drop['date'])}",
        "url": drop["url"],
        "source": drop["source"],
        "source_id": drop["source_id"],
        "published": published,
        "summary": drop["summary"],
        "kind": "drop",
        "date_label": f"{short_date(drop['date'])} · {drop['source']}",
        "links": drop.get("links") or [{"label": drop["source"], "url": drop["url"]}],
    }


def in_window(item, today):
    if item.get("kind") == "drop":
        return True
    published = item.get("published")
    if not published:
        return False
    try:
        published_date = date.fromisoformat(published[:10])
    except ValueError:
        return False
    age = (today - published_date).days
    return -1 <= age <= NEWS_WINDOW_DAYS


def choose_news(items, limit=NEWS_LIMIT):
    drops = [item for item in items if item.get("kind") == "drop"]
    rest = [item for item in items if item.get("kind") != "drop"]
    rest.sort(
        key=lambda item: (
            0 if "/shorts/" in (item.get("url") or "") else 1,
            item.get("published") or "",
        ),
        reverse=True,
    )
    chosen = []
    seen_urls = set()

    def add(item):
        url = item.get("url")
        if not url or url in seen_urls:
            return False
        seen_urls.add(url)
        chosen.append(item)
        return True

    for item in drops:
        add(item)
    official = [item for item in rest if item.get("source_id") == "wizards-news"]
    others = [item for item in rest if item.get("source_id") != "wizards-news"]
    for item in official[:3]:
        if len(chosen) >= limit:
            break
        add(item)
    seen_sources = set()
    deferred = []
    for item in others:
        source_id = item.get("source_id")
        if source_id in seen_sources:
            deferred.append(item)
            continue
        if len(chosen) >= limit:
            break
        if add(item):
            seen_sources.add(source_id)
    for item in deferred:
        if len(chosen) >= limit:
            break
        add(item)
    return chosen


def merge_drops(drops, today):
    priority = {"announced": 0, "wizards-products": 1, "scryfall-sets": 2}
    ordered = sorted(drops, key=lambda drop: (drop["date"], priority.get(drop["source_id"], 9), drop["name"]))
    merged = []
    for drop in ordered:
        match = None
        for existing in merged:
            if existing["date"] == drop["date"] and names_match(existing["name"], drop["name"]):
                match = existing
                break
        if match is None:
            copied = dict(drop)
            copied["links"] = list(drop.get("links") or [])
            merged.append(copied)
            continue
        for link in drop.get("links") or []:
            if link not in match["links"]:
                match["links"].append(link)
        if priority.get(drop["source_id"], 9) < priority.get(match["source_id"], 9):
            match["name"] = drop["name"]
            match["summary"] = drop["summary"]
            match["date_line"] = drop.get("date_line") or match.get("date_line")
            match["url"] = drop["url"]
            match["source"] = drop["source"]
            match["source_id"] = drop["source_id"]
    today_iso = today.isoformat()
    future = [drop["date"] for drop in merged if drop["date"] >= today_iso]
    soonest = min(future) if future else None
    for drop in merged:
        drop["highlight"] = bool(soonest and drop["date"] == soonest)
    merged.sort(key=lambda drop: drop["date"])
    return merged


def home_dates(drops, today):
    horizon = today + timedelta(days=HOME_HORIZON_DAYS)
    rows = []
    for drop in drops:
        release = date.fromisoformat(drop["date"])
        if release < today or release > horizon:
            continue
        rows.append(
            {
                "sort": drop["date"],
                "label": short_date(release),
                "name": drop["name"],
                "text": drop.get("date_line") or drop["summary"],
                "url": drop["url"],
                "link_label": (drop.get("links") or [{"label": drop["source"]}])[0]["label"],
            }
        )
    rows.sort(key=lambda row: row["sort"])
    return rows


def replace_source(previous, source_id, fresh, ok):
    if ok:
        kept = [item for item in previous if item.get("source_id") != source_id]
        return kept + fresh
    return list(previous)


def announcement_text_ok(body, expected):
    if not body or not expected:
        return False
    text = html.unescape(body)
    return expected in text


def x_status(token_present):
    if token_present:
        return {
            "id": "x-secret-lair",
            "name": "MTG Secret Lair on X",
            "ok": True,
            "detail": "X_API_BEARER_TOKEN is set. New public posts from @MTGSecretLair are requested from the X API v2.",
        }
    return {
        "id": "x-secret-lair",
        "name": "MTG Secret Lair on X",
        "ok": False,
        "detail": (
            "Not configured. To pull new @MTGSecretLair posts the same day they are posted, "
            "add a repository secret named X_API_BEARER_TOKEN (an X API v2 bearer token with read access to public posts). "
            "The public Secret Lair store page is still checked, and the saved December 1, 2026 Doomsdrop post stays in data/announced-drops.json."
        ),
    }


def fetch_x_posts(token):
    if not token:
        return [], x_status(False)
    request = urllib.request.Request(
        "https://api.x.com/2/users/by/username/MTGSecretLair",
        headers={
            "User-Agent": USER_AGENT,
            "Accept": "application/json",
            "Authorization": f"Bearer {token}",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            user = json.loads(response.read(MAX_BYTES).decode("utf-8", "replace"))
        user_id = (user.get("data") or {}).get("id")
        if not user_id:
            return [], {
                "id": "x-secret-lair",
                "name": "MTG Secret Lair on X",
                "ok": False,
                "detail": "X API did not return a user id for @MTGSecretLair.",
            }
        tweets_request = urllib.request.Request(
            f"https://api.x.com/2/users/{user_id}/tweets?max_results=5&tweet.fields=created_at&exclude=retweets,replies",
            headers={
                "User-Agent": USER_AGENT,
                "Accept": "application/json",
                "Authorization": f"Bearer {token}",
            },
        )
        with urllib.request.urlopen(tweets_request, timeout=30) as response:
            payload = json.loads(response.read(MAX_BYTES).decode("utf-8", "replace"))
    except Exception as error:
        return [], {
            "id": "x-secret-lair",
            "name": "MTG Secret Lair on X",
            "ok": False,
            "detail": f"X API request failed: {error}",
        }
    items = []
    for tweet in payload.get("data") or []:
        text = plain(tweet.get("text") or "", 360)
        tweet_id = tweet.get("id")
        if not text or not tweet_id:
            continue
        url = f"https://x.com/MTGSecretLair/status/{tweet_id}"
        items.append(
            {
                "title": text if len(text) <= 90 else text[:87].rsplit(" ", 1)[0] + "…",
                "url": url,
                "source": "MTG Secret Lair",
                "source_id": "x-secret-lair",
                "published": to_iso(tweet.get("created_at")),
                "summary": text,
                "kind": "article",
                "links": [{"label": "MTG Secret Lair on X", "url": url}],
            }
        )
    return items, {
        "id": "x-secret-lair",
        "name": "MTG Secret Lair on X",
        "ok": True,
        "detail": f"{len(items)} public posts",
    }


def explicit_year_drop(item):
    """A dated drop from a post only when the post itself includes a year."""
    match = HUMAN_DATE_RE.search(item.get("summary") or "")
    if not match:
        return None
    release = parse_human_date(match.group(0))
    if release is None:
        return None
    return {
        "id": f"x-{release.isoformat()}",
        "name": item["title"],
        "date": release.isoformat(),
        "announced": (item.get("published") or "")[:10],
        "source": "MTG Secret Lair",
        "source_id": "x-secret-lair",
        "kind": "secret-lair",
        "url": item["url"],
        "summary": item["summary"],
        "date_line": item["summary"],
        "links": item.get("links") or [],
    }


def build_feed(previous, raw_news, raw_drops, statuses, today):
    news = list(previous.get("news") or [])
    drops = list(previous.get("drops") or [])
    by_source_news = {}
    by_source_drops = {}
    for item in raw_news:
        by_source_news.setdefault(item["source_id"], []).append(item)
    for drop in raw_drops:
        by_source_drops.setdefault(drop["source_id"], []).append(drop)
    status_by_id = {status["id"]: status for status in statuses}
    source_ids = set(by_source_news) | set(by_source_drops) | set(status_by_id)
    for source_id in source_ids:
        ok = status_by_id.get(source_id, {}).get("ok", True)
        news = replace_source(news, source_id, by_source_news.get(source_id, []), ok)
        drops = replace_source(drops, source_id, by_source_drops.get(source_id, []), ok)
    news = [item for item in news if in_window(item, today)]
    today_iso = today.isoformat()
    drops = [drop for drop in drops if drop.get("date", "") >= today_iso]
    drops = merge_drops(drops, today)
    drop_news = [news_from_drop(drop) for drop in drops if drop.get("source_id") == "announced" or drop.get("kind") == "secret-lair"]
    # Product and Scryfall releases stay on Drops. They become news cards only
    # when the source is an announcement (Secret Lair), so the grid is not a
    # second copy of the whole set calendar.
    other_news = [item for item in news if item.get("kind") != "drop"]
    chosen = choose_news(drop_news + other_news)
    payload = {
        "news": chosen,
        "drops": drops,
        "home_dates": home_dates(drops, today),
        "drops_note": DROPS_NOTE,
        "source_status": statuses,
    }
    return payload


def unchanged(previous, payload):
    if not previous:
        return False
    keys = ("news", "drops", "home_dates", "drops_note", "source_status")
    return all(previous.get(key) == payload.get(key) for key in keys)


def collect(today, token):
    sources = load_json(SOURCES_PATH, {"feeds": []})
    announced = load_json(ANNOUNCED_PATH, [])
    seen = load_json(SEEN_PATH, [])
    seen_keys = {name.lower() for name in seen}
    raw_news = []
    raw_drops = []
    statuses = []
    new_seen = list(seen)

    for source in sources["feeds"]:
        source_id = source["id"]
        name = source["name"]
        kind = source["kind"]
        url = source["url"]
        try:
            if kind == "feed":
                body, _ = fetch(url)
                items = parse_feed(body, name, source_id)
                raw_news.extend(items)
                statuses.append({"id": source_id, "name": name, "ok": True, "detail": f"{len(items)} items", "url": url})
            elif kind == "wizards-news":
                page, _ = fetch(url)
                articles = parse_wizards_articles(page)[:10]
                items = []
                for article in articles:
                    article_url = "https://magic.wizards.com" + article["path"]
                    try:
                        article_page, _ = fetch(article_url)
                        title, summary, published = parse_article_meta(article_page)
                    except (urllib.error.URLError, TimeoutError, OSError):
                        title, summary, published = article["title"], "", None
                    items.append(
                        {
                            "title": title or article["title"],
                            "url": article_url,
                            "source": name,
                            "source_id": source_id,
                            "published": published,
                            "summary": plain(summary) or article["title"],
                            "kind": "article",
                            "links": [{"label": "Wizards of the Coast", "url": article_url}],
                        }
                    )
                raw_news.extend(items)
                statuses.append({"id": source_id, "name": name, "ok": True, "detail": f"{len(items)} articles", "url": url})
            elif kind == "wizards-products":
                page, _ = fetch(url)
                links = parse_product_links(page)
                drops = []
                for link in links:
                    product_url = "https://magic.wizards.com" + link["path"]
                    try:
                        product_page, _ = fetch(product_url)
                    except (urllib.error.URLError, TimeoutError, OSError):
                        continue
                    release = parse_release_date(product_page)
                    if release is None or release < today:
                        continue
                    og_title, _, _ = parse_article_meta(product_page)
                    product_name = clean_product_name(og_title, link["label"])
                    if not product_name:
                        continue
                    drops.append(product_drop(product_name, release, product_url))
                raw_drops.extend(drops)
                statuses.append({"id": source_id, "name": name, "ok": True, "detail": f"{len(drops)} upcoming products", "url": url})
            elif kind == "scryfall-sets":
                body, _ = fetch(url, accept="application/json")
                drops = scryfall_drops(json.loads(body), name, today)
                raw_drops.extend(drops)
                statuses.append({"id": source_id, "name": name, "ok": True, "detail": f"{len(drops)} upcoming sets", "url": url})
            elif kind == "secret-lair-store":
                page, _ = fetch(url)
                alts = parse_secret_lair_alts(page)
                fresh = []
                for alt in alts:
                    if any(names_match(alt, drop.get("name", "")) for drop in announced):
                        continue
                    if alt.lower() in seen_keys:
                        continue
                    seen_keys.add(alt.lower())
                    new_seen.append(alt)
                    fresh.append(
                        {
                            "title": f"Secret Lair store: {alt}",
                            "url": url,
                            "source": name,
                            "source_id": source_id,
                            "published": today.isoformat() + "T00:00:00Z",
                            "summary": (
                                f"The Secret Lair store page is showing \"{alt}\". "
                                "This check did not find a sale date in the page text, so no date is listed."
                            ),
                            "kind": "article",
                            "links": [{"label": "Secret Lair store", "url": url}],
                        }
                    )
                raw_news.extend(fresh)
                statuses.append({"id": source_id, "name": name, "ok": True, "detail": f"{len(alts)} store banners, {len(fresh)} new", "url": url})
            else:
                statuses.append({"id": source_id, "name": name, "ok": False, "detail": f"Unknown source kind {kind}", "url": url})
        except Exception as error:
            detail = str(error)
            if source_id == "reddit-magictcg":
                detail = (
                    "The public RSS at https://www.reddit.com/r/magicTCG/.rss did not return items "
                    "(HTTP 404 or 429 from this runner). No Reddit posts were added. "
                    "A Reddit API client id and secret are not configured."
                )
            statuses.append({"id": source_id, "name": name, "ok": False, "detail": detail, "url": url})

    for drop in announced:
        verified = True
        detail = "Saved official post"
        verify_url = drop.get("verify_url")
        if verify_url:
            try:
                body, _ = fetch(verify_url, accept="application/json")
                verified = announcement_text_ok(body, drop.get("verify_contains"))
                detail = "Official post re-checked" if verified else "Official post text did not match; drop withheld"
            except Exception as error:
                verified = True
                detail = f"Could not re-check the official post this run ({error}). The saved post is still used."
        statuses.append({"id": "announced:" + drop["id"], "name": drop["source"], "ok": verified, "detail": detail, "url": drop["url"]})
        if not verified:
            continue
        if date.fromisoformat(drop["date"]) < today:
            continue
        raw_drops.append(drop)
        raw_news.append(news_from_drop(drop))

    posts, status = fetch_x_posts(token)
    statuses.append(status)
    if status["ok"] and token:
        raw_news.extend(posts)
        for post in posts:
            dated = explicit_year_drop(post)
            if dated and date.fromisoformat(dated["date"]) >= today:
                raw_drops.append(dated)

    return raw_news, raw_drops, statuses, new_seen


def main():
    today = datetime.now(timezone.utc).date()
    token = os.environ.get("X_API_BEARER_TOKEN", "").strip()
    previous = load_json(FEED_PATH, {})
    raw_news, raw_drops, statuses, seen = collect(today, token)
    payload = build_feed(previous, raw_news, raw_drops, statuses, today)
    seen_path_current = load_json(SEEN_PATH, [])
    if seen != seen_path_current:
        write_json(SEEN_PATH, seen)
        print(f"Updated {SEEN_PATH.relative_to(ROOT)}")
    if unchanged(previous, payload):
        print("No change in news or drops.")
        return 0
    payload["generated_at"] = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    write_json(FEED_PATH, payload)
    print(
        f"Wrote {FEED_PATH.relative_to(ROOT)} with {len(payload['news'])} news items and {len(payload['drops'])} drops."
    )
    for status in statuses:
        mark = "ok" if status["ok"] else "FAILED"
        print(f"  [{mark}] {status['name']}: {status['detail']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
