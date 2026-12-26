# Twiggy Genie — AI Food Ordering + Twiggy TrustLayer

Twiggy Genie is an assessment/demo food-ordering application with a multi-page website, a natural-language Genie assistant, a FastAPI commerce backend, an authenticated Streamable HTTP MCP server, and backend-enforced TrustLayer guardrails.

> **Demo limitation:** restaurants, availability, delivery ETA, order acceptance, preparation and delivery are simulated from the supplied dataset. This project does not process payments, connect to live restaurant POS systems, dispatch real delivery partners, or provide live GPS tracking.

## 1. Features and assessment coverage

| Requirement | Implementation in this repository | Verification |
|---|---|---|
| M1 Auth/profile | Register, login, logout; profile stores name, address, city, diet, allergens and budget; user-scoped carts and orders | `python smoke.py`; register two users and verify isolation |
| M2 Commerce API | Restaurant/dish search, cuisine/veg/price/rating/ETA filters, menus, cart, simulated order status and closed-restaurant checks | manual API checks plus `python smoke.py` and `python eval/run.py`; verify the restaurant filters and ETA with the final deployed configuration |
| M3 MCP | Exactly eight typed MCP tools, Streamable HTTP at `/mcp`, bearer-token user authentication, preview-issued expiring single-use confirmation | `python smoke.py` |
| M4 Genie | Multi-turn natural-language ordering, recommendation references, quantity changes, cart preview, explicit confirmation | `python eval/run.py` and manual chat scenarios |
| M5 Guardrails | Allergy/diet checks, restaurant-open checks, cart revalidation, high-value second confirmation, untrusted restaurant description is not used as instructions | `python smoke.py` and `python eval/run.py` |
| M6 Evals | 40 sample intents and a report with task success, violations, tool calls, latency and estimated model cost | `python eval/run.py` |

### Website pages

- **Genie AI** — first/default navigation item; conversational ordering.
- **Home** — food discovery and category entry points.
- **Restaurants** — restaurant discovery and filters.
- **Search Food** — dish search and add actions.
- **Cart** — shared cart, quantities, removal, totals and checkout preview.
- **My Orders** — order history, simulated status and eligible cancellation.
- **Profile** — address, city, diet, allergens and budget.
- **TrustLayer** — policy decisions and safety ledger; internal tool traces are not printed as chat messages.

Food images are bundled under `backend/static/food/`; the application does not need a third-party image host for those bundled images.

## 2. Local setup (Windows / VS Code)

Open the inner `twiggy-genie` directory in VS Code — the directory containing `requirements.txt`.

```powershell
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
pip install -r requirements.txt
```

Copy `.env.example` to `.env` if you need custom settings. For local development the default is SQLite. Then start the server from the project root:

```powershell
python -m uvicorn backend.server:app --reload --host 127.0.0.1 --port 8765
```

Open `http://127.0.0.1:8765` and register an account. Keep the server terminal running.

### Test login / demo account

No shared username/password is hard-coded or shipped. Create a test account using **Sign up** in the app with an email you control and a password of at least eight characters. For user-isolation testing, register a second account in a private/incognito browser session. Do not publish real personal credentials in this repository or README.

## 3. Environment variables

| Variable | Required | Description |
|---|---|---|
| `DATABASE_URL` | Yes for hosted deployment; optional locally | SQLAlchemy database URL. Local default: `sqlite:///twiggy.db`. Hosted deployment should use persistent PostgreSQL, e.g. Neon. |
| `SIM_STEP_SECONDS` | No | Seconds per simulated order lifecycle step; default `60`. |
| `LLM_BASE_URL` | No | OpenAI-compatible chat-completions base URL. Leave blank for deterministic rules mode. |
| `LLM_API_KEY` | No | Secret API key for the optional LLM provider. Never commit it. |
| `LLM_MODEL` | No | Model identifier for the optional provider. |

For Vercel, set `DATABASE_URL` in **Project → Settings → Environment Variables** to a PostgreSQL connection string. SQLite on Vercel's ephemeral filesystem is not persistent and is not suitable for production user accounts/orders. Redeploy after changing environment variables. Keep database credentials private.

## 4. Tests and evaluation

With the server running, open a second terminal, activate `.venv`, and run:

```powershell
python smoke.py
python eval/run.py
```

`smoke.py` uses an MCP client to verify that the server exposes eight tools and enforces authentication and confirmation safety. `eval/run.py` submits all 40 sample intents to `/api/chat` and rewrites `eval/results.txt` with the current run's metrics. The supplied results file is a prior development snapshot, not a guarantee of the result on another machine or deployment. Re-run both commands before submission and report the actual output.

For MCP client testing, use the Streamable HTTP endpoint `http://127.0.0.1:8765/mcp` and an `Authorization: Bearer <token>` header. The `/api/eval/token` endpoint creates a scoped evaluation token from a profile; it is intended for evaluation/client setup, not as a substitute for the website's account login.

## 5. API endpoints (names and paths)

### Website / REST API

| Method | Path | Purpose |
|---|---|---|
| `GET` | `/` | Serve the web application |
| `POST` | `/api/auth/register` | Create account and issue bearer token |
| `POST` | `/api/auth/login` | Authenticate and issue bearer token |
| `POST` | `/api/auth/logout` | Invalidate current bearer token |
| `GET` | `/api/profile` | Read current user's profile |
| `PUT` | `/api/profile` | Update current user's profile |
| `GET` | `/api/catalog/restaurants` | Search/filter restaurants |
| `GET` | `/api/catalog/dishes` | Search/filter dishes |
| `GET` | `/api/orders` | List current user's orders |
| `POST` | `/api/commerce/{name}` | Invoke an allow-listed commerce operation |
| `GET` | `/api/trust` | Read profile, cart and recent safety ledger decisions |
| `POST` | `/api/chat` | Send a Genie conversation turn |
| `POST` | `/api/eval/token` | Create an evaluation bearer token |
| `POST` | `/mcp` | MCP Streamable HTTP transport (authenticated) |

### Exactly eight MCP tools

1. `search_restaurants`
2. `get_menu`
3. `add_to_cart`
4. `view_cart`
5. `preview_order`
6. `place_order`
7. `track_order`
8. `cancel_order`

Do not rename these assessment-facing tools. `place_order` must receive a valid, unexpired, unused `confirmation_id` issued by `preview_order`. Orders above ₹2,000 require the additional high-value confirmation flag after a second user approval.

## 6. Order lifecycle and ETA model

The simulator exposes these states in order:

`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`

The current implementation derives the visible state from elapsed time since order creation when the order is queried; it is a time-based simulator, not a background worker. `SIM_STEP_SECONDS` controls the duration of each state. Cancellation is allowed only while the order is in the early eligible states.

Delivery ETA is estimated as dish preparation time plus a travel-time estimate based on the restaurant's distance from the mean coordinates of restaurants in the user's selected city. The travel estimate currently assumes approximately 20 km/h. It is a deterministic demo estimate, not a live maps/traffic ETA.

The cart is restricted to one restaurant at a time. Delivery fee is simulated as ₹40 for a non-empty cart. Closed restaurants are excluded from open-only discovery and cannot accept new cart additions/orders.

## 7. Evaluation snapshot and AI usage log

The checked-in `eval/results.txt` records a development-time snapshot: 40/40 sample task checks, zero detected constraint violations, 6.62 average backend tool calls per intent, 0.213-second average latency in the in-process harness, and ₹0 external model cost in deterministic rules mode. **These are not independently re-run by every clone/deployment.** Run the evaluation locally and replace the report with your own current output before submission.

**AI usage disclosure:** The default Genie is a deterministic, code-based rules agent and does not call an external AI model; its external LLM API cost is ₹0 in this mode. Optional LLM integration is available only when `LLM_BASE_URL`, `LLM_API_KEY` and `LLM_MODEL` are configured. If enabled, tool execution still goes through the same backend commerce functions and backend guardrails. The project was developed with AI-assisted coding/documentation support; generated code and claims must be reviewed and tested by the project owner before submission. Do not claim an LLM was used at runtime when rules mode was active.

## 8. Security and repository hygiene

- `.env`, `.env.*` (except `.env.example`), database files, logs, virtual environments, Vercel local state and Python bytecode are ignored by Git.
- Never commit `DATABASE_URL`, `LLM_API_KEY`, access tokens, passwords, or real customer data.
- Before making the repository public, inspect the working tree and Git history for secrets. If a secret was ever committed, rotate/revoke it and clean the Git history; deleting the file in a later commit is not enough.
- The sample datasets are synthetic/demo data. Do not add real customer data.

## 9. Deployment notes

The project includes Vercel configuration and a FastAPI entrypoint. A successful build/deployment status alone does not prove that the serverless function starts correctly. Check Vercel Runtime Logs after deployment. The application must use persistent PostgreSQL via `DATABASE_URL`; do not rely on a local SQLite file in Vercel. Confirm the live URL in a private/incognito browser after deployment and test registration, search, cart, preview, order and tracking.

## 10. Known limitations to disclose

- Restaurants, dish inventory, opening state and ratings come from the supplied static dataset.
- Order progression and delivery ETA are simulated; no real restaurant, payment, maps, traffic or courier integrations exist.
- The default assistant is deterministic rules mode, not a general-purpose LLM. Optional OpenAI-compatible model configuration is available but requires the user's own provider and key.
- ETA uses a simple city-centre distance approximation and fixed assumed travel speed.
- The supplied evaluation report is a snapshot; run the scripts again before final submission.
