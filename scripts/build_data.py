"""Build the data files for the What's Happening site.

1. For each supported Wikipedia language, fetches the top 10 most-read
   articles from the Wikimedia featured-content feed.
2. For each article, asks Claude (with the web search tool) why people are
   reading it, and collects links to news coverage.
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
MAX_SEARCHES = 4          # web searches per request ($10 per 1,000 searches)
REUSE_DAYS = 7            # reuse research done in this many days (today included)
# Claude Haiku 5.5 bills a request at 5x once its prompt passes 100,000 input
# tokens, so no request is sent unless its prompt is expected to stay below
# PROMPT_TOKEN_LIMIT, with room left for that request's own search results.
PROMPT_TOKEN_LIMIT = 100_000
SEARCH_HEADROOM = 40_000
USER_AGENT = "whatshappening/1.0 (https://github.com/pratimaghale/whatshappening)"
PACIFIC = ZoneInfo("America/Los_Angeles")
FEED_URL = "https://api.wikimedia.org/feed/v1/wikipedia/{lang}/featured/{y}/{m:02d}/{d:02d}"

# Wikipedia editions the site offers, with the language name used in prompts.
# English is the default on the site.
LANGUAGES = {
    "en": "English",
    "es": "Spanish",
    "fr": "French",
}

log = logging.getLogger("build_data")

SYSTEM_PROMPT = """You research why a Wikipedia article is trending.

You will be given an article that was among the most-read articles on a
given language edition of Wikipedia on a given day. Use web search to find out what happened in the
preceding few weeks that is driving interest in it: news events, releases,
deaths, anniversaries, sports results, viral moments, holidays and so on.

Search for recent news coverage of the topic from reputable outlets. You have
a small number of searches, so make each one count.

Then reply with ONLY a JSON object, no other prose, of this shape:

{
  "summary": "2-4 sentences, plain text. The first sentence must stand on its own as a one-sentence answer to why the article is trending; the following sentences add detail.",
  "news": [
    {"title": "headline", "url": "https://...", "source": "outlet name", "date": "YYYY-MM-DD or empty"}
  ]
}

Rules:
- Only include URLs that appeared in your web search results. Never invent or
  guess a URL.
- "news": exactly 4 articles from different outlets, most recent and most
  relevant first.
- "news": never include reddit.com, x.com or twitter.com links.
- If your searches don't turn up 4 suitable articles, return what you found.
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
        except ValueError as e:  # a 200 that isn't JSON: an error page or a cut-off body
            log.warning("[%s] Feed %s wasn't valid JSON: %s", lang, url, e)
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

# Query parameters that only track clicks; any other parameter can pick the story
# (e.g. article.php?id=123), so it stays part of the URL's identity.
TRACKING_PARAMS = ("utm_", "fbclid", "gclid", "mc_cid", "mc_eid", "ocid", "cmpid")


def normalize_url(url: str) -> str:
    p = urllib.parse.urlsplit(url.strip())
    host = p.netloc.lower().removeprefix("www.").removeprefix("old.")
    query = sorted((k, v) for k, v in urllib.parse.parse_qsl(p.query, keep_blank_values=True)
                   if not k.lower().startswith(TRACKING_PARAMS))
    return f"{host}{p.path.rstrip('/')}" + (f"?{urllib.parse.urlencode(query)}" if query else "")


def extract_json(text: str) -> dict:
    m = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.S)
    candidate = m.group(1) if m else text[text.find("{"): text.rfind("}") + 1]
    return json.loads(candidate)


def collect_search_urls(content) -> dict[str, str]:
    """Map each search result's normalized URL to the URL exactly as returned."""
    seen = {}
    for block in content:
        if getattr(block, "type", None) == "web_search_tool_result":
            results = block.content
            if isinstance(results, list):  # an error result is a single object
                for r in results:
                    if getattr(r, "url", None):
                        seen.setdefault(normalize_url(r.url), r.url)
    return seen


# Social sites aren't news coverage; Reddit also blocks much automated traffic.
EXCLUDED_HOSTS = ("reddit.com", "redd.it", "x.com", "twitter.com")


def clean_links(items, seen: dict[str, str], fields: tuple[str, ...] = ("title", "source", "date")) -> list[dict]:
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
        used.add(key)
        rec = {"url": seen[key]}  # publish the search result's own URL, not Claude's copy
        for f in fields:
            rec[f] = str(item.get(f, "") or "").strip()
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


def research(client: anthropic.Anthropic, article: dict, views_date: str, lang: str = "en",
             usage: "Usage | None" = None) -> dict:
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
           f" Prefer news coverage in {language} where it exists; use other languages"
           " only when there is not enough.")
    )
    usage = usage if usage is not None else Usage()
    messages = [{"role": "user", "content": prompt}]
    seen: dict[str, str] = {}

    turn = run_turn(client, messages, usage=usage)
    seen |= collect_search_urls(turn.content)
    data = parse_answer(turn.response)
    result = {
        "summary": str(data.get("summary", "")).strip(),
        "news": clean_links(data.get("news"), seen),
    }

    if len(result["news"]) < MIN_LINKS:
        # One follow-up turn to top up the news links, but only if resending the
        # conversation so far leaves room under the prompt limit.
        if not turn.room_for_another_request():
            log.info("Skipping news top-up for %s: conversation is %d tokens already",
                     article["title"], turn.next_prompt_tokens)
            return result
        messages += [
            {"role": "assistant", "content": turn.content},
            {"role": "user", "content": (
                f"Only {len(result['news'])} usable news links could be used (each URL must "
                f"appear in your search results). Search again to find {MIN_LINKS}, then reply "
                "with the complete JSON object again."
            )},
        ]
        try:
            more = run_turn(client, messages, container=turn.container, usage=usage)
            seen |= collect_search_urls(more.content)
            extra = parse_answer(more.response)
            result["news"] = merge_links(result["news"], clean_links(extra.get("news"), seen))
        except (anthropic.APIError, ValueError, RuntimeError) as e:
            log.warning("Top-up search failed for %s: %s", article["title"], e)
    return result


def prompt_tokens(response) -> int:
    """All input tokens of a request: uncached, cache writes and cache reads."""
    u = response.usage
    return (u.input_tokens or 0) + (u.cache_creation_input_tokens or 0) + (u.cache_read_input_tokens or 0)


class Usage:
    """Running totals of what the research requests consumed (thread-safe)."""

    def __init__(self):
        import threading
        self._lock = threading.Lock()
        self.requests = self.searches = self.input = self.cache_write = self.cache_read = self.output = 0
        self.largest_prompt = 0

    def add(self, response) -> None:
        u = response.usage
        stu = getattr(u, "server_tool_use", None)
        with self._lock:
            self.requests += 1
            self.searches += (getattr(stu, "web_search_requests", 0) or 0) if stu else 0
            self.input += u.input_tokens or 0
            self.cache_write += u.cache_creation_input_tokens or 0
            self.cache_read += u.cache_read_input_tokens or 0
            self.output += u.output_tokens or 0
            self.largest_prompt = max(self.largest_prompt, prompt_tokens(response))

    def merge(self, other: "Usage") -> None:
        with self._lock:
            for f in ("requests", "searches", "input", "cache_write", "cache_read", "output"):
                setattr(self, f, getattr(self, f) + getattr(other, f))
            self.largest_prompt = max(self.largest_prompt, other.largest_prompt)

    def __str__(self) -> str:
        return (f"{self.requests} requests, {self.searches} searches, input {self.input:,} "
                f"(+{self.cache_write:,} cache writes, {self.cache_read:,} cache reads), "
                f"output {self.output:,}, largest prompt {self.largest_prompt:,}")


class Turn:
    def __init__(self, response, content, container, next_prompt_tokens):
        self.response = response
        self.content = content
        self.container = container
        # What resending this whole turn would cost as the next request's prompt.
        self.next_prompt_tokens = next_prompt_tokens

    def room_for_another_request(self) -> bool:
        return self.next_prompt_tokens + SEARCH_HEADROOM < PROMPT_TOKEN_LIMIT


def run_turn(client: anthropic.Anthropic, messages: list[dict], container: str | None = None,
             usage: Usage | None = None) -> Turn:
    """Run one assistant turn, resuming the server-side tool loop on pause_turn.

    Never sends a resume whose prompt would approach PROMPT_TOKEN_LIMIT.
    Returns the final response and the turn's full content (all resumed parts).
    """
    # web_search_20260318 filters results in a sandbox before they reach the
    # model (dynamic filtering), so fewer result tokens are billed; the sandbox
    # is free when used with web search.
    tools = [{"type": "web_search_20260318", "name": "web_search", "max_uses": MAX_SEARCHES}]
    content: list = []
    response = None
    next_prompt = 0
    for _ in range(MAX_CONTINUATIONS + 1):
        turn = messages + ([{"role": "assistant", "content": content}] if content else [])
        # Haiku has no server-side refusal fallback, so this is a plain request;
        # a declined article is caught by the refusal check below.
        extra = {"container": container} if container else {}
        with client.messages.stream(
            model=MODEL,
            max_tokens=32000,
            # Fixed instructions first; top-level caching then caches the longest
            # stable prefix, so resumes and the top-up turn re-read it at 10% price.
            system=SYSTEM_PROMPT,
            cache_control={"type": "ephemeral"},
            output_config={"effort": "medium"},
            tools=tools,
            messages=turn,
            **extra,
        ) as stream:
            response = stream.get_final_message()
        if usage is not None:
            usage.add(response)
        if prompt_tokens(response) >= PROMPT_TOKEN_LIMIT:
            log.warning("A request reached %d prompt tokens (limit %d)", prompt_tokens(response), PROMPT_TOKEN_LIMIT)
        # Keep the sandbox the search filtering ran in, for any later request.
        if getattr(response, "container", None) is not None and getattr(response.container, "id", None):
            container = response.container.id
        content = content + list(response.content)
        next_prompt = prompt_tokens(response) + (response.usage.output_tokens or 0)
        if response.stop_reason != "pause_turn":
            break
        if next_prompt + SEARCH_HEADROOM >= PROMPT_TOKEN_LIMIT:
            raise RuntimeError(f"Stopped: resuming would send about {next_prompt:,} prompt tokens")
    if response.stop_reason == "refusal":
        raise RuntimeError(f"Model declined: {getattr(response.stop_details, 'category', None)}")
    return Turn(response, content, container, next_prompt)


def parse_answer(response) -> dict:
    text = "".join(b.text for b in response.content if b.type == "text")
    return extract_json(text)


def search_links(article: dict, lang: str) -> dict:
    q = urllib.parse.quote(article["title"])
    return {"news": f"https://news.google.com/search?q={q}&hl={lang}"}


def enrich(client: anthropic.Anthropic, article: dict, views_date: str, lang: str = "en",
           day: dt.date | None = None, totals: Usage | None = None) -> dict:
    usage = Usage()
    try:
        article.update(research(client, article, views_date, lang, usage=usage))
        article["researched_on"] = (day or dt.datetime.now(PACIFIC).date()).isoformat()
        log.info("[%s] Researched #%s %s: %s", lang, article["rank"], article["title"], usage)
    except (anthropic.APIError, ValueError, RuntimeError) as e:
        log.error("[%s] Research failed for %s: %s (%s)", lang, article["title"], e, usage)
        article.update({"summary": None, "news": []})
    if totals is not None:
        totals.merge(usage)
    article["search_links"] = search_links(article, lang)
    return article


# ---------------------------------------------------------------------------
# Cache: reuse research for articles already researched in the past week
# ---------------------------------------------------------------------------

RESEARCH_FIELDS = ("summary", "news", "researched_on")


def cache_key(article: dict) -> str:
    """Identify an article across days by its Wikipedia page (falling back to title)."""
    url = (article.get("url") or "").strip()
    return normalize_url(url) if url else "title:" + (article.get("title") or "").strip().casefold()


def load_cache(out: Path, lang: str, day: dt.date) -> dict[str, dict]:
    """Research already done for `lang` in the last REUSE_DAYS days, keyed by article.

    Reads the archived lists from REUSE_DAYS-1 days ago up to today (a second
    run on the same day reuses that day's research too); the most recent
    research for an article wins, as long as it was itself done within the past
    REUSE_DAYS days (each run copies reused research forward, so a file's date
    isn't the research's age). Only articles whose research succeeded (have
    a summary) are cached, so a failed article is researched again instead of
    carrying the failure forward.
    """
    cache = {}
    oldest = (day - dt.timedelta(days=REUSE_DAYS - 1)).isoformat()
    for back in range(REUSE_DAYS - 1, -1, -1):  # oldest first; later days overwrite
        d = day - dt.timedelta(days=back)
        path = out / lang / "archive" / f"{d.isoformat()}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for a in data.get("articles") or []:
            if not (isinstance(a, dict) and a.get("summary")):
                continue
            # Older files have no researched_on: their research is from that day.
            entry = {"researched_on": data.get("date") or d.isoformat(),
                     **{k: a[k] for k in RESEARCH_FIELDS if k in a}}
            # Each run copies reused research forward, so the file's date isn't
            # its age: research older than the window is redone, not reused.
            if str(entry["researched_on"]) < oldest:
                continue
            cache[cache_key(a)] = entry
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
                   feed_day: dt.date | None = None, totals: Usage | None = None) -> bool:
    """Fetch, research and write one language's list. Returns True if written."""
    views_date, raw = fetch_most_read(feed_day or day, lang)
    articles = [article_record(a, lang) for a in raw]
    # Wikimedia's own ranks skip pages it filters out (e.g. 1, 2, 4, 7...),
    # so number the list 1-10 in order.
    for i, a in enumerate(articles, start=1):
        a["rank"] = i
    log.info("[%s] Fetched %d most-read articles for %s", lang, len(articles), views_date)

    # Every run (4 AM and 1 PM) fetches the list from Wikipedia afresh above.
    # Articles already researched in the past REUSE_DAYS days keep that research;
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
        list(pool.map(lambda a: enrich(client, a, views_date, lang, day, totals), todo))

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
    totals = Usage()
    written = []
    for lang in langs:
        # One language failing (feed outage, API errors) must not block the others.
        try:
            if build_language(client, day, lang, args.out, feed_day, totals):
                written.append(lang)
        except Exception as e:  # noqa: BLE001 - any failure skips only this language
            log.exception("[%s] Skipped: %s", lang, e)
        # Keep at most ARCHIVE_DAYS of dated files, even for a language that failed today.
        prune_archive(args.out, lang, day)

    log.info("Updated languages: %s", ", ".join(written) or "none")
    log.info("Claude usage this run: %s", totals)
    return 0 if written else 1


if __name__ == "__main__":
    sys.exit(main())
