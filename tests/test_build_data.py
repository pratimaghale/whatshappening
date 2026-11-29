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
    ]}
    items = [
        {"url": "https://bbc.com/news/1", "title": "BBC", "source": "BBC"},
        {"url": "https://made-up.example/news", "title": "Invented"},
        {"url": "https://www.reddit.com/r/news/comments/abc/x", "title": "Thread"},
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


def test_research_parses_response_and_resumes_pause_turn():
    search = _ns(type="web_search_tool_result", content=[
        _ns(type="web_search_result", url="https://apnews.com/article/foo"),
        _ns(type="web_search_result", url="https://www.reddit.com/r/movies/comments/1/foo/"),
    ])
    paused = _ns(stop_reason="pause_turn", stop_details=None, content=[search])
    answer = json.dumps({
        "summary": "Foo released a film.",
        "news": [{"url": "https://apnews.com/article/foo", "title": "Foo film", "source": "AP"},
                 {"url": "https://invented.example/x", "title": "fake"}],
        "discourse": [{"url": "https://www.reddit.com/r/movies/comments/1/foo/", "title": "Foo thread"}],
    })
    done = _ns(stop_reason="end_turn", stop_details=None, content=[_ns(type="text", text=answer)])
    calls = []
    responses = iter([paused, done])

    def stream(**kw):
        calls.append(kw)
        return _FakeStream(next(responses))

    client = _ns(beta=_ns(messages=_ns(stream=stream)))
    article = {"title": "Foo", "description": "", "extract": "x", "views": 5, "rank": 1}
    out = bd.research(client, article, "2026-11-28")
    assert out["summary"] == "Foo released a film."
    assert [n["source"] for n in out["news"]] == ["AP"]
    assert out["discourse"][0]["platform"] == "Reddit"
    assert len(calls) == 2 and calls[1]["messages"][1]["role"] == "assistant"
    assert calls[0]["model"] == "claude-opus-5-5" and calls[0]["fallbacks"] == "default"
