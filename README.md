# AI Cost Guard

A pip-installable Python proxy that sits between your app and LLM APIs (OpenAI / Anthropic). It estimates token cost **before** forwarding, enforces daily/monthly budgets, tracks spend in SQLite, and sends webhook alerts.

## Architecture

![AI Cost Guard end-to-end architecture](docs/architecture.png)

**Flow:** Client → Proxy (token estimate) → Budget Engine (limit check) → Provider → Spend Tracker (record actual cost) → Alert Manager → Client

## Quickstart

### Install

```bash
pip install cost-guard-ai
```

Or from source:

```bash
git clone https://github.com/Wazir753/AI-Cost-Guard.git
cd AI-Cost-Guard
pip install -e ".[dev]"
```

### Configure

Copy the example env file and add your keys:

```bash
cp .env.example .env
```

```env
OPENAI_API_KEY=sk-...
ANTHROPIC_API_KEY=sk-ant-...
ALERT_WEBHOOK_URL=https://hooks.example.com/your-webhook   # optional
```

### Start the proxy

```bash
cost-guard start
```

The server runs at `http://localhost:8000`. Point your app at this URL instead of `api.openai.com`:

```python
# OpenAI SDK example
client = OpenAI(base_url="http://localhost:8000/v1", api_key="your-key")
```

```bash
# curl example
curl -X POST http://localhost:8000/v1/messages \
  -H "Content-Type: application/json" \
  -H "X-Project-Name: myapp" \
  -H "Authorization: Bearer $OPENAI_API_KEY" \
  -d '{"model":"gpt-4o","messages":[{"role":"user","content":"Hello!"}]}'
```

Open `http://localhost:8000/` for the live spend dashboard.

## CLI commands

```bash
# Start server (default port 8000, db ./cost_guard.db)
cost-guard start
cost-guard start --port 9000 --db ./data/cost_guard.db

# Create a project with spending limits
cost-guard project create --name "myapp" --daily 5.00 --monthly 50.00

# List projects and current spend
cost-guard project list

# Today's summary across all projects
cost-guard status
```

## Features

| Phase | Feature |
|-------|---------|
| 1 | Token estimation + proxy forwarding |
| 2 | Budget engine + SQLite spend tracking |
| 3 | Dashboard API + webhook/email alerts |
| 4 | Pip package + Typer CLI |

- **POST `/v1/messages`** — drop-in proxy for OpenAI / Anthropic request formats
- **Budget enforcement** — HTTP 429 when daily or monthly limit would be exceeded
- **Spend tracking** — records actual token counts and cost per request
- **Dashboard** — `/dashboard/*` API + HTML UI at `/`
- **Alerts** — webhook + email at 50%, 80%, 100% of daily limit (once per day each)

## Project structure

```
cost_guard/
  cli.py             # Typer CLI (cost-guard command)
  config.py          # env / YAML configuration
  projects.py        # project CRUD helpers
  dashboard/         # dashboard API + alerts
  engine/            # budget engine + spend tracker
  proxy/             # FastAPI proxy server
  static/            # HTML dashboard
tests/
  test_estimator.py
  test_budget.py
  test_alerts.py
  test_e2e.py
.env.example
config.yaml
pyproject.toml
```

## Configuration

| Variable | Default | Description |
|----------|---------|-------------|
| `OPENAI_API_KEY` | — | Default OpenAI key for proxied requests |
| `ANTHROPIC_API_KEY` | — | Default Anthropic key for proxied requests |
| `COST_GUARD_DB_PATH` | `./cost_guard.db` | SQLite database file |
| `COST_GUARD_CONFIG` | `config.yaml` | Optional YAML config path |
| `COST_GUARD_DEFAULT_PROJECT` | `default` | Default project name |
| `ALERT_WEBHOOK_URL` | — | Webhook URL for threshold alerts |
| `ALERT_EMAIL` | — | Email recipient for alerts |
| `SMTP_HOST` | — | SMTP server (required for email alerts) |
| `SMTP_PORT` | `587` | SMTP port |
| `SMTP_USER` | — | SMTP username |
| `SMTP_PASSWORD` | — | SMTP password |

See `.env.example` for the full list.

## API reference

### Proxy

```bash
POST /v1/messages          # LLM proxy endpoint
GET  /health               # Health check
GET  /                       # HTML dashboard
```

### Dashboard

```bash
GET /dashboard/summary?project=myapp
GET /dashboard/history?project=myapp&days=7
GET /dashboard/projects
GET /dashboard/recent?project=myapp&limit=20
```

### Budget exceeded (HTTP 429)

```json
{
  "error": "budget_exceeded",
  "project": "myapp",
  "daily_spend": 4.95,
  "limit": 5.0
}
```

## Running tests

```bash
pip install -e ".[dev]"
pytest tests/ -v
```

## Tech stack

- Python 3.10+
- FastAPI · uvicorn · httpx · tiktoken
- SQLAlchemy · SQLite
- Typer · python-dotenv
