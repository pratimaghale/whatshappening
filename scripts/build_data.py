"""Build the data files for the What's Happening site.

1. For each supported Wikipedia language, fetches the top 10 most-read
   articles from the Wikimedia featured-content feed.
2. For each article, asks Claude (with the web search tool) why people are
   reading it, and collects links to news coverage and to X posts.
3. Writes site/data/<lang>/latest.json (plus a dated copy in
   site/data/<lang>/archive/) for the static front end to render.

Usage:
    ANTHROPIC_API_KEY=... python scripts/build_data.py [--date YYYY-MM-DD] [--langs en,de]
"""

from __future__ import annotations

import argparse
import datetime as dt
import json
import logging
import re
import sys
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from zoneinfo import ZoneInfo

import anthropic

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "site" / "data"

MODEL = "claude-haiku-5-5"
TOP_N = 10
MAX_WORKERS = 5
MAX_CONTINUATIONS = 5
ARCHIVE_DAYS = 7  # dated files kept per language: today and the 6 days before
MIN_LINKS = 4
MAX_LINKS = 4
USER_AGENT = "whatshappening/1.0 (https://github.com/pratimaghale/whatshappening)"
PACIFIC = ZoneInfo("America/Los_Angeles")
FEED_URL = "https://api.wikimedia.org/feed/v1/wikipedia/{lang}/featured/{y}/{m:02d}/{d:02d}"

# Wikipedia editions the site offers, with the language name used in prompts.
# English is the default on the site.
LANGUAGES = {
    "en": "English",
    "de": "German",
    "fr": "French",
    "sv": "Swedish",
    "es": "Spanish",
    "nl": "Dutch",
}

log = logging.getLogger("build_data")

SYSTEM_PROMPT = """You research why a Wikipedia article is trending.

You will be given an article that was among the most-read articles on a
given language edition of Wikipedia on a given day. Use web search to find out what happened in the
preceding few weeks that is driving interest in it: news events, releases,
deaths, anniversaries, sports results, viral moments, holidays and so on.

Search for:
- recent news coverage of the topic from reputable outlets;
- discussion of the topic on X (x.com / twitter.com).

Then reply with ONLY a JSON object, no other prose, of this shape:

{
  "summary": "2-4 sentences, plain text. The first sentence must stand on its own as a one-sentence answer to why the article is trending; the following sentences add detail.",
  "news": [
    {"title": "headline", "url": "https://...", "source": "outlet name", "date": "YYYY-MM-DD or empty"}
  ],
  "discourse": [
    {"title": "short description of the post", "url": "https://x.com/<user>/status/<id>", "platform": "X"}
  ]
}

Rules:
- Only include URLs that appeared in your web search results. Never invent or
  guess a URL.
- "news": exactly 4 articles from different outlets, most recent and most
  relevant first.
- "news": never include reddit.com links.
- "discourse": exactly 4 links to individual X posts, which the site embeds.
  Each must be an X post URL (https://x.com/<user>/status/<id>). Not search or
  profile pages, and never Reddit.
- Search as many times as you need to find 4 of each. If after searching
  you still cannot find 4 of either kind, return what you found.
- Write the summary in the language named in the request, for readers of
  that Wikipedia edition.
- The first sentence of the summary is shown on its own until the reader
  expands it, so it must make sense alone and give the main reason.
- Keep the summary neutral and factual, written for a general reader.
- Write the summary in the third person. Never refer to yourself, the
  research or the search ("I", "we", "my search", "I couldn't find").
  If no specific recent trigger is clear, give the most plausible reason
  directly (for example, "Interest is likely driven by ..."), or use the
  passive voice ("No single recent event has been reported ...")."""


# ---------------------------------------------------------------------------
# Wikipedia
# ---------------------------------------------------------------------------

def http_get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def utc_today() -> dt.date:
    return dt.datetime.now(dt.timezone.utc).date()


def pacific_today() -> dt.date:
    return dt.datetime.now(PACIFIC).date()


def fetch_most_read(feed_day: dt.date, lang: str = "en") -> tuple[str, list[dict]]:
    """Return (views_date, articles) for the newest most-read list available.

    Wikimedia ranks articles by a full UTC day of page views, so the feed
    dated D carries the list for D-1, and the list for a day only exists
    once that UTC day is over and processed. Start from the feed for
    `feed_day` (normally today in UTC, i.e. yesterday's list, the newest
    that can exist) and fall back a day at a time if it isn't published yet.
    """
    for offset in range(3):
        d = feed_day - dt.timedelta(days=offset)
        url = FEED_URL.format(lang=lang, y=d.year, m=d.month, d=d.day)
        try:
            feed = http_get_json(url)
        except urllib.error.HTTPError as e:
            log.warning("[%s] Feed %s returned HTTP %s", lang, url, e.code)
            continue
        most_read = feed.get("mostread") or {}
        articles = most_read.get("articles") or []
        if articles:
            articles = sorted(articles, key=lambda a: a.get("rank", 10**6))
            views_date = (most_read.get("date") or (d - dt.timedelta(days=1)).isoformat()).rstrip("Z")
            newest = (feed_day - dt.timedelta(days=1)).isoformat()
            if views_date < newest:
                log.warning("[%s] The list for %s isn't published yet; using the one for %s",
                            lang, newest, views_date)
            return views_date, articles[:TOP_N]
    raise RuntimeError(f"No {lang} most-read data found in the feeds for {feed_day} or the two days before")


def article_record(a: dict, lang: str = "en") -> dict:
    thumb = a.get("thumbnail") or {}
    titles = a.get("titles") or {}
    urls = (a.get("content_urls") or {}).get("desktop") or {}
    title = titles.get("normalized") or a.get("title", "").replace("_", " ")
    return {
        "rank": a.get("rank"),
        "title": title,
        "display_title": titles.get("display") or title,
        "description": a.get("description", ""),
        "extract": a.get("extract", ""),
        "views": a.get("views"),
        "url": urls.get("page") or f"https://{lang}.wikipedia.org/wiki/" + urllib.parse.quote(a.get("title", "")),
        "thumbnail": {
            "url": thumb.get("source"),
            "width": thumb.get("width"),
            "height": thumb.get("height"),
        } if thumb.get("source") else None,
    }


# ---------------------------------------------------------------------------
# Claude research
# ---------------------------------------------------------------------------

def normalize_url(url: str) -> str:
    p = urllib.parse.urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.").removeprefix("old.")
    return f"{host}{p.path.rstrip('/')}"


def extract_json(text: str) -> dict:
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidate = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(candidate)


def collect_search_urls(content) -> set[str]:
    seen = set()
    for block in content:
        if getattr(block, "type", None) == "web_search_tool_result":
            results = block.content
            if isinstance(results, list):  # an error result is a single object
                for r in results:
                    if getattr(r, "url", None):
                        seen.add(normalize_url(r.url))
    return seen


DISCOURSE_HOSTS = ("x.com", "twitter.com")
# Reddit blocks embedding and much automated traffic, so it is left out entirely.
EXCLUDED_HOSTS = ("reddit.com", "redd.it")
X_POST = re.compile(r"^(?:x|twitter)\.com/[A-Za-z0-9_]+/status/\d+", re.I)


def clean_links(items, seen: set[str], fields: tuple[str, ...], discourse: bool) -> list[dict]:
    out, used = [], set()
    for item in items or []:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url", "")).strip()
        if not url.startswith(("http://", "https://")):
            continue
        key = normalize_url(url)
        # Drop anything Claude did not actually see in a search result.
        if key not in seen or key in used:
            continue
        host = key.split("/", 1)[0]
        if any(host == h or host.endswith("." + h) for h in EXCLUDED_HOSTS):
            continue
        is_social = any(host == h or host.endswith("." + h) for h in DISCOURSE_HOSTS)
        if discourse != is_social:
            continue
        if discourse and not X_POST.match(key):
            continue  # not an individual, embeddable X post
        used.add(key)
        rec = {"url": url}
        for f in fields:
            rec[f] = str(item.get(f, "") or "").strip()
        if discourse:
            rec["platform"] = "X"
        out.append(rec)
    return out[:MAX_LINKS]


def merge_links(first: list[dict], second: list[dict]) -> list[dict]:
    seen, out = set(), []
    for item in first + second:
        key = normalize_url(item["url"])
        if key not in seen:
            seen.add(key)
            out.append(item)
    return out[:MAX_LINKS]


def research(client: anthropic.Anthropic, article: dict, views_date: str, lang: str = "en") -> dict:
    views = f"{article['views']:,}" if article.get("views") is not None else "unknown"
    language = LANGUAGES.get(lang, "English")
    prompt = (
        f"Wikipedia edition: {language} ({lang}.wikipedia.org)\n"
        f"Article: {article['title']}\n"
        f"Wikipedia description: {article['description'] or '(none)'}\n"
        f"Extract: {article['extract']}\n"
        f"Page views on {views_date}: {views}\n"
        f"Rank among most-read {language} Wikipedia articles that day: {article['rank']}\n\n"
        f"Why are people reading this article right now? Write the summary in {language}."
        + ("" if lang == "en" else
           f" Prefer news coverage and X posts in {language} where they exist; use other"
           " languages only when there is not enough.")
    )
    messages = [{"role": "user", "content": prompt}]
    seen: set[str] = set()

    response, content = run_turn(client, messages)
    seen |= collect_search_urls(content)
    data = parse_answer(response)
    result = {
        "summary": str(data.get("summary", "")).strip(),
        "news": clean_links(data.get("news"), seen, ("title", "source", "date"), discourse=False),
        "discourse": clean_links(data.get("discourse"), seen, ("title", "platform"), discourse=True),
    }

    short = [k for k in ("news", "discourse") if len(result[k]) < MIN_LINKS]
    if short:
        # One follow-up turn to top up whichever list came back short.
        counts = ", ".join(f'{len(result[k])} usable "{k}" links' for k in short)
        messages += [
            {"role": "assistant", "content": content},
            {"role": "user", "content": (
                f"Only {counts} could be used (each URL must appear in your search results, and "
                "discourse links must be individual x.com/<user>/status/<id> posts). "
                f"Search again to find {MIN_LINKS} of each, then reply with the complete JSON object again."
            )},
        ]
        try:
            response, more = run_turn(client, messages)
            seen |= collect_search_urls(more)
            extra = parse_answer(response)
            for k, fields, disc in (("news", ("title", "source", "date"), False),
                                    ("discourse", ("title", "platform"), True)):
                result[k] = merge_links(result[k], clean_links(extra.get(k), seen, fields, disc))
        except (anthropic.APIError, ValueError, RuntimeError) as e:
            log.warning("Top-up search failed for %s: %s", article["title"], e)
    return result


def run_turn(client: anthropic.Anthropic, messages: list[dict]):
    """Run one assistant turn, resuming the server-side tool loop on pause_turn.

    Returns the final response and the turn's full content (all resumed parts).
    """
    # Haiku uses the basic web search tool; the dynamic-filtering version
    # (web_search_20260209) is for Opus, Sonnet and Fable models.
    tools = [{"type": "web_search_20250305", "name": "web_search", "max_uses": 10}]
    content: list = []
    response = None
    for _ in range(MAX_CONTINUATIONS + 1):
        turn = messages + ([{"role": "assistant", "content": content}] if content else [])
        # Haiku has no server-side refusal fallback, so this is a plain request;
        # a declined article is caught by the refusal check below.
        with client.messages.stream(
            model=MODEL,
            max_tokens=32000,
            system=SYSTEM_PROMPT,
            output_config={"effort": "medium"},
            tools=tools,
            messages=turn,
        ) as stream:
            response = stream.get_final_message()
        content = content + list(response.content)
        if response.stop_reason != "pause_turn":
            break
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Model declined: {getattr(response.stop_details, 'category', None)}")
    return response, content


def parse_answer(response) -> dict:
    text = "".join(b.text for b in response.content if b.type == "text")
    return extract_json(text)


def search_links(article: dict, lang: str) -> dict:
    q = urllib.parse.quote(article["title"])
    return {
        "x": f"https://x.com/search?q={q}&f=live",
        "news": f"https://news.google.com/search?q={q}&hl={lang}",
    }


def enrich(client: anthropic.Anthropic, article: dict, views_date: str, lang: str = "en",
           day: dt.date | None = None) -> dict:
    try:
        article.update(research(client, article, views_date, lang))
        article["researched_on"] = (day or dt.datetime.now(PACIFIC).date()).isoformat()
        log.info("Researched #%s %s", article["rank"], article["title"])
    except (anthropic.APIError, ValueError, RuntimeError) as e:
        log.error("Research failed for %s: %s", article["title"], e)
        article.update({"summary": None, "news": [], "discourse": []})
    article["search_links"] = search_links(article, lang)
    return article


# ---------------------------------------------------------------------------
# Cache: reuse research for articles that were already in yesterday's list
# ---------------------------------------------------------------------------

RESEARCH_FIELDS = ("summary", "news", "discourse", "researched_on")


def cache_key(article: dict) -> str:
    """Identify an article across days by its Wikipedia page (falling back to title)."""
    url = (article.get("url") or "").strip()
    return normalize_url(url) if url else "title:" + (article.get("title") or "").strip().casefold()


def load_cache(out: Path, lang: str, day: dt.date) -> dict[str, dict]:
    """Research already done for `lang`, keyed by article.

    Comes from yesterday's published list and, for a second run on the same
    day (e.g. a forced rerun), today's; today's research wins. Only articles
    whose research succeeded (have a summary) are cached, so a failed article
    is researched again instead of carrying the failure forward.
    """
    cache = {}
    for d in (day - dt.timedelta(days=1), day):  # later days overwrite earlier ones
        path = out / lang / "archive" / f"{d.isoformat()}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for a in data.get("articles") or []:
            if isinstance(a, dict) and a.get("summary"):
                # Older files have no researched_on: their research is from that day.
                cache[cache_key(a)] = {"researched_on": data.get("date") or d.isoformat(),
                                       **{k: a[k] for k in RESEARCH_FIELDS if k in a}}
    return cache


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def prune_archive(out: Path, lang: str, day: dt.date, keep_days: int = ARCHIVE_DAYS) -> list[str]:
    """Delete dated archive files older than `keep_days` days (counting `day`).

    Only files named YYYY-MM-DD.json are touched. Returns the removed names.
    """
    oldest_kept = day - dt.timedelta(days=keep_days - 1)
    removed = []
    for f in sorted((out / lang / "archive").glob("*.json")):
        try:
            file_day = dt.date.fromisoformat(f.stem)
        except ValueError:
            continue  # not a dated archive file
        if file_day < oldest_kept:
            f.unlink()
            removed.append(f.name)
    if removed:
        log.info("[%s] Removed %d archive file(s) older than %s: %s",
                 lang, len(removed), oldest_kept, ", ".join(removed))
    return removed


def build_language(client: anthropic.Anthropic, day: dt.date, lang: str, out: Path,
                   feed_day: dt.date | None = None) -> bool:
    """Fetch, research and write one language's list. Returns True if written."""
    views_date, raw = fetch_most_read(feed_day or day, lang)
    articles = [article_record(a, lang) for a in raw]
    # Wikimedia's own ranks skip pages it filters out (e.g. 1, 2, 4, 7...),
    # so number the list 1-10 in order.
    for i, a in enumerate(articles, start=1):
        a["rank"] = i
    log.info("[%s] Fetched %d most-read articles for %s", lang, len(articles), views_date)

    # Every run (4 AM and 1 PM) fetches the list from Wikipedia afresh above.
    # Articles already researched earlier today or yesterday keep that research;
    # only the others go to Claude. Rank, description and thumbnail stay fresh.
    cache = load_cache(out, lang, day)
    todo = []
    for a in articles:
        cached = cache.get(cache_key(a))
        if cached:
            a.update(cached)
            a["search_links"] = search_links(a, lang)
            log.info("[%s] Reused #%s %s (researched %s)", lang, a["rank"], a["title"], a["researched_on"])
        else:
            todo.append(a)
    log.info("[%s] Reusing %d, researching %d", lang, len(articles) - len(todo), len(todo))

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        list(pool.map(lambda a: enrich(client, a, views_date, lang, day), todo))

    if not any(a.get("summary") for a in articles):
        log.error("[%s] Research failed for every article; keeping existing data", lang)
        return False

    payload = {
        "lang": lang,
        "date": day.isoformat(),
        "views_date": views_date,
        "generated_at": dt.datetime.now(PACIFIC).isoformat(timespec="seconds"),
        "articles": articles,
    }
    lang_dir = out / lang
    (lang_dir / "archive").mkdir(parents=True, exist_ok=True)
    body = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
    (lang_dir / "latest.json").write_text(body, encoding="utf-8")
    (lang_dir / "archive" / f"{day.isoformat()}.json").write_text(body, encoding="utf-8")
    log.info("[%s] Wrote %s", lang, lang_dir / "latest.json")
    return True


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", help="Feed date YYYY-MM-DD (default: today, Pacific time)")
    parser.add_argument("--langs", default=",".join(LANGUAGES),
                        help="Comma-separated Wikipedia language codes (default: all supported)")
    parser.add_argument("--out", type=Path, default=DATA_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    langs = [l.strip() for l in args.langs.split(",") if l.strip()]
    unknown = [l for l in langs if l not in LANGUAGES]
    if unknown:
        parser.error(f"unsupported language(s): {', '.join(unknown)}")

    if args.date:  # rebuilding a given day: the feed published that day
        day = feed_day = dt.date.fromisoformat(args.date)
    else:
        # The page is dated by the Pacific calendar day, but Wikimedia's lists
        # follow UTC: ask for the newest one that can exist right now.
        day = pacific_today()
        feed_day = utc_today()
    client = anthropic.Anthropic()
    written = []
    for lang in langs:
        # One language failing (feed outage, API errors) must not block the others.
        try:
            if build_language(client, day, lang, args.out, feed_day):
                written.append(lang)
        except (RuntimeError, urllib.error.URLError, OSError) as e:
            log.error("[%s] Skipped: %s", lang, e)
        # Keep at most ARCHIVE_DAYS of dated files, even for a language that failed today.
        prune_archive(args.out, lang, day)

    log.info("Updated languages: %s", ", ".join(written) or "none")
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
