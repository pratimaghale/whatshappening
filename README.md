# What's Happening

A static website showing the **top 10 most-read articles on English Wikipedia today**, and why people are reading them.

For each article the page shows:

- the title, Wikipedia's short description and thumbnail, plus a link to the article
- a short summary of recent events that explain the interest
- **News**: a swipeable row of 4 news articles
- **Discourse**: a swipeable row of 4 embedded Reddit and X posts

## How it works

```
Wikimedia Feed API ──► scripts/build_data.py ──► site/data/latest.json ──► Cloudflare Pages (site/)
                              │
                              └── Claude (claude-haiku-5-5) + web search, one request per article
```

- **Rankings, descriptions and thumbnails** come from the Wikimedia featured feed
  (`api.wikimedia.org/feed/v1/wikipedia/en/featured/YYYY/MM/DD`). The feed for a given
  day ranks articles by page views on the previous full day.
- **Summaries and links** come from Claude with the web search tool. The script keeps
  only URLs that actually appeared in Claude's search results, so links are never
  invented. When nothing is found, the page offers Reddit / X / news search links instead.
- One article failing does not fail the run; if *every* article fails, the existing
  data is left untouched.
- A dated copy of each day's data is kept in `site/data/archive/`.

## Setup (Cloudflare Pages + GitHub Actions)

The site is static and hosted on Cloudflare Pages. A GitHub Actions workflow
(`.github/workflows/update.yml`) runs the research script once a day and commits
the new `site/data/latest.json`; Cloudflare Pages sees that commit and redeploys.

**1. Add the Anthropic API key to GitHub** (the script runs in GitHub Actions, so the
key lives there, not in Cloudflare):
Repository → Settings → Secrets and variables → Actions → New repository secret,
named `ANTHROPIC_API_KEY`.

**2. Connect the repository to Cloudflare Pages:**
Cloudflare dashboard → Workers & Pages → Create → Pages → Connect to Git, choose this
repository, then use these build settings:

| Setting | Value |
|---|---|
| Production branch | `main` |
| Framework preset | None |
| Build command | *(leave empty)* |
| Build output directory | `site` |

**3. Create the first day's data:** GitHub → Actions → **Update data** → Run workflow.
After that it runs daily at 05:41 UTC. Each run commits new data to `main`, which
triggers a Cloudflare Pages deployment.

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
