"""Offline tests for scripts/build_data.py (no network, no API key needed)."""
import json
import sys
import types
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import build_data as bd  # noqa: E402


def test_extract_json_fenced_and_bare():
    assert bd.extract_json('Here:\n```json\n{"a": 1}\n```')["a"] == 1
    assert bd.extract_json('prefix {"a": {"b": 2}} suffix')["a"]["b"] == 2


def test_clean_links_keeps_only_seen_urls_and_splits_social():
    seen = {bd.normalize_url(u) for u in [
        "https://www.bbc.com/news/1",
        "https://www.reddit.com/r/news/comments/abc/x/",
        "https://x.com/someone/status/123",
        "https://x.com/someone",
    ]}
    items = [
        {"url": "https://bbc.com/news/1", "title": "BBC", "source": "BBC"},
        {"url": "https://made-up.example/news", "title": "Invented"},
        {"url": "https://www.reddit.com/r/news/comments/abc/x", "title": "Reddit thread"},
        {"url": "https://x.com/someone", "title": "Profile page"},
        {"url": "javascript:alert(1)", "title": "bad"},
    ]
    news = bd.clean_links(items, seen, ("title", "source", "date"), discourse=False)
    assert [n["title"] for n in news] == ["BBC"]
    social = bd.clean_links(items + [{"url": "https://x.com/someone/status/123", "title": "Post"}],
                            seen, ("title", "platform"), discourse=True)
    # Reddit is excluded everywhere; only individual X posts count as discourse.
    assert [(s["title"], s["platform"]) for s in social] == [("Post", "X")]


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


def test_main_end_to_end_with_fakes(tmp_path, monkeypatch):
    feed = {"mostread": {"date": "2026-11-28Z", "articles": [
        # Wikimedia's ranks have gaps where it filtered pages out.
        {"rank": i + i // 3, "views": 1000 - i, "title": f"T{i}", "titles": {"normalized": f"T {i}"},
         "extract": "e", "content_urls": {"desktop": {"page": f"https://en.wikipedia.org/wiki/T{i}"}}}
        for i in range(12, 0, -1)
    ]}}
    monkeypatch.setattr(bd, "http_get_json", lambda url: feed)

    def fake_research(client, article, views_date, lang):
        if article["rank"] == 2:
            raise RuntimeError("boom")
        return {"summary": f"why {article['title']}", "news": [], "discourse": []}

    monkeypatch.setattr(bd, "research", fake_research)
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-11-29", "--langs", "en", "--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "en" / "latest.json").read_text())
    assert data["date"] == "2026-11-29" and data["views_date"] == "2026-11-28"
    assert [a["rank"] for a in data["articles"]] == list(range(1, 11))  # renumbered 1-10
    assert [a["title"] for a in data["articles"]] == [f"T {i}" for i in range(1, 11)]  # order kept
    assert data["articles"][1]["summary"] is None  # failure is isolated
    assert "reddit" not in data["articles"][0]["search_links"]
    assert data["articles"][0]["search_links"]["x"].startswith("https://x.com/search")
    assert (tmp_path / "en" / "archive" / "2026-11-29.json").exists()
    assert data["lang"] == "en"


def test_all_languages_written_and_one_failure_isolated(tmp_path, monkeypatch):
    def feed_for(url):
        lang = url.split("/wikipedia/")[1].split("/")[0]
        if lang == "sv":
            raise bd.urllib.error.URLError("feed down")
        return {"mostread": {"date": "2026-11-28Z", "articles": [
            {"rank": i, "title": f"{lang}{i}", "titles": {"normalized": f"{lang} {i}"},
             "content_urls": {"desktop": {"page": f"https://{lang}.wikipedia.org/wiki/{lang}{i}"}}}
            for i in range(1, 11)]}}

    seen_langs = []

    def fake_research(client, article, views_date, lang):
        seen_langs.append(lang)
        return {"summary": f"{lang} summary", "news": [], "discourse": []}

    monkeypatch.setattr(bd, "http_get_json", feed_for)
    monkeypatch.setattr(bd, "research", fake_research)
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-11-29", "--out", str(tmp_path)]) == 0
    for lang in ("en", "de", "fr", "es", "nl"):
        d = json.loads((tmp_path / lang / "latest.json").read_text())
        assert d["lang"] == lang and d["articles"][0]["url"].startswith(f"https://{lang}.wikipedia.org/")
        assert d["articles"][0]["search_links"]["news"].endswith(f"&hl={lang}")
    assert not (tmp_path / "sv").exists()  # failed language keeps its old data
    assert set(seen_langs) == {"en", "de", "fr", "es", "nl"}


def test_unknown_language_rejected():
    import pytest
    with pytest.raises(SystemExit):
        bd.main(["--langs", "xx"])


def test_research_prompt_asks_for_article_language():
    calls = []
    answer = _ns(stop_reason="end_turn", stop_details=None, content=[_ns(type="text", text=json.dumps(
        {"summary": "Satz eins. Satz zwei.", "news": [], "discourse": []}))])

    def stream(**kw):
        calls.append(kw)
        return _FakeStream(answer)

    client = _ns(messages=_ns(stream=stream))
    bd.research(client, {"title": "T", "description": "", "extract": "", "views": 1, "rank": 1}, "2026-11-28", "de")
    prompt = calls[0]["messages"][0]["content"]
    assert "German (de.wikipedia.org)" in prompt and "Write the summary in German" in prompt


def _ns(**kw):
    return types.SimpleNamespace(**kw)


class _FakeStream:
    def __init__(self, msg):
        self.msg = msg

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def get_final_message(self):
        return self.msg


def _search_block(urls):
    return _ns(type="web_search_tool_result",
               content=[_ns(type="web_search_result", url=u) for u in urls])


def _answer(news, discourse, summary="Foo released a film."):
    return _ns(stop_reason="end_turn", stop_details=None, content=[_ns(type="text", text=json.dumps({
        "summary": summary,
        "news": [{"url": u, "title": "t", "source": "s"} for u in news],
        "discourse": [{"url": u, "title": "t"} for u in discourse],
    }))])


def _client(responses, calls):
    it = iter(responses)

    def stream(**kw):
        calls.append(kw)
        return _FakeStream(next(it))

    return _ns(messages=_ns(stream=stream))


NEWS = [f"https://outlet{i}.example/story" for i in range(4)]
POSTS = ["https://x.com/a/status/1", "https://x.com/b/status/2",
         "https://twitter.com/c/status/3", "https://x.com/d/status/4"]
ARTICLE = {"title": "Foo", "description": "", "extract": "x", "views": 5, "rank": 1}


def test_research_resumes_pause_turn_and_skips_topup_when_enough():
    paused = _ns(stop_reason="pause_turn", stop_details=None, content=[_search_block(NEWS + POSTS)])
    done = _answer(NEWS + ["https://invented.example/x"], POSTS)
    calls = []
    out = bd.research(_client([paused, done], calls), dict(ARTICLE), "2026-11-28")
    assert out["summary"] == "Foo released a film."
    assert len(out["news"]) == 4 and len(out["discourse"]) == 4
    assert [d["platform"] for d in out["discourse"]] == ["X", "X", "X", "X"]
    assert len(calls) == 2 and calls[1]["messages"][-1]["role"] == "assistant"
    assert calls[0]["model"] == "claude-haiku-5-5" and "fallbacks" not in calls[0]
    assert calls[0]["tools"][0]["type"] == "web_search_20250305"


def test_research_tops_up_short_lists():
    first = _ns(stop_reason="end_turn", stop_details=None,
                content=[_search_block(NEWS[:1] + POSTS[:1])] + _answer(NEWS[:1], POSTS[:1]).content)
    second = _ns(stop_reason="end_turn", stop_details=None,
                 content=[_search_block(NEWS + POSTS)] + _answer(NEWS, POSTS).content)
    calls = []
    out = bd.research(_client([first, second], calls), dict(ARTICLE), "2026-11-28")
    assert len(calls) == 2
    followup = calls[1]["messages"]
    assert [m["role"] for m in followup] == ["user", "assistant", "user"]
    assert "Search again" in followup[-1]["content"]
    assert [n["url"] for n in out["news"]] == NEWS  # merged, deduplicated
    assert len(out["discourse"]) == 4


def test_reddit_links_never_used_as_news():
    seen = {bd.normalize_url("https://www.reddit.com/r/news/comments/1/x/"),
            bd.normalize_url("https://apnews.com/a")}
    items = [{"url": "https://www.reddit.com/r/news/comments/1/x/", "title": "r"},
             {"url": "https://apnews.com/a", "title": "AP"}]
    assert [n["title"] for n in bd.clean_links(items, seen, ("title",), discourse=False)] == ["AP"]


def test_prompt_forbids_first_person_and_reddit_discourse():
    assert "Never refer to yourself" in bd.SYSTEM_PROMPT
    assert "never Reddit" in bd.SYSTEM_PROMPT
    assert "first sentence must stand on its own" in bd.SYSTEM_PROMPT


# ---------------------------------------------------------------------------
# Cache: articles in yesterday's list are not researched again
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


def _run(tmp_path, monkeypatch, titles, day="2026-11-30"):
    researched = []

    def fake_research(client, article, views_date, lang):
        researched.append(article["title"])
        return {"summary": f"new {article['title']}", "news": [], "discourse": []}

    monkeypatch.setattr(bd, "http_get_json", lambda url: _feed(titles))
    monkeypatch.setattr(bd, "research", fake_research)
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", day, "--langs", "en", "--out", str(tmp_path)]) == 0
    return researched, json.loads((tmp_path / "en" / "latest.json").read_text())


def test_articles_from_yesterday_are_reused(tmp_path, monkeypatch):
    news = [{"url": "https://apnews.com/a", "title": "AP", "source": "AP", "date": ""}]
    _write_archive(tmp_path, "en", "2026-11-29", [
        {"rank": 3, "title": "Kept A", "url": "https://en.wikipedia.org/wiki/Kept_A",
         "summary": "old A", "news": news, "discourse": [], "researched_on": "2026-11-27"},
        {"rank": 7, "title": "Kept B", "url": "https://en.wikipedia.org/wiki/Kept_B",
         "summary": "old B", "news": [], "discourse": []},
        {"rank": 1, "title": "Dropped", "url": "https://en.wikipedia.org/wiki/Dropped", "summary": "gone"},
    ])
    researched, data = _run(tmp_path, monkeypatch, ["New_1", "Kept_B", "Kept_A", "New_2"])

    assert sorted(researched) == ["New 1", "New 2"]
    by = {a["title"]: a for a in data["articles"]}
    # Reused research, fresh feed fields and today's rank.
    assert by["Kept A"]["summary"] == "old A" and by["Kept A"]["news"] == news
    assert by["Kept A"]["rank"] == 3 and by["Kept A"]["description"] == "fresh description Kept_A"
    assert by["Kept B"]["rank"] == 2 and by["Kept B"]["summary"] == "old B"
    # The original research date carries forward; files without one count as that day's.
    assert by["Kept A"]["researched_on"] == "2026-11-27"
    assert by["Kept B"]["researched_on"] == "2026-11-29"
    assert by["New 1"]["researched_on"] == "2026-11-30"
    assert by["Kept A"]["search_links"]["x"].startswith("https://x.com/search")
    assert "Dropped" not in by


def test_failed_research_yesterday_is_retried(tmp_path, monkeypatch):
    _write_archive(tmp_path, "en", "2026-11-29", [
        {"title": "Failed", "url": "https://en.wikipedia.org/wiki/Failed", "summary": None, "news": [], "discourse": []},
    ])
    researched, data = _run(tmp_path, monkeypatch, ["Failed"])
    assert researched == ["Failed"] and data["articles"][0]["summary"] == "new Failed"


def test_no_archive_from_yesterday_researches_everything(tmp_path, monkeypatch):
    # An older archive (two days ago) is not used: the cache is yesterday's list only.
    _write_archive(tmp_path, "en", "2026-11-28", [
        {"title": "Old", "url": "https://en.wikipedia.org/wiki/Old", "summary": "stale", "news": [], "discourse": []},
    ])
    researched, _ = _run(tmp_path, monkeypatch, ["Old", "Other"])
    assert sorted(researched) == ["Old", "Other"]


def test_cache_carries_across_several_days(tmp_path, monkeypatch):
    researched, _ = _run(tmp_path, monkeypatch, ["Steady"], day="2026-11-29")
    assert researched == ["Steady"]
    researched, data = _run(tmp_path, monkeypatch, ["Steady"], day="2026-11-30")
    assert researched == [] and data["articles"][0]["researched_on"] == "2026-11-29"


def test_same_day_rerun_reuses_todays_research(tmp_path, monkeypatch):
    researched, _ = _run(tmp_path, monkeypatch, ["A", "B"], day="2026-11-30")
    assert sorted(researched) == ["A", "B"]
    # A forced second run the same day only researches what is new since the first.
    researched, data = _run(tmp_path, monkeypatch, ["A", "B", "C"], day="2026-11-30")
    assert researched == ["C"]
    assert {a["title"]: a["summary"] for a in data["articles"]} == {"A": "new A", "B": "new B", "C": "new C"}


def test_1pm_run_makes_no_claude_calls_for_articles_done_at_4am_or_yesterday(tmp_path, monkeypatch):
    calls = []
    fail_once = {"Flaky"}

    def fake_research(client, article, views_date, lang):
        calls.append(article["title"])
        if article["title"] in fail_once:
            fail_once.discard(article["title"])
            raise RuntimeError("API error")
        return {"summary": f"about {article['title']}", "news": [], "discourse": []}

    monkeypatch.setattr(bd, "research", fake_research)
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())

    def run(titles, day):
        calls.clear()
        monkeypatch.setattr(bd, "http_get_json", lambda url: _feed(titles))
        assert bd.main(["--date", day, "--langs", "en", "--out", str(tmp_path)]) == 0
        return list(calls)

    # Yesterday's lists.
    assert sorted(run(["Old", "Kept"], "2026-11-29")) == ["Kept", "Old"]
    # 4 AM today: "Kept" comes from yesterday; only new articles are researched.
    assert sorted(run(["Kept", "Fresh", "Flaky"], "2026-11-30")) == ["Flaky", "Fresh"]
    # 1 PM today, same list: the only call is the retry for the article that failed at 4 AM.
    assert run(["Kept", "Fresh", "Flaky"], "2026-11-30") == ["Flaky"]
    # And a further run the same day makes none at all.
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
    monkeypatch.setattr(bd, "research", lambda c, a, v, l: {"summary": "s", "news": [], "discourse": []})
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--langs", "en", "--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "en" / "latest.json").read_text())
    return data, requested


def test_4am_and_1pm_runs_fetch_yesterdays_list_the_newest_that_exists(tmp_path, monkeypatch):
    # 4 AM PST Nov 30 = 12:00 UTC Nov 30; 1 PM PST = 21:00 UTC Nov 30. Nov 30 isn't over
    # in UTC at either time, so Nov 29's list is the newest possible.
    for _ in ("4 AM", "1 PM"):
        data, requested = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-11-30", "2026-11-29")
        assert requested == ["2026-11-30"]
        assert data["date"] == "2026-11-30" and data["views_date"] == "2026-11-29"


def test_evening_run_gets_todays_list_once_published(tmp_path, monkeypatch):
    # 9 PM PST Nov 30 = 05:00 UTC Dec 1: Nov 30's list exists and is used.
    data, requested = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-12-01", "2026-11-30")
    assert requested == ["2026-12-01"] and data["views_date"] == "2026-11-30"


def test_falls_back_only_while_the_newest_list_is_unpublished(tmp_path, monkeypatch, caplog):
    # 4 AM: Nov 29's list not published yet -> Nov 28's, with a warning.
    with caplog.at_level("WARNING"):
        data, requested = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-11-30", "2026-11-28")
    assert requested == ["2026-11-30", "2026-11-29"] and data["views_date"] == "2026-11-28"
    assert "isn't published yet" in caplog.text
    # 1 PM: now published -> the same day's page moves to Nov 29's list.
    data, _ = _live_run(tmp_path, monkeypatch, "2026-11-30", "2026-11-30", "2026-11-29")
    assert data["views_date"] == "2026-11-29" and data["articles"][0]["title"] == "Top 2026-11-29"


# ---------------------------------------------------------------------------
# Archive retention
# ---------------------------------------------------------------------------

def test_archive_keeps_at_most_seven_days(tmp_path, monkeypatch):
    for lang in ("en", "de"):
        d = tmp_path / lang / "archive"
        d.mkdir(parents=True)
        for n in range(1, 13):  # Nov 19 .. Nov 30
            (d / f"2026-11-{18 + n:02d}.json").write_text("{}")
        (d / "notes.json").write_text("{}")  # not a dated file: left alone

    def feeds(url):
        if "/de/" in url:
            raise bd.urllib.error.URLError("feed down")  # de fails today
        return _feed(["A"])
    monkeypatch.setattr(bd, "http_get_json", feeds)
    monkeypatch.setattr(bd, "research", lambda c, a, v, l: {"summary": "s", "news": [], "discourse": []})
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-12-01", "--langs", "en,de", "--out", str(tmp_path)]) == 0

    en = sorted(f.name for f in (tmp_path / "en" / "archive").iterdir())
    de = sorted(f.name for f in (tmp_path / "de" / "archive").iterdir())
    # Today (Dec 1) and the 6 days before: Nov 25 .. Dec 1.
    assert en == [f"2026-11-{n}.json" for n in range(25, 31)] + ["2026-12-01.json", "notes.json"]
    # A language that failed today is still pruned, keeping Nov 25 .. Nov 30.
    assert de == [f"2026-11-{n}.json" for n in range(25, 31)] + ["notes.json"]
