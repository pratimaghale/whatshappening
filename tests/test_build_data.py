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
        "https://www.reddit.com/r/news/",
        "https://x.com/someone/status/123",
        "https://x.com/someone",
    ]}
    items = [
        {"url": "https://bbc.com/news/1", "title": "BBC", "source": "BBC"},
        {"url": "https://made-up.example/news", "title": "Invented"},
        {"url": "https://www.reddit.com/r/news/comments/abc/x", "title": "Thread"},
        {"url": "https://www.reddit.com/r/news/", "title": "Subreddit page"},
        {"url": "https://x.com/someone", "title": "Profile page"},
        {"url": "javascript:alert(1)", "title": "bad"},
    ]
    news = bd.clean_links(items, seen, ("title", "source", "date"), discourse=False)
    assert [n["title"] for n in news] == ["BBC"]
    social = bd.clean_links(items + [{"url": "https://x.com/someone/status/123", "title": "Post"}],
                            seen, ("title", "platform"), discourse=True)
    assert [(s["title"], s["platform"]) for s in social] == [("Thread", "Reddit"), ("Post", "X")]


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
        {"rank": i, "views": 1000 - i, "title": f"T{i}", "titles": {"normalized": f"T {i}"},
         "extract": "e", "content_urls": {"desktop": {"page": f"https://en.wikipedia.org/wiki/T{i}"}}}
        for i in range(12, 0, -1)
    ]}}
    monkeypatch.setattr(bd, "http_get_json", lambda url: feed)

    def fake_research(client, article, views_date):
        if article["rank"] == 2:
            raise RuntimeError("boom")
        return {"summary": f"why {article['title']}", "news": [], "discourse": []}

    monkeypatch.setattr(bd, "research", fake_research)
    monkeypatch.setattr(bd.anthropic, "Anthropic", lambda: types.SimpleNamespace())
    assert bd.main(["--date", "2026-11-29", "--out", str(tmp_path)]) == 0
    data = json.loads((tmp_path / "latest.json").read_text())
    assert data["date"] == "2026-11-29" and data["views_date"] == "2026-11-28"
    assert [a["rank"] for a in data["articles"]] == list(range(1, 11))
    assert data["articles"][1]["summary"] is None  # failure is isolated
    assert data["articles"][0]["search_links"]["reddit"].startswith("https://www.reddit.com/search/")
    assert (tmp_path / "archive" / "2026-11-29.json").exists()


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
POSTS = ["https://www.reddit.com/r/movies/comments/1/foo/", "https://x.com/a/status/1",
         "https://x.com/b/status/2", "https://www.reddit.com/r/films/comments/2/bar/"]
ARTICLE = {"title": "Foo", "description": "", "extract": "x", "views": 5, "rank": 1}


def test_research_resumes_pause_turn_and_skips_topup_when_enough():
    paused = _ns(stop_reason="pause_turn", stop_details=None, content=[_search_block(NEWS + POSTS)])
    done = _answer(NEWS + ["https://invented.example/x"], POSTS)
    calls = []
    out = bd.research(_client([paused, done], calls), dict(ARTICLE), "2026-11-28")
    assert out["summary"] == "Foo released a film."
    assert len(out["news"]) == 4 and len(out["discourse"]) == 4
    assert [d["platform"] for d in out["discourse"]] == ["Reddit", "X", "X", "Reddit"]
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
