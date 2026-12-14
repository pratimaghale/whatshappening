"""Offline tests for scripts/build_data.py (no network, no API key needed)."""
import json
import sys
import types
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_data as bd  # noqa: E402


def _ns(**kw):
    return types.SimpleNamespace(**kw)


# ---------------------------------------------------------------------------
# Fakes for the Claude API
# ---------------------------------------------------------------------------

def _usage(input_tokens=1000, output_tokens=200, cache_read=0, cache_write=0, searches=1):
    return _ns(input_tokens=input_tokens, output_tokens=output_tokens,
               cache_read_input_tokens=cache_read, cache_creation_input_tokens=cache_write,
               server_tool_use=_ns(web_search_requests=searches))


def _search_block(urls):
    return _ns(type="web_search_tool_result",
               content=[_ns(type="web_search_result", url=u) for u in urls])


def _response(content, stop_reason="end_turn", usage=None, container=None):
    return _ns(stop_reason=stop_reason, stop_details=None, content=content,
               usage=usage or _usage(), container=container)


def _answer(news, summary="Foo released a film.", searched=None, **kw):
    blocks = [_search_block(searched)] if searched else []
    blocks.append(_ns(type="text", text=json.dumps({
        "summary": summary,
        "news": [{"url": u, "title": "t", "source": "s"} for u in news],
    })))
    return _response(blocks, **kw)


class _FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


def _client(responses, calls):
    it = iter(responses)

    def stream(**kw):
        calls.append(kw)
        return _FakeStream(next(it))

    return _ns(messages=_ns(stream=stream))


NEWS = [f"https://outlet{i}.example/story" for i in range(4)]
ARTICLE = {"title": "Foo", "description": "", "extract": "x", "views": 5, "rank": 1}


# ---------------------------------------------------------------------------
# Parsing and link filtering
# ---------------------------------------------------------------------------

def test_extract_json_fenced_and_bare():
    assert bd.extract_json('Here:\n```json\n{"a": 1}\n```')["a"] == 1
    assert bd.extract_json('prefix {"a": {"b": 2}} suffix')["a"]["b"] == 2


def test_clean_links_keeps_only_seen_news_urls():
    seen = {bd.normalize_url(u): u for u in [
        "https://www.bbc.com/news/1", "https://www.reddit.com/r/news/comments/abc/x/",
        "https://x.com/someone/status/123", "https://apnews.com/a",
    ]}
    items = [
        {"url": "https://bbc.com/news/1", "title": "BBC", "source": "BBC"},
        {"url": "https://made-up.example/news", "title": "Invented"},
        {"url": "https://www.reddit.com/r/news/comments/abc/x", "title": "Reddit"},
        {"url": "https://x.com/someone/status/123", "title": "X post"},
        {"url": "javascript:alert(1)", "title": "bad"},
        {"url": "https://www.bbc.com/news/1/", "title": "duplicate"},
        {"url": "https://apnews.com/a", "title": "AP", "source": "AP"},
    ]
    assert [n["title"] for n in bd.clean_links(items, seen)] == ["BBC", "AP"]


def test_clean_links_matches_the_query_and_publishes_the_search_results_url():
    search_results = [
        "https://news.example.com/article.php?id=1&utm_source=feed",
        "https://news.example.com/article.php?id=2",
    ]
    seen = {bd.normalize_url(u): u for u in search_results}
    items = [
        {"url": "https://news.example.com/article.php?id=999", "title": "guessed id"},
        {"url": "https://www.news.example.com/article.php?id=1", "title": "one"},
        {"url": "https://news.example.com/article.php?id=2&utm_campaign=x", "title": "two"},
    ]
    out = bd.clean_links(items, seen)
    assert [n["title"] for n in out] == ["one", "two"]  # different ids are different stories
    assert [n["url"] for n in out] == search_results  # exactly as the search returned them


def test_article_record_maps_feed_fields():
    raw = {
        "rank": 3, "views": 12345, "title": "Foo_Bar", "description": "a thing", "extract": "Foo is...",
        "titles": {"normalized": "Foo Bar", "display": "<i>Foo Bar</i>"},
        "thumbnail": {"source": "https://upload.wikimedia.org/x.jpg", "width": 320, "height": 200},
        "content_urls": {"desktop": {"page": "https://en.wikipedia.org/wiki/Foo_Bar"}},
    }
    rec = bd.article_record(raw)
    assert rec["title"] == "Foo Bar" and rec["rank"] == 3 and rec["views"] == 12345
    assert rec["thumbnail"]["url"].endswith("x.jpg")
    assert rec["url"] == "https://en.wikipedia.org/wiki/Foo_Bar"


def test_prompt_rules():
    p = bd.SYSTEM_PROMPT
    assert "Never refer to yourself" in p
    assert "first sentence must stand on its own" in p
    assert "discourse" not in p and "x.com/<user>" not in p


# ---------------------------------------------------------------------------
# The research request
# ---------------------------------------------------------------------------

def test_request_uses_capped_filtered_search_and_prompt_caching():
    calls = []
    client = _client([_answer(NEWS, searched=NEWS)], calls)
    out = bd.research(client, dict(ARTICLE), "2026-11-28", "en")
    assert out == {"summary": "Foo released a film.",
                   "news": [{"url": u, "title": "t", "source": "s", "date": ""} for u in NEWS]}
    req = calls[0]
    assert req["model"] == "claude-haiku-5-5"
    assert req["tools"] == [{"type": "web_search_20260318", "name": "web_search", "max_uses": 4}]
    assert req["cache_control"] == {"type": "ephemeral"}
    assert req["system"] == bd.SYSTEM_PROMPT  # fixed text first, so it caches across articles
    assert "container" not in req  # nothing to continue yet


def test_prompt_asks_for_article_language():
    calls = []
    bd.research(_client([_answer(NEWS, searched=NEWS)], calls), dict(ARTICLE), "2026-11-28", "es")
    prompt = calls[0]["messages"][0]["content"]
    assert "Spanish (es.wikipedia.org)" in prompt and "Write the summary in Spanish" in prompt
    assert "X posts" not in prompt


def test_pause_turn_resumes_in_the_same_container():
    paused = _response([_search_block(NEWS)], stop_reason="pause_turn", container=_ns(id="cntr_1"))
    done = _answer(NEWS)
    calls = []
    out = bd.research(_client([paused, done], calls), dict(ARTICLE), "2026-11-28")
    assert len(out["news"]) == 4
    assert len(calls) == 2
    assert calls[1]["container"] == "cntr_1"
    assert calls[1]["messages"][-1]["role"] == "assistant"


def test_short_news_gets_one_top_up_turn_in_the_same_container():
    first = _answer(NEWS[:1], searched=NEWS[:1], container=_ns(id="cntr_9"))
    second = _answer(NEWS, searched=NEWS)
    calls = []
    out = bd.research(_client([first, second], calls), dict(ARTICLE), "2026-11-28")
    assert len(calls) == 2
    assert [m["role"] for m in calls[1]["messages"]] == ["user", "assistant", "user"]
    assert "Search again" in calls[1]["messages"][-1]["content"]
    assert calls[1]["container"] == "cntr_9"
    assert [n["url"] for n in out["news"]] == NEWS  # merged, deduplicated


def test_top_up_skipped_when_it_would_approach_the_prompt_limit():
    # The first turn already used 70K prompt tokens: resending it plus new search
    # results could pass 100K, so no top-up request is sent.
    big = _answer(NEWS[:1], searched=NEWS[:1], usage=_usage(input_tokens=60_000, cache_read=10_000))
    calls = []
    out = bd.research(_client([big], calls), dict(ARTICLE), "2026-11-28")
    assert len(calls) == 1 and len(out["news"]) == 1


def test_resume_stopped_before_it_would_pass_the_prompt_limit():
    paused = _response([_search_block(NEWS)], stop_reason="pause_turn", usage=_usage(input_tokens=75_000))
    calls = []
    with pytest.raises(RuntimeError, match="prompt tokens"):
        bd.research(_client([paused], calls), dict(ARTICLE), "2026-11-28")
    assert len(calls) == 1


def test_usage_is_totalled_per_article_and_per_run():
    first = _answer(NEWS[:1], searched=NEWS[:1], usage=_usage(1000, 100, cache_write=500, searches=3))
    second = _answer(NEWS, searched=NEWS, usage=_usage(2000, 150, cache_read=1500, searches=1))
    usage = bd.Usage()
    bd.research(_client([first, second], []), dict(ARTICLE), "2026-11-28", usage=usage)
    assert (usage.requests, usage.searches, usage.input, usage.cache_write, usage.cache_read, usage.output) == \
        (2, 4, 3000, 500, 1500, 250)
    assert usage.largest_prompt == 3500
    totals = bd.Usage()
    totals.merge(usage)
    totals.merge(usage)
    assert totals.searches == 8 and "8 searches" in str(totals)


# ---------------------------------------------------------------------------
# Whole runs
# ---------------------------------------------------------------------------

def _feed(titles, lang="en"):
    return {"mostread": {"date": "2026-11-29Z", "articles": [
        {"rank": i, "title": t, "titles": {"normalized": t.replace("_", " ")},
         "description": f"fresh description {t}",
         "content_urls": {"desktop": {"page": f"https://{lang}.wikipedia.org/wiki/{t}"}}}
        for i, t in enumerate(titles, start=1)]}}


def _write_archive(out, lang, day, articles):
    d = out / lang / "archive"
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{day}.json").write_text(json.dumps({"lang": lang, "date": day, "articles": articles}))


def _fake_research(calls, fail=()):
    def research(client, article, views_date, lang, usage=None):
        calls.append(article["title"])
        if article["title"] in fail:
            raise RuntimeError("boom")
        return {"summary": f"new {article['title']}", "news": []}
    return research


def _run(tmp_path, monkeypatch, titles, day="2026-11-30", langs="en"):
    calls = []
    monkeypatch.setattr(bd, "http_get_json", lambda url: _feed(titles))
    monkeypatch.setattr(bd, "research", _fake_research(calls))
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", day, "--langs", langs, "--out", str(tmp_path)]) == 0
    return calls, json.loads((tmp_path / "en" / "latest.json").read_text())


def test_main_end_to_end(tmp_path, monkeypatch):
    feed = {"mostread": {"date": "2026-11-28Z", "articles": [
        # Wikimedia's ranks have gaps where it filtered pages out.
        {"rank": i + i // 3, "views": 1000 - i, "title": f"T{i}", "titles": {"normalized": f"T {i}"},
         "extract": "e", "content_urls": {"desktop": {"page": f"https://en.wikipedia.org/wiki/T{i}"}}}
        for i in range(12, 0, -1)
    ]}}
    calls = []
    monkeypatch.setattr(bd, "http_get_json", lambda url: feed)
    monkeypatch.setattr(bd, "research", _fake_research(calls, fail={"T 2"}))
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-11-29", "--langs", "en", "--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "en" / "latest.json").read_text())
    assert data["date"] == "2026-11-29" and data["views_date"] == "2026-11-28" and data["lang"] == "en"
    assert [a["rank"] for a in data["articles"]] == list(range(1, 11))  # renumbered 1-10
    assert [a["title"] for a in data["articles"]] == [f"T {i}" for i in range(1, 11)]  # order kept
    assert data["articles"][1]["summary"] is None  # failure is isolated
    assert "discourse" not in data["articles"][1]
    assert data["articles"][0]["search_links"] == {"news": "https://news.google.com/search?q=T%201&hl=en"}
    assert (tmp_path / "en" / "archive" / "2026-11-29.json").exists()


def test_only_english_spanish_and_french(tmp_path, monkeypatch):
    assert list(bd.LANGUAGES) == ["en", "es", "fr"]
    with pytest.raises(SystemExit):
        bd.main(["--langs", "de"])

    def feed_for(url):
        lang = url.split("/wikipedia/")[1].split("/")[0]
        if lang == "fr":
            raise bd.urllib.error.URLError("feed down")
        return _feed(["A"], lang)
    seen_langs = []
    monkeypatch.setattr(bd, "http_get_json", feed_for)
    monkeypatch.setattr(bd, "research", lambda c, a, v, l, usage=None: seen_langs.append(l) or {"summary": "s", "news": []})
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-11-29", "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["en", "es"]  # fr failed, kept nothing new
    assert seen_langs == ["en", "es"]


def test_a_feed_that_isnt_json_skips_only_that_language(tmp_path, monkeypatch):
    def feeds(url):
        if "/es/" in url:
            raise json.JSONDecodeError("Expecting value", "<html>", 0)  # an error page
        if "/fr/" in url:
            raise ValueError("something unexpected")
        return _feed(["A"])
    monkeypatch.setattr(bd, "http_get_json", feeds)
    monkeypatch.setattr(bd, "research", lambda c, a, v, l, usage=None: {"summary": "s", "news": []})
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-11-29", "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["en"]


def test_an_unexpected_error_in_one_language_does_not_stop_the_others(tmp_path, monkeypatch):
    def research(client, article, views_date, lang, usage=None):
        return {"summary": "s", "news": []}
    real_build = bd.build_language

    def build(client, day, lang, out, feed_day=None, totals=None):
        if lang == "es":
            raise KeyError("boom")
        return real_build(client, day, lang, out, feed_day, totals)
    monkeypatch.setattr(bd, "http_get_json", lambda url: _feed(["A"]))
    monkeypatch.setattr(bd, "research", research)
    monkeypatch.setattr(bd, "build_language", build)
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-11-29", "--out", str(tmp_path)]) == 0
    assert sorted(p.name for p in tmp_path.iterdir()) == ["en", "fr"]


# ---------------------------------------------------------------------------
# Reusing research from the past 7 days
# ---------------------------------------------------------------------------

def test_research_from_the_past_seven_days_is_reused(tmp_path, monkeypatch):
    news = [{"url": "https://apnews.com/a", "title": "AP", "source": "AP", "date": ""}]
    _write_archive(tmp_path, "en", "2026-11-24", [  # 6 days before Nov 30: still reused
        {"title": "Week old", "url": "https://en.wikipedia.org/wiki/Week_old", "summary": "old W", "news": news}])
    _write_archive(tmp_path, "en", "2026-11-23", [  # 7 days before: too old
        {"title": "Too old", "url": "https://en.wikipedia.org/wiki/Too_old", "summary": "old T", "news": []}])
    _write_archive(tmp_path, "en", "2026-11-29", [
        {"title": "Kept", "url": "https://en.wikipedia.org/wiki/Kept", "summary": "old K", "news": [],
         "researched_on": "2026-11-27"},
        {"title": "Failed", "url": "https://en.wikipedia.org/wiki/Failed", "summary": None, "news": []}])
    calls, data = _run(tmp_path, monkeypatch, ["New", "Week_old", "Kept", "Too_old", "Failed"])
    assert sorted(calls) == ["Failed", "New", "Too old"]
    by = {a["title"]: a for a in data["articles"]}
    assert by["Week old"]["summary"] == "old W" and by["Week old"]["news"] == news
    assert by["Week old"]["researched_on"] == "2026-11-24"
    assert by["Kept"]["researched_on"] == "2026-11-27"  # original research date carries forward
    assert by["Kept"]["rank"] == 3 and by["Kept"]["description"] == "fresh description Kept"
    assert by["New"]["researched_on"] == "2026-11-30"


def test_research_older_than_seven_days_is_redone_even_if_carried_forward(tmp_path, monkeypatch):
    # Yesterday's file still carries research first done 8 days before today.
    _write_archive(tmp_path, "en", "2026-11-29", [
        {"title": "Long runner", "url": "https://en.wikipedia.org/wiki/Long_runner", "summary": "stale",
         "news": [], "researched_on": "2026-11-22"},
        {"title": "Recent", "url": "https://en.wikipedia.org/wiki/Recent", "summary": "fresh",
         "news": [], "researched_on": "2026-11-24"}])
    calls, data = _run(tmp_path, monkeypatch, ["Long_runner", "Recent"])
    assert calls == ["Long runner"]
    by = {a["title"]: a for a in data["articles"]}
    assert by["Long runner"]["summary"] == "new Long runner"
    assert by["Long runner"]["researched_on"] == "2026-11-30"
    assert by["Recent"]["summary"] == "fresh" and by["Recent"]["researched_on"] == "2026-11-24"


def test_an_article_in_the_list_for_30_days_is_researched_once_a_week(tmp_path, monkeypatch):
    calls = []
    monkeypatch.setattr(bd, "http_get_json", lambda url: _feed(["Evergreen"]))
    monkeypatch.setattr(bd, "research", _fake_research(calls))
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    start = bd.dt.date(2026, 11, 1)
    days = []
    for n in range(30):
        day = (start + bd.dt.timedelta(days=n)).isoformat()
        before = len(calls)
        assert bd.main(["--date", day, "--langs", "en", "--out", str(tmp_path)]) == 0
        if len(calls) > before:
            days.append(day)
    assert days == ["2026-11-01", "2026-11-08", "2026-11-15", "2026-11-22", "2026-11-29"]


def test_most_recent_research_wins(tmp_path, monkeypatch):
    for day, summary in (("2026-11-25", "older"), ("2026-11-28", "newer")):
        _write_archive(tmp_path, "en", day, [{"title": "A", "url": "https://en.wikipedia.org/wiki/A", "summary": summary}])
    calls, data = _run(tmp_path, monkeypatch, ["A"])
    assert calls == [] and data["articles"][0]["summary"] == "newer"


def test_4am_and_1pm_make_no_repeat_calls(tmp_path, monkeypatch):
    calls = []
    fail_once = {"Flaky"}

    def research(client, article, views_date, lang, usage=None):
        calls.append(article["title"])
        if article["title"] in fail_once:
            fail_once.discard(article["title"])
            raise RuntimeError("API error")
        return {"summary": f"about {article['title']}", "news": []}

    monkeypatch.setattr(bd, "research", research)
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())

    def run(titles, day):
        calls.clear()
        monkeypatch.setattr(bd, "http_get_json", lambda url: _feed(titles))
        assert bd.main(["--date", day, "--langs", "en", "--out", str(tmp_path)]) == 0
        return list(calls)

    assert sorted(run(["Old", "Kept"], "2026-11-29")) == ["Kept", "Old"]
    assert sorted(run(["Kept", "Fresh", "Flaky"], "2026-11-30")) == ["Flaky", "Fresh"]  # 4 AM
    assert run(["Kept", "Fresh", "Flaky"], "2026-11-30") == ["Flaky"]  # 1 PM: only the retry
    assert run(["Kept", "Fresh", "Flaky"], "2026-11-30") == []


# ---------------------------------------------------------------------------
# Which Wikimedia list each run fetches
# ---------------------------------------------------------------------------

def _dated_feeds(published_through, requested):
    """Fake Wikimedia: the feed dated D carries the list for D-1, which exists
    only once that day's list is published (D-1 <= published_through)."""
    def get(url):
        y, m, d = url.rstrip("/").split("/")[-3:]
        feed_date = bd.dt.date(int(y), int(m), int(d))
        requested.append(feed_date.isoformat())
        views = feed_date - bd.dt.timedelta(days=1)
        if views > published_through:
            raise bd.urllib.error.HTTPError(url, 404, "Not Found", {}, None)
        return {"mostread": {"date": views.isoformat() + "Z", "articles": [
            {"rank": 1, "title": f"Top_{views}", "titles": {"normalized": f"Top {views}"},
             "content_urls": {"desktop": {"page": f"https://en.wikipedia.org/wiki/Top_{views}"}}}]}}
    return get


def _live_run(tmp_path, monkeypatch, pacific, utc, published_through):
    requested = []
    monkeypatch.setattr(bd, "http_get_json", _dated_feeds(bd.dt.date.fromisoformat(published_through), requested))
    monkeypatch.setattr(bd, "pacific_today", lambda: bd.dt.date.fromisoformat(pacific))
    monkeypatch.setattr(bd, "utc_today", lambda: bd.dt.date.fromisoformat(utc))
    monkeypatch.setattr(bd, "research", lambda c, a, v, l, usage=None: {"summary": "s", "news": []})
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--langs", "en", "--out", str(tmp_path)]) == 0
    return json.loads((tmp_path / "en" / "latest.json").read_text()), requested


def test_4am_and_1pm_runs_fetch_yesterdays_list_the_newest_that_exists(tmp_path, monkeypatch):
    for _ in ("4 AM", "1 PM"):
        data, requested = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-11-30", "2026-11-29")
        assert requested == ["2026-11-30"]
        assert data["date"] == "2026-11-30" and data["views_date"] == "2026-11-29"


def test_evening_run_gets_todays_list_once_published(tmp_path, monkeypatch):
    data, requested = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-12-01", "2026-11-30")
    assert requested == ["2026-12-01"] and data["views_date"] == "2026-11-30"


def test_falls_back_only_while_the_newest_list_is_unpublished(tmp_path, monkeypatch, caplog):
    with caplog.at_level("WARNING"):
        data, requested = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-11-30", "2026-11-28")
    assert requested == ["2026-11-30", "2026-11-29"] and data["views_date"] == "2026-11-28"
    assert "isn't published yet" in caplog.text
    data, _ = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-11-30", "2026-11-29")
    assert data["views_date"] == "2026-11-29"


# ---------------------------------------------------------------------------
# Archive retention
# ---------------------------------------------------------------------------

def test_archive_keeps_at_most_seven_days(tmp_path, monkeypatch):
    for lang in ("en", "es"):
        d = tmp_path / lang / "archive"
        d.mkdir(parents=True)
        for n in range(1, 13):  # Nov 19 .. Nov 30
            (d / f"2026-11-{18 + n:02d}.json").write_text("{}")
        (d / "notes.json").write_text("{}")  # not a dated file: left alone

    def feeds(url):
        if "/es/" in url:
            raise bd.urllib.error.URLError("feed down")  # es fails today
        return _feed(["A"])
    monkeypatch.setattr(bd, "http_get_json", feeds)
    monkeypatch.setattr(bd, "research", lambda c, a, v, l, usage=None: {"summary": "s", "news": []})
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-12-01", "--langs", "en,es", "--out", str(tmp_path)]) == 0
    en = sorted(f.name for f in (tmp_path / "en" / "archive").iterdir())
    es = sorted(f.name for f in (tmp_path / "es" / "archive").iterdir())
    assert en == [f"2026-11-{n}.json" for n in range(25, 31)] + ["2026-12-01.json", "notes.json"]
    assert es == [f"2026-11-{n}.json" for n in range(25, 31)] + ["notes.json"]
