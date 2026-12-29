# Precedent

Precedent tracks a sales deal from the first conversation to the next decision. The React dashboard shows the deal stage, stakeholders and interaction history. The FastAPI backend uses that history to flag risks and suggest a next step.

## Try the sample deal

After setup, open **Nexora Enterprise Platform Deal**. Its timeline includes five interactions with four stakeholders. Review the risks and recommended actions, then log another interaction and compare the analysis.

The [competitor profiles](backend/app/intelligence/competitor_service.py) and [market events](backend/app/intelligence/market_events_service.py) come from sample data stored in the repository. The [deal intelligence aggregator](backend/app/intelligence/deal_intelligence.py) combines them into a 0–100 `intelligence_score` external pressure brief served by [the intelligence route](backend/app/routes/intelligence.py) and resolved in [DealPage](frontend/src/pages/DealPage.jsx) via [intelligence helpers](frontend/src/utils/intelligence.js). The [risk analyst](backend/app/agents/risk_analyst.py) and [next-action agent](backend/app/agents/next_best_action.py) apply rules to deal information and return prioritized `merged_recommendations`. No live market feed or model key is required for the demo.

## Run locally

Use Python 3.12, Node.js 22.12 or newer, and npm. Extract the ZIP and open the folder containing this README.

### 1. Start the API

**Windows PowerShell** — run from the project root. These commands use the virtual environment directly.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt
.\.venv\Scripts\python.exe -m backend.app.seed
.\.venv\Scripts\python.exe -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

**macOS or Linux (Bash)**

```bash
python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install -r backend/requirements.txt
python -m backend.app.seed
python -m uvicorn backend.app.main:app --host 127.0.0.1 --port 8000 --reload
```

The [seed script](backend/app/seed.py) creates the tables and skips the sample deal if Nexora Technologies already exists. Skip the seed command for an empty database. Check the [health endpoint](http://127.0.0.1:8000/health) or browse the [API documentation](http://127.0.0.1:8000/docs).

### 2. Start the dashboard

Open a second terminal at the project root. On Windows PowerShell use the following commands.

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev
```

On macOS or Linux use Bash.

```bash
cd frontend
npm ci
npm run dev
```

Open [localhost:5173](http://localhost:5173). The [frontend client](frontend/src/api.js) connects to `http://127.0.0.1:8000` by default. Set `VITE_API_URL` in `frontend/.env.local` before starting Vite if the API runs elsewhere.

For a production preview, run `npm run build` and `npm run preview` in the frontend folder (use `npm.cmd` in PowerShell). Open http://localhost:4173. Vite reports an occupied port immediately. To choose another dev port, for example 5174, set `FRONTEND_URL=http://localhost:5174` in the root `.env`, restart the API, and run `npm run dev -- --port 5174`.

## Where the data lives

[SQLAlchemy models](backend/app/models/db_models.py) store customers, deals, stakeholders and interactions in SQLite. Set `DATABASE_URL` before seeding and starting the API to use another SQLite file.

The optional [Hindsight integration](memory/hindsight_client.py) can send interaction data to an external service. Use sample data for the demo. To enable the integration, install `hindsight-client` and configure `HINDSIGHT_API_KEY`, `HINDSIGHT_BANK_ID` and, if needed, `HINDSIGHT_BASE_URL` in a private root `.env` file. The [interaction route](backend/app/routes/interactions.py) logs a warning if the memory service is unavailable.

## API guide

| Task | Routes |
| --- | --- |
| List or create deals | `GET /deals` · `POST /deal` |
| Read or update a deal | `GET /deal/{deal_id}` · `PATCH /deal/{deal_id}` |
| Add an interaction or view history | `POST /interaction` · `GET /timeline/{deal_id}` |
| Filter sample market events | `GET /intelligence/market-events?stage=Negotiation&industry=SaaS&min_impact=5` |
| Get a deal brief (including `intelligence_score`) | `GET /intelligence/brief/{deal_id}` |
| List agents or run an analysis (`merged_recommendations`) | `GET /agents/agents` · `POST /agents/analyze` |

For analysis, send interactions newest first as returned by the timeline. If every interaction has an `occurred_at` timestamp, the API orders them by time and treats timestamps without an offset as UTC. Only the latest outcome can trigger a failed-strategy follow-up. Won deals get onboarding guidance and lost deals get a retrospective. Both retain their risk history.

Interaction times are converted to UTC before storage and returned in UTC. Existing SQLite rows without offsets are read as UTC. Any offsets lost on older writes cannot be recovered from those rows alone.

When interactions have the same timestamp, both the timeline and analysis use the higher interaction ID first. The deal page applies only the latest requested brief. Cards and detail pages show dollar amounts with up to two decimal places.

Creating a deal can fill in a missing customer industry. A different industry on an existing profile returns HTTP 409 before the deal is created. Leave the field blank to reuse the existing industry.

Agent analysis and intelligence briefs use the same stage and risk labels as deals. Use the exact stage name (for example, `Closed Won` or `Closed Lost`) and `LOW`, `MEDIUM` or `HIGH` for risk. Invalid labels and overflowing deal values return HTTP 422.

Deal IDs and stakeholder IDs used for stored interactions must be positive integers up to 9223372036854775807. Invalid IDs, including JSON booleans and out-of-range values, return HTTP 422.

Stored interactions and direct analysis accept the same labels. Use `call`, `meeting`, `email` or `note` for type, `positive`, `neutral` or `negative` for sentiment, and `worked`, `failed` or `neutral` for an optional outcome.

Deal values must be finite and nonnegative. The form accepts cents. JSON booleans are rejected for deal amounts and scores. Clearing the optional score uses the default of 50. A score of 0 is preserved. Edits made while a deal is saving stay in the form. Once an interaction is saved, **Retry refresh** only reloads the deal and its timeline. It never submits the interaction again.

Each sample event lists the stages where it applies. For example, a funding announcement helps with prospecting, while budget delays matter in negotiation. The same filter applies to event searches, deal briefs and analysis. Stage names ignore case and extra spaces. Omit `stage` to include all stages. An unknown stage returns no events.

## Development checks

With the backend environment active, run all three backend test suites ([test_deals.py](tests/test_deals.py), [test_phase34.py](tests/test_phase34.py), and [test_memory.py](tests/test_memory.py)) offline from the repository root. The memory tests mock the optional Hindsight client and do not require `hindsight-client` to be installed.

```bash
python -m pip install pytest
python -m pytest -q tests/test_deals.py tests/test_phase34.py tests/test_memory.py
```

The frontend unit tests cover [deal lists](frontend/src/utils/deals.test.js) and [intelligence](frontend/src/utils/intelligence.test.js). Start in the repository root.

```bash
cd frontend
npm ci
npm test
npm run lint
npm run build
```

`npm test` also runs without installing dependencies.

After a default build, the optional [Chromium check](tests/browser_deals.py) verifies that a late list response keeps a new deal visible and that repeated page retries recover the intelligence brief. It serves the built files and simulates the API inside the test. From the repository root, run the following in a development environment.

```bash
python -m pip install playwright
python -m playwright install chromium
python tests/browser_deals.py
```

This repository is a fork of [Pranav-173/Precedent](https://github.com/Pranav-173/Precedent).
