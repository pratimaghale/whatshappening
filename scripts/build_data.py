"""Build the data file for the What's Happening site.

1. Fetches the top 10 most-read articles on English Wikipedia from the
   Wikimedia featured-content feed.
2. For each article, asks Claude (with the web search tool) why people are
   reading it, and collects links to news coverage and to Reddit / X posts.
3. Writes everything to site/data/latest.json (plus a dated copy in
   site/data/archive/) for the static front end to render.

Usage:
    ANTHROPIC_API_KEY=... python scripts/build_data.py [--date YYYY-MM-DD]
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

import anthropic

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT / "site" / "data"

MODEL = "claude-opus-5-5"
TOP_N = 10
MAX_WORKERS = 5
MAX_CONTINUATIONS = 5
USER_AGENT = "whatshappening/1.0 (https://github.com/pratimaghale/whatshappening)"
FEED_URL = "https://api.wikimedia.org/feed/v1/wikipedia/en/featured/{y}/{m:02d}/{d:02d}"

log = logging.getLogger("build_data")

SYSTEM_PROMPT = """You research why a Wikipedia article is trending.

You will be given an article that was among the most-read articles on English
Wikipedia on a given day. Use web search to find out what happened in the
preceding few weeks that is driving interest in it: news events, releases,
deaths, anniversaries, sports results, viral moments, holidays and so on.

Search for:
- recent news coverage of the topic from reputable outlets;
- discussion of the topic on Reddit (reddit.com) and X (x.com / twitter.com).

Then reply with ONLY a JSON object, no other prose, of this shape:

{
  "summary": "2-4 sentences, plain text, on what happened recently and why people are likely reading the article. If you found no clear trigger, say so and give the most plausible reason.",
  "news": [
    {"title": "headline", "url": "https://...", "source": "outlet name", "date": "YYYY-MM-DD or empty"}
  ],
  "discourse": [
    {"title": "post or thread title", "url": "https://...", "platform": "Reddit or X"}
  ]
}

Rules:
- Only include URLs that appeared in your web search results. Never invent or
  guess a URL.
- "news": up to 5 articles, most recent and most relevant first.
- "discourse": up to 5 links to individual Reddit threads or X posts (not
  search pages or profile pages). Use an empty list if you found none.
- Keep the summary neutral and factual."""


# ---------------------------------------------------------------------------
# Wikipedia
# ---------------------------------------------------------------------------

def http_get_json(url: str) -> dict:
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return json.load(resp)


def fetch_most_read(day: dt.date) -> tuple[str, list[dict]]:
    """Return (views_date, articles) for the feed published on `day`.

    The feed for a given day reports the most-read list for the previous full
    day. If `day`'s feed has no most-read list yet, fall back one day.
    """
    for offset in range(3):
        d = day - dt.timedelta(days=offset)
        url = FEED_URL.format(y=d.year, m=d.month, d=d.day)
        try:
            feed = http_get_json(url)
        except urllib.error.HTTPError as e:
            log.warning("Feed %s returned HTTP %s", url, e.code)
            continue
        most_read = feed.get("mostread") or {}
        articles = most_read.get("articles") or []
        if articles:
            articles = sorted(articles, key=lambda a: a.get("rank", 10**6))
            views_date = (most_read.get("date") or d.isoformat()).rstrip("Z")
            return views_date, articles[:TOP_N]
    raise RuntimeError(f"No most-read data found for {day} or the two days before")


def article_record(a: dict) -> dict:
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
        "url": urls.get("page") or "https://en.wikipedia.org/wiki/" + urllib.parse.quote(a.get("title", "")),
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


DISCOURSE_HOSTS = ("reddit.com", "x.com", "twitter.com", "redd.it")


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
        is_social = any(host == h or host.endswith("." + h) for h in DISCOURSE_HOSTS)
        if discourse != is_social:
            continue
        used.add(key)
        rec = {"url": url}
        for f in fields:
            rec[f] = str(item.get(f, "") or "").strip()
        if discourse and not rec.get("platform"):
            rec["platform"] = "Reddit" if "reddit" in host or "redd.it" in host else "X"
        out.append(rec)
    return out[:5]


def research(client: anthropic.Anthropic, article: dict, views_date: str) -> dict:
    views = f"{article['views']:,}" if article.get("views") is not None else "unknown"
    prompt = (
        f"Article: {article['title']}\n"
        f"Wikipedia description: {article['description'] or '(none)'}\n"
        f"Extract: {article['extract']}\n"
        f"Page views on {views_date}: {views}\n"
        f"Rank among most-read English Wikipedia articles that day: {article['rank']}\n\n"
        "Why are people reading this article right now?"
    )
    messages = [{"role": "user", "content": prompt}]
    tools = [{"type": "web_search_20260209", "name": "web_search", "max_uses": 8}]

    all_content = []
    response = None
    for _ in range(MAX_CONTINUATIONS + 1):
        with client.beta.messages.stream(
            model=MODEL,
            max_tokens=32000,
            system=SYSTEM_PROMPT,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"],
            fallbacks="default",
            tools=tools,
            messages=messages,
        ) as stream:
            response = stream.get_final_message()
        all_content.extend(response.content)
        if response.stop_reason != "pause_turn":
            break
        # Resume the server-side tool loop: resend with the paused assistant turn.
        messages = [messages[0], {"role": "assistant", "content": response.content}]

    if response.stop_reason == "refusal":
        raise RuntimeError(f"Model declined: {getattr(response.stop_details, 'category', None)}")

    text = "".join(b.text for b in response.content if b.type == "text")
    data = extract_json(text)
    seen = collect_search_urls(all_content)
    return {
        "summary": str(data.get("summary", "")).strip(),
        "news": clean_links(data.get("news"), seen, ("title", "source", "date"), discourse=False),
        "discourse": clean_links(data.get("discourse"), seen, ("title", "platform"), discourse=True),
    }


def enrich(client: anthropic.Anthropic, article: dict, views_date: str) -> dict:
    try:
        article.update(research(client, article, views_date))
        log.info("Researched #%s %s", article["rank"], article["title"])
    except (anthropic.APIError, ValueError, RuntimeError) as e:
        log.error("Research failed for %s: %s", article["title"], e)
        article.update({"summary": None, "news": [], "discourse": []})
    q = urllib.parse.quote(article["title"])
    article["search_links"] = {
        "reddit": f"https://www.reddit.com/search/?q={q}&sort=new",
        "x": f"https://x.com/search?q={q}&f=live",
        "news": f"https://news.google.com/search?q={q}",
    }
    return article


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--date", help="Feed date YYYY-MM-DD (default: today, UTC)")
    parser.add_argument("--out", type=Path, default=DATA_DIR)
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(message)s")

    day = dt.date.fromisoformat(args.date) if args.date else dt.datetime.now(dt.timezone.utc).date()
    views_date, raw = fetch_most_read(day)
    articles = [article_record(a) for a in raw]
    log.info("Fetched %d most-read articles for %s", len(articles), views_date)

    client = anthropic.Anthropic()
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        articles = list(pool.map(lambda a: enrich(client, a, views_date), articles))

    if not any(a.get("summary") for a in articles):
        log.error("Research failed for every article; not overwriting existing data")
        return 1

    payload = {
        "date": day.isoformat(),
        "views_date": views_date,
        "generated_at": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
        "articles": articles,
    }
    args.out.mkdir(parents=True, exist_ok=True)
    (args.out / "archive").mkdir(exist_ok=True)
    body = json.dumps(payload, indent=2, ensure_ascii=False)
    (args.out / "latest.json").write_text(body + "\n", encoding="utf-8")
    (args.out / "archive" / f"{day.isoformat()}.json").write_text(body + "\n", encoding="utf-8")
    log.info("Wrote %s", args.out / "latest.json")
    return 0


if __name__ == "__main__":
    sys.exit(main())
