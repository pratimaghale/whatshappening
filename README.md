# What's Happening

**Live site: https://whatshappening.wiki/**

A static website showing the **top 10 most-read articles on Wikipedia today**, and why people are reading them, for English (default), Spanish and French Wikipedia. A dropdown on the page switches between them.

For each article the page shows:

- the title, Wikipedia's short description and thumbnail, plus a link to the article
- a short summary of recent events that explain the interest: on phones the first sentence (the main reason) shows first and the rest expands on demand
- **News**: a swipeable row of 4 news articles

## How it works

```
Wikimedia Feed API ──► scripts/build_data.py ──► site/data/<lang>/latest.json ──► Cloudflare (serves site/)
                              │
                              └── Claude (claude-haiku-5-5) + web search, one request per article
```

- **Rankings, descriptions and thumbnails** come from the Wikimedia featured feed
  (`api.wikimedia.org/feed/v1/wikipedia/<lang>/featured/YYYY/MM/DD`). Wikimedia ranks
  articles by a full UTC day of page views, so a day's list only exists after that day
  ends in UTC (4–5 PM Pacific) and is processed. Each run asks for the newest list
  that can exist at that moment: at 4 AM and 1 PM Pacific that is yesterday's. If it
  isn't published yet, the run falls back to the day before and logs a warning; the
  next run picks up the newer list.
- **Summaries and links** come from Claude with the web search tool
  (`web_search_20260318`, which filters results in code before they reach the
  model, so fewer tokens are read). The script keeps only URLs that actually appeared
  in Claude's search results, so links are never invented. When nothing is found, the
  page offers a news search link instead. Reddit and X links are excluded.
- Dates use Pacific time (`America/Los_Angeles`), and articles are numbered 1–10 in order.
- One article failing does not fail the run; if *every* article fails, the existing
  data is left untouched.
- Articles that appeared in that language's list at any point in the past 7 days
  (today and the 6 days before, from `site/data/<lang>/archive/`) reuse their most
  recent summary and news; only new articles, and ones whose research failed, go to
  Claude. Rank, description and
  thumbnail always come from today's feed. `researched_on` records when an article's
  research was done.
- Each language is built separately into `site/data/<lang>/` (with a dated copy in
  `site/data/<lang>/archive/`); if one language fails, the others are still published.
- The archive keeps at most 7 days per language (today and the 6 days before); each
  run deletes older dated files, and the data commit removes them from the repo.
- Summaries are written in that Wikipedia's language, preferring news coverage in the
  same language.

## Setup (Cloudflare + GitHub Actions)

The site is static and hosted on Cloudflare (Workers static assets, configured by
`wrangler.jsonc`, which points Cloudflare at the `site/` folder). A GitHub Actions
workflow (`.github/workflows/update.yml`) runs the research script and commits the new
data under `site/data/`; Cloudflare sees that commit and redeploys. A small second
Worker (`cron/`) starts that workflow on schedule, because GitHub's own scheduler
skipped runs.

**1. Add the Anthropic API key to GitHub** (the script runs in GitHub Actions, so the
key lives there, not in Cloudflare):
Repository → Settings → Secrets and variables → Actions → New repository secret,
named `ANTHROPIC_API_KEY`.

**2. Connect the repository to Cloudflare:**
Cloudflare dashboard → Workers & Pages → Create → Import a repository, and choose this
repository. Use these settings:

| Setting | Value |
|---|---|
| Project name | `whatshappening` (must match `name` in `wrangler.jsonc`) |
| Production branch | `main` |
| Build command | *(leave empty)* |
| Deploy command | `npx wrangler deploy` |

**3. Set up the schedule (Cloudflare cron Worker in `cron/`):**

- Create a GitHub fine-grained personal access token: Settings → Developer settings →
  Personal access tokens → Fine-grained tokens. Repository access: only
  `whatshappening`. Permissions: **Actions: Read and write**. Note its expiry date.
- In Cloudflare: Workers & Pages → Create → Import a repository, choose this
  repository again, and set:

  | Setting | Value |
  |---|---|
  | Project name | `whatshappening-cron` (must match `name` in `cron/wrangler.jsonc`) |
  | Root directory | `cron` |
  | Build command | *(leave empty)* |
  | Deploy command | `npx wrangler deploy` |

- After the first deploy: Worker → Settings → Variables and Secrets → add a secret
  named `GITHUB_TOKEN` with the token from above.

The Worker fires at 11:07, 12:07, 20:07 and 21:07 UTC and starts the workflow only at
the firing that is **4 AM** or **1 PM Pacific** (it handles daylight saving). This is
the only schedule: the workflow has no GitHub `schedule`, because GitHub's scheduler
skipped runs.

Both runs do a full build, but research is never repeated: an article researched
in the past 7 days reuses that research, so the 1 PM run normally makes no
Claude calls at all. It only calls Claude for an article that isn't researched yet,
for example one whose research failed at 4 AM. **Run workflow** in GitHub
(Actions → Update data) starts a run by hand, with the same reuse.

**4. Create the first day's data:** GitHub → Actions → **Update data** → Run workflow.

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

The tests run offline with a fake feed and a fake Claude client. The cron Worker has
its own tests:

```bash
node --test cron/index.test.mjs
```

## Cost

Only articles not researched in the past 7 days go to Claude, usually a handful per
language per day. Each one is a single request (plus at most one follow-up when it
found fewer than 4 news links), with these limits in `scripts/build_data.py`:

- `MAX_SEARCHES = 4` web searches per request ($10 per 1,000 searches, the largest cost).
- `PROMPT_TOKEN_LIMIT = 100_000`: Haiku bills prompts over 100K input tokens at a
  higher rate, so the script skips the follow-up (or stops resuming a paused turn)
  when the next request could pass it, and logs a warning if one ever does.
- Prompt caching (`cache_control`) caches the fixed system prompt across articles and
  the conversation between a request and its follow-up.
- The run log prints token, cache and search usage per article and per run.

`MODEL` and `output_config.effort` trade depth for cost.
