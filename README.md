# ThetaFlow

ThetaFlow is a self-hosted trading system for the options "wheel" (selling puts and covered calls) on a Charles Schwab account. You set up the rules, and the scheduler then finds candidates, places orders, takes profit, rolls positions that go in the money and keeps the database in sync with Schwab. The built-in AI agent lets you check and manage everything by chat.

> ⚠️ ThetaFlow places **real orders** in your brokerage account. Use `MOCK_SCHWAB=true` while you develop and test. You are responsible for every trade it makes.

## Features

| Area | What it does |
|---|---|
| **Rules engine** | Sell-put and covered-call rules with filters for days to expiry (DTE), premium, strike, delta, IV and IV rank, plus position sizing. New rules come only from the Put and Call Monitors: there is no "New Rule" button and the chat agent can't create rules. Existing rules can still be edited, switched off or deleted |
| **Automation** | Scheduled scan → sell-to-open → profit target / stop-loss buy-to-close → roll positions that go in the money |
| **Reconciler** | Schwab is the source of truth. Positions that close, expire or get assigned are updated automatically |
| **Monitors** | Put monitor sells puts when watchlist stocks drop; call monitor sells covered calls when stocks you own jump (see below) |
| **AI agent** | Chat with tool use over your account, rules, positions, research and social intel. Uses Claude by default; Grok and OpenAI are optional |
| **Alerts** | Price alerts and web push notifications (PWA) |
| **Web app** | React PWA that can be installed on iPhone, behind a password login |

## Architecture

```
React + Vite (PWA)  ──/api, /ws──▶  FastAPI  ──▶  PostgreSQL
                                      │
                                      ├── APScheduler jobs (scan, profit, roll, reconcile, drop & call monitors)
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

## Monitors (Rules tab)

Two monitors sit at the top of the **Rules** tab. Both turn a big intraday move into an ordinary trading rule, which shows up in the rules list below them with a **PUT MONITOR** or **CALL MONITOR** badge. Trades from monitor rules appear in Positions and are managed like any other trade: profit target, stop-loss and rolls.

Monitor rules are **one-shot**: one trigger places one order, then the rule switches itself off until the next trigger. Profit-taking and rolls keep working while the rule is off.

You can always manage monitor trades yourself, from Positions (**Close** or **Roll**) or directly in Schwab. Closing one by hand doesn't make the monitor reopen it straight away; it only trades again on a new trigger.

### Put monitor → sell puts on drops

Watches its own watchlist during market hours. Each cycle (15 minutes by default):

1. It looks for symbols that are down at least `drop_pct` (5%) since the open.
2. It ranks the hits by implied volatility.
3. It picks the names whose estimated collateral for **one contract** fits your available cash.
4. It creates or updates a `Put Monitor — SYMBOL` sell-put rule: strikes 10–15% below the price, 2–4 weeks to expiry, **1 contract**.

### Call monitor → covered calls

Watches **every holding with 100+ shares**. It's off by default; turn it on in its card.

1. **Trigger:** the price rises `jump_pct` (5%) above the day's open.
2. **Size:** it sells `allocation_pct` (50%) of the holding's 100-share lots, but never more than the lots that don't already have a call sold against them.
3. **Rule:** it creates or updates a `Call Monitor — SYMBOL` covered-call rule with strikes 10–15% above the price and 2–4 weeks to expiry.
4. **Ladder:** after a trigger, the stock has to rise another `jump_pct` from that price to trigger again. Each step gets a fresh strike and expiry. The ladder resets at the next day's open.

Example: 200 shares (2 lots) at 50%. The stock jumps 5% and 1 call is sold. It jumps another 5% and the second call is sold. Now both lots are covered, so further jumps are skipped.

### Exit settings (both monitors)

Each monitor card has an **Exit** section:

- **Profit target %** (default 75): buy back once the option has lost that much of its value. Example: sold for $2.00, so buy back at $0.50.
- **Stop-loss (× premium)** (default off): buy back at market if the option costs that multiple of the premium. Example: 2 means buy back at $4.00 on a $2.00 sale. Leave it blank to turn it off.
- **If in the money:** *let assign* (puts: buy the shares; calls: shares get called away) or *roll out*, with "roll when DTE ≤" and "roll to N weeks out".

The card is the source of truth. Saving it updates **all** of that monitor's rules, including the exit settings of trades that are already open. Editing a monitor rule directly gets overwritten the next time you save the card or the monitor triggers.

### Modes and intervals (both monitors)

- **`paused`** (default): rules are created switched off. Turn one on to trade it.
- **`automatic`**: rules are switched on and trade right away.
- **Check every (min)**: how often each monitor looks for moves. Default 15.
- **Fast scan every (min, 1–15)**, on the Put Monitor card, applies to both monitors: once a monitor rule is switched on, a separate job re-scans **only that rule** until its order is placed. If one trading session (390 minutes) passes without an order, the trigger expires and the rule switches off. Other rules keep their normal scan interval.

Covered-call safety: for **every** covered-call rule, the rules engine subtracts calls you've already sold, so it never sells more calls than your shares cover.

## Development

```bash
poetry run pytest tests/ -v                                  # backend tests
cd frontend && npx tsc --noEmit                              # frontend type check
poetry run alembic revision --autogenerate -m "description"  # new migration
```

`CLAUDE.md` holds the project conventions: database sessions, symbol formats, singletons, logging and migration rules.

## Deployment

The app runs on a GCP VM with Docker Compose under systemd. See `deploy/setup-vm.sh` and the Phase 5 section of `CLAUDE.md`.

## Landing page screenshots

The home page shows screenshots from `frontend/public/screenshots/` (`dashboard.png`, `positions.png`, `rules.png`, `agent-chat.png`, `social-intel.png`). They show real account data, so they're gitignored and never pushed. A missing image falls back to a text highlights panel.

They're built into the Docker image, so copy them to the server **before** building:

```bash
gcloud compute scp frontend/public/screenshots/*.png INSTANCE_NAME:/opt/thetaflow/frontend/public/screenshots/ --zone=ZONE
```

Then rebuild on the VM: `docker compose up -d --build`.
