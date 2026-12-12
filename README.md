# Local Briefing

[![tests](https://github.com/slavavaisman/local-briefing/actions/workflows/tests.yml/badge.svg)](https://github.com/slavavaisman/local-briefing/actions/workflows/tests.yml)

A small local-first web app that remembers your city, fetches the day's local
news, groups duplicate stories, ranks them by importance, and turns them into a
short daily briefing.

Built for Brisbane out of the box, but any city or suburb works. Everything
runs on your computer — no account, no cloud database, no tracking.

![Local Briefing home page](docs/screenshot.png)

## What it does

- **Remembers your location.** Search for a place once; it is stored locally.
- **Fetches local news daily.** Google News RSS (scoped to your city), Bing News
  RSS for extra coverage and snippets, plus direct feeds such as ABC News and
  local mastheads where available.
- **Merges duplicate stories.** Fuzzy headline matching clusters the same event
  reported by several outlets and shows "3 sources" on that story.
- **Ranks what matters.** Recency, number of outlets covering a story, and
  category (weather warnings, politics, transport, health…) push important
  news up; sport, celebrity news, competitions and press releases sink.
- **Summarises without AI.** Each story gets a one–two sentence extract built
  from the best published description. The summariser is pluggable, so an LLM
  can be added later without changing the rest of the app.
- **Refreshes itself.** A digest is rebuilt at a set hour each day, and also
  when you open the app if the digest is stale.
- **Shows its sources.** Every headline links to the publisher, and each story
  has expandable "Related coverage" links. The Settings page reports which
  feeds worked or failed on the last run.

## Requirements

- Python 3.11 or newer (tested on 3.15)
- An internet connection
- Linux, macOS, or Windows
- Git is recommended, but a ZIP download works too

No API keys are needed. On Debian or Ubuntu, install the venv package once:

```bash
sudo apt install python3-venv
```

## Install from GitHub

Local Briefing runs a small web server on your computer. It is not a static
site, so GitHub Pages cannot host it.

### macOS and Linux

```bash
git clone https://github.com/slavavaisman/local-briefing.git
cd local-briefing
./setup.sh
```

`setup.sh` checks your Python version, creates `.venv`, installs the
dependencies, and starts the app.

### Windows

```powershell
git clone https://github.com/slavavaisman/local-briefing.git
cd local-briefing
.\run.ps1
```

`run.ps1` does the same bootstrap on first run. Either launcher serves the app
at **http://127.0.0.1:8000**. If PowerShell blocks the script, allow it for one
run:

```powershell
powershell -ExecutionPolicy Bypass -File .\run.ps1
```

### Without Git

On GitHub, choose **Code → Download ZIP**, extract the folder, and open a
terminal in it. Then run `bash setup.sh` on macOS/Linux or `.\run.ps1` on
Windows.

If `./setup.sh` or `./run.sh` says "permission denied" after a ZIP download,
invoke it through bash instead:

```bash
bash setup.sh
```

### First launch

The app asks for a location. Type a city (for example `Brisbane, Australia`),
choose a suggestion, and press **Save location**. The first digest takes a few
seconds to build.

### Later launches

```bash
cd local-briefing
./run.sh        # macOS / Linux
```

```powershell
cd local-briefing
.\run.ps1       # Windows
```

The helper scripts only start the app. `run.sh` assumes the environment is
already set up; run `./setup.sh` again if dependencies change or `.venv` is
missing. `run.ps1` reinstalls automatically when `requirements.txt` changes.

### Updating

```bash
cd local-briefing
git pull
./setup.sh
```

On Windows, run `git pull` and then `.\run.ps1`. Your location, settings, and
digest history live in `data/` and are not touched by updates.

### Manual setup

If you prefer not to use the helper scripts, create the environment yourself.

macOS and Linux:

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
./run.sh
```

Windows:

```powershell
py -3 -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

## Using the app

| Page | What it does |
| --- | --- |
| **Today** (`/`) | Today's briefing: a lead story, top stories, then sections by category. "Refresh now" rebuilds it. |
| **Setup** (`/setup`) | Changes the saved location. Changing location clears the old digest so cities never mix. |
| **Settings** (`/settings`) | Sets the daily refresh hour, shows per-source status, refreshes on demand, or clears digest history. |

A background refresh runs at the configured hour while the server is running.
If the app was closed at that time, opening it later triggers a refresh
automatically. A manual refresh is always available.

The server must be running while you use the app; closing the terminal stops it.
Your location and history live in `data/news.db`, so they survive restarts.

## Changing the port or host

```bash
./run.sh 9000                  # http://127.0.0.1:9000
./run.sh --port 9000           # same thing
./run.sh --host 0.0.0.0        # reachable from another device on your Wi-Fi
APP_PORT=9000 ./run.sh         # one-off via environment variable
```

```powershell
.\run.ps1 -Port 9000
.\run.ps1 -BindAddress 0.0.0.0
```

For a permanent port, copy `.env.example` to `.env` and edit `APP_PORT`. Both
launchers read `APP_HOST` and `APP_PORT` from `.env`.
If the port is already in use, the launcher exits with a clear message and a
suggested alternative instead of a stack trace.

To open the app from your phone, bind to `0.0.0.0` and use
`http://<your-computer-ip>:8000`. Only do this on a network you trust: the app
has no login screen.

## Configuration

Copy `.env.example` to `.env` and adjust any value. Everything is optional.

| Variable | Default | Purpose |
| --- | --- | --- |
| `APP_HOST` | `127.0.0.1` | Interface to bind. Use `0.0.0.0` for LAN access. |
| `APP_PORT` | `8000` | Web server port. |
| `APP_TIMEZONE` | `Australia/Brisbane` | Timezone for "today", displayed times, and the refresh schedule. Set this if you track a city in another timezone. |
| `REFRESH_HOUR` | `7` | Hour (0–23) of the daily refresh. Can also be changed in Settings. |
| `DIGEST_STALE_HOURS` | `6` | Age after which opening the app triggers a refresh. |
| `MAX_STORIES` | `12` | Maximum stories in a digest. |
| `ARTICLE_LOOKBACK_DAYS` | `3` | Ignore articles older than this when fetching. |
| `DATA_DIR` / `DB_PATH` | `data/` and `data/news.db` | Where the SQLite database lives. |

Future AI keys (`OPENAI_API_KEY`, `GEMINI_API_KEY`) are reserved but not used
yet.

## How it works

```
app/
  main.py        FastAPI pages and JSON endpoints
  config.py      environment-driven settings
  db.py          SQLite schema and queries
  location.py    Nominatim place search (no API key)
  sources.py     RSS feeds, fetching, normalisation, dedupe
  ranking.py     category detection, story clustering, importance score
  summarize.py   extractive summaries (+ the plug-in point for an LLM)
  service.py     fetch -> cluster -> rank -> summarise -> store
  refresh.py     background refresh state (one at a time)
  scheduler.py   daily refresh with APScheduler
  templates/     Jinja pages
  static/        CSS, JS, bundled fonts, favicon
tests/
  test_logic.py  ranking/summarising tests, no network required
setup.sh         first-run bootstrap for macOS / Linux
run.sh           macOS / Linux launcher
run.ps1          Windows bootstrap and launcher
```

**Fetch.** The primary feed is Google News RSS for `"<city>" <state>`. Bing
News RSS adds publisher descriptions and a few extra local stories. ABC News
and city-specific mastheads (when known) are filtered to articles that mention
the city or state. A feed that is blocked or down is recorded on the Settings
page and never stops the others.

**Cluster.** Headlines are lowercased, stripped of punctuation and stop words,
and trimmed of the city name so that the city itself does not make unrelated
stories look similar. Near-identical headlines (or strong token overlap) become
one story; source names are merged.

**Rank.** `importance = base + category weight + recency + source count +
city mention − press-release/fluff penalties`. Weather warnings, council and
state politics, transport, health and housing rank highest; sport and
entertainment only make the cut when several outlets cover them.

**Summarise.** The longest clean one–two sentence description among the
clustered articles becomes the story summary. Descriptions containing
boilerplate ("Subscribe", "Please be advised", "Read more") are discarded.
Google News RSS descriptions are lists of related links, so they are not used
as summaries; stories that only have a headline still appear, just without a
summary.

**Store.** One digest row per day, stories linked to that date, and raw
articles kept for two weeks for de-duplication. Digests are kept for 30 days
and older data is pruned automatically.

## Tests

```bash
.venv/bin/python -m unittest discover -s tests -v
```

On Windows use `.venv\Scripts\python.exe -m unittest discover -s tests -v`.
The tests cover classification, duplicate merging, low-value filtering, and
summary cleaning. They do not touch the network.

## Troubleshooting

**"No .venv found"** — run `./setup.sh` once (or `.\run.ps1` on Windows) to
create the environment and install dependencies.

**"permission denied"** — after a ZIP download the scripts may not be
executable. Run `chmod +x setup.sh run.sh` or `bash setup.sh`.

**PowerShell blocks `run.ps1`** — allow it for the current session, then run
it again:

```powershell
Set-ExecutionPolicy -Scope Process Bypass
.\run.ps1
```

**"needs Python 3.11 or newer"** — install a newer Python. If it is available
under another name, run `PYTHON=python3.12 ./setup.sh`. On Windows, install
from [python.org](https://www.python.org/downloads/) with "Add python.exe to
PATH" enabled.

**"Port 8000 is not available"** — another process is using it. Run
`./run.sh 8001` (or `.\run.ps1 -Port 8001`), or set `APP_PORT` in `.env`.

**"git is not recognized"** — either install Git or use the ZIP download
route above; Git is not required to run the app.

**"All news sources failed"** — check your connection. Some networks block
Google/Bing; the Settings page shows the exact error per source. The previous
digest is preserved rather than replaced with an empty one.

**A source shows 0 stories** — that feed was reachable but had no articles
matching your city. Normal for national feeds on quiet days.

**Times look wrong** — set `APP_TIMEZONE` in `.env` to your city's timezone and
restart.

**Start over** — Settings → "Clear digest history", or delete `data/news.db`
and restart.

**My city's feeds are missing** — the app works anywhere via Google News and
Bing News. To add a local masthead, append it to `CITY_FEEDS` in
`app/sources.py`.

## Privacy and limits

- Location and news history never leave your machine. Requests go only to the
  news feeds and the OpenStreetMap geocoder.
- Fonts (Bricolage Grotesque and Newsreader, both OFL-licensed) are bundled in
  `app/static/fonts/`, so the page makes no font-CDN requests.
- The app reads RSS feeds; it links to publishers rather than copying articles.
- Summaries are extractive, not generative: they reuse the publisher's own
  description sentences. Expect headline + lead-sentence quality, not a
  written brief.
- There is no login. Keep it bound to `127.0.0.1` unless you understand the
  risk of exposing it on your network.
- Nominatim's public geocoder is used politely (cached, debounced). Heavy use
  should use your own instance.

## Roadmap

- Optional LLM summariser behind the existing summariser interface (keys are
  already reserved in `.env.example`).
- More direct local feeds and a Settings UI for toggling sources.
- Email or desktop notifications for the morning digest.
- A digest archive page (older digests are already stored for 30 days).

## License

Released under the [MIT License](LICENSE).

The software is provided **"as is", without warranty of any kind**, express or
implied, including but not limited to the warranties of merchantability,
fitness for a particular purpose, and non-infringement. In no event shall the
author be liable for any claim, damages, or other liability arising from the
use of the software. You may use, modify, and redistribute it, provided the
copyright notice and permission notice are kept.

News articles, headlines, and summaries remain the property of their original
publishers. The app links to and quotes short descriptions from their RSS
feeds; it does not claim ownership of that content.
