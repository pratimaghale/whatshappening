# What's Happening

A static website showing the **top 10 most-read articles on English Wikipedia today**, and why people are reading them.

For each article the page shows:

- the title, extract and thumbnail, plus a link to the article
- a short summary of recent events that explain the interest
- **News**: links to news coverage
- **Discourse**: links to Reddit threads and X posts about the topic

## How it works

```
Wikimedia Feed API ──► scripts/build_data.py ──► site/data/latest.json ──► site/ (static HTML/JS)
                              │
                              └── Claude (claude-haiku-5-5) + web search, one request per article
```

- **Rankings, extracts and thumbnails** come from the Wikimedia featured feed
  (`api.wikimedia.org/feed/v1/wikipedia/en/featured/YYYY/MM/DD`). The feed for a given
  day ranks articles by page views on the previous full day, so the page shows both dates.
- **Summaries and links** come from Claude with the web search tool. The script keeps
  only URLs that actually appeared in Claude's search results, so links are never
  invented. When nothing is found, the page offers Reddit / X / news search links instead.
- One article failing does not fail the run; if *every* article fails, the existing
  data is left untouched.
- A dated copy of each day's data is kept in `site/data/archive/`.

## Setup (GitHub Pages)

1. Add a repository secret `ANTHROPIC_API_KEY` (Settings → Secrets and variables → Actions).
2. Enable Pages with source **GitHub Actions** (Settings → Pages).
3. Run the **Update and deploy** workflow once from the Actions tab. After that it runs
   daily at 05:41 UTC, commits the new data, and redeploys.

## Running locally

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...
python scripts/build_data.py            # or --date YYYY-MM-DD
python -m http.server -d site 8000      # open http://localhost:8000
```

## Tests

```bash
pip install pytest
python -m pytest tests
```

The tests run offline with a fake feed and a fake Claude client.

## Cost

Each daily run makes 10 Claude requests with up to 8 web searches each. Tune
`MODEL`, `output_config.effort` and `max_uses` in `scripts/build_data.py` to trade
depth for cost.
