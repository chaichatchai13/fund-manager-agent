# ThetaFlow

ThetaFlow is a self-hosted trading system for the options "wheel" (selling puts and covered calls) on a Charles Schwab account. You set up the rules, and the scheduler then finds candidates, places orders, takes profit, rolls positions that go in the money and keeps the database in sync with Schwab. The built-in AI agent lets you check and manage everything by chat.

> ⚠️ ThetaFlow places **real orders** in your brokerage account. Use `MOCK_SCHWAB=true` while you develop and test. You are responsible for every trade it makes.

## Features

| Area | What it does |
|---|---|
| **Rules engine** | Sell-put and covered-call rules with filters for days to expiry (DTE), premium, strike, delta, IV and IV rank, plus position sizing |
| **Automation** | Scheduled scan → sell-to-open → profit target / stop-loss buy-to-close → roll positions that go in the money |
| **Reconciler** | Schwab is the source of truth. Positions that close, expire or get assigned are updated automatically |
| **Drop monitor** | Watches its own watchlist for intraday drops and creates sell-put rules for the hits (see below) |
| **AI agent** | Chat with tool use over your account, rules, positions, research and social intel. Uses Claude by default; Grok and OpenAI are optional |
| **Alerts** | Price alerts and web push notifications (PWA) |
| **Web app** | React PWA that can be installed on iPhone, behind a password login |

## Architecture

```
React + Vite (PWA)  ──/api, /ws──▶  FastAPI  ──▶  PostgreSQL
                                      │
                                      ├── APScheduler jobs (scan, profit, roll, reconcile, drop monitor)
                                      ├── Schwab API (schwab-py) + streaming quotes
                                      └── LLM provider (Claude default / Grok / OpenAI)
```

Production runs with Docker Compose: the backend, PostgreSQL, and Caddy for automatic HTTPS.

## Quick start (local)

Requirements: Python 3.12, Poetry, Node 20, Docker.

```bash
cp .env.example .env              # fill in secrets; set MOCK_SCHWAB=true to start safely
docker compose up -d db           # PostgreSQL
poetry install
poetry run alembic upgrade head
poetry run uvicorn main:app --reload --port 8000
```

In a second terminal:

```bash
cd frontend && npm install && npm run dev   # http://localhost:5173
```

Or run the whole stack in containers:

```bash
docker compose up --build
```

## Configuration

These are the most important `.env` keys. `.env.example` lists them all.

| Key | Purpose |
|---|---|
| `SCHWAB_APP_KEY`, `SCHWAB_APP_SECRET`, `SCHWAB_CALLBACK_URL` | Schwab developer app |
| `MOCK_SCHWAB` | `true` swaps in a mock client: canned option chains, and orders are logged instead of sent |
| `DB_HOST`, `DB_PORT`, `DB_NAME`, `DB_USER`, `DB_PASS` | PostgreSQL connection |
| `THETAFLOW_PASSWORD`, `SECRET_KEY` | Login and JWT signing. Also used to encrypt the stored Schwab token |
| `DEFAULT_AI_MODEL` | `claude` (default), `grok` or `gpt`. Can be changed live in Settings → AI Model |
| `ANTHROPIC_API_KEY` | Required for the default agent provider |
| `XAI_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY` | Optional extra providers (Gemini is used for social summaries only) |
| `VAPID_PUBLIC_KEY`, `VAPID_PRIVATE_KEY` | Web push notifications |
| `THETAFLOW_DOMAIN` | Domain that Caddy serves HTTPS on |

To connect Schwab, open **Settings → Reconnect** in the web app, or run `poetry run python setup_schwab_auth.py` the first time.

## Drop monitor

The drop monitor watches its own watchlist (Settings → Drop Monitor) during market hours. Each cycle (15 minutes by default):

1. It looks for symbols that are down at least `drop_pct` (5%) since the open.
2. It ranks the hits by implied volatility.
3. It picks the names whose estimated collateral for **one contract** fits your available cash.
4. It creates or updates a `Drop Monitor — SYMBOL` sell-put rule (10–15% out of the money, 2–4 weeks to expiry, **1 contract**, at most 1 open position).

Modes:

- **`paused`** (default): rules are created disabled. Turn one on to trade it.
- **`automatic`**: rules are created enabled and trade right away.

When a monitor rule is switched on, a separate fast-scan job scans **only that rule** until its order is placed, the rule is turned off, or one trading session (390 minutes) passes. Other rules keep their normal scan interval.

Settings → Drop Monitor has two interval boxes:

- **Drop check every (min)**: how often the watchlist is checked for drops. Default 15.
- **Fast scan every (min, 1–15)**: how often a rule that has been switched on is re-scanned until its order goes in. Default 1. A change applies straight away, even while a fast scan is running.

## Development

```bash
poetry run pytest tests/ -v                                  # backend tests
cd frontend && npx tsc --noEmit                              # frontend type check
poetry run alembic revision --autogenerate -m "description"  # new migration
```

`CLAUDE.md` holds the project conventions: database sessions, symbol formats, singletons, logging and migration rules.

## Deployment

The app runs on a GCP VM with Docker Compose under systemd. See `deploy/setup-vm.sh` and the Phase 5 section of `CLAUDE.md`.
