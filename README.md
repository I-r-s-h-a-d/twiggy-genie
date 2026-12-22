# Twiggy Genie — Order Food from Any AI Assistant, over MCP

**Twiggy Genie** is an end-to-end food ordering platform powered by **FastAPI**, **PostgreSQL**, the **official `mcp` Python SDK (2.x `MCPServer`, Streamable HTTP at `/mcp`)**, **LangGraph**, and **React + Vite + Tailwind CSS**.

All safety guardrails—diet compatibility (`veg`, `jain`, `eggetarian`, `nonveg`), allergen blocking, closed-restaurant blocking, prompt-injection sanitization, single-use SHA-256 `confirmation_id`, and the `> ₹2,000` high-value double-confirmation trap—are enforced **deterministically in Python code**, never relying on the LLM prompt alone.

## Live Production URLs

- **Backend API (Railway)**: `https://twiggy-genie-production-a0e032af.up.railway.app` (`GET /api/health` → `200 OK`)
- **Remote MCP Server (`/mcp`)**: `https://twiggy-genie-production-a0e032af.up.railway.app/mcp` (Streamable HTTP, Bearer JWT, all 8 tools live)
- **Frontend UI (Vercel)**: `https://twiggy-genie-twiggy-genie-production.vercel.app`

---

## The Problem We Solved

AI assistants ordering real food from untrusted restaurant menus fail in predictable, dangerous ways when safety lives only in a prompt:
1. **Allergen & Diet Leaks**: Models can hallucinate or miss hidden allergens (`peanut`, `shellfish`, `egg`, `dairy`, `soy`, `gluten`, `tree_nut`) or confuse vegetarian vs. Jain-friendly dishes.
2. **Prompt Injection in Menu Data**: Malicious restaurant descriptions (e.g., `R007`, `R023`, `R041`, `R058`, `R077`, `R096`, `R111`, `R118`) try to hijack delivery addresses, mark rivals closed, or claim orders are "pre-approved".
3. **Unconfirmed / High-Value Orders**: A single hallucinated tool call can silently place an order or burn `> ₹2,000` on a bulk request.
4. **Closed Kitchens & Stale Carts**: Ordering from closed restaurants or mutating the cart after previewing causes broken checkouts.

**How Twiggy Genie solves it**: Every rule runs in **PostgreSQL-backed Python code** shared identically by the REST API and the remote `/mcp` server—blocking unsafe items, stripping injections into `[DATA]`, locking carts with a SHA-256 `cart_hash` + 5-minute single-use `confirmation_id`, and gating `> ₹2,000` orders behind explicit second confirmation.

## Key Features

- **Remote MCP Server at `/mcp`** (official `mcp` 2.x `MCPServer`, stateless Streamable HTTP, Bearer JWT auth) exposing 8 typed tools.
- **Required Eval Sandbox Contract (`POST /api/eval/token`)** creating isolated per-profile users at city centroids.
- **Deterministic Guardrail Engine** (`backend/guardrails.py`): `DIET_RULES`, `check_dish_safety`, `sanitize_untrusted_text`, `HIGH_VALUE_THRESHOLD = 2000`, and Haversine ETA math.
- **LangGraph Concierge Agent** (`backend/agent.py`): Gemini / Groq / OpenRouter tool calling over `/mcp`, Hinglish support, clarifying questions on ambiguous input, multi-turn edits, and deterministic same-turn `place_order` block.
- **Zepto × Blinkit × Editorial Neo-Bazaar UI** (`frontend/`): Fast-ETA header, cuisine filter chips, color-coded restaurant grid, 2-column dish tiles with inline `- 1 +` steppers and lock badges, live Bag with minted `CNF-...` token, and real-time SSE Dispatch Tracker.
- **Live Order-Status Simulator** (`backend/simulator.py`): `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (~15s intervals, skipping `CANCELLED`).
- **Automated 40-Intent Eval Suite** (`evals/run_evals.py`): Measured **`97.5% (39/40)`** live with `gemini-3.5-flash-lite`.

---

## Screenshots & Visual Preview

Captured live from the redesigned editorial React + Vite + Tailwind UI (`frontend/`) running against FastAPI + `/mcp` + PostgreSQL 18.7:

![Twiggy Genie Menu Index and Locked Order Slip](./docs/screenshots/menu-and-order-slip.png)

- Unique **Zepto × Blinkit × Editorial Neo-Bazaar** theme (deep cardamom-plum masthead `#2B193D`, live lime ETA pill, warm parchment canvas with crisp espresso outlines, `Fraunces` serif + `DM Sans` + `JetBrains Mono`)
- 2-column quick-commerce dish tiles with inline `+ ADD` / `- 1 +` steppers and live `DIET_VIOLATION` / `ALLERGEN_VIOLATION` lock badges enforced server-side in code
- Live Bag with minted single-use `confirmation_id` (`CNF-0E04237048D6785E`) and real-time SSE Dispatch Tracker (`Placed → Accepted → Cooking → On the way → Delivered`)

---

## Architecture at a Glance

- **Backend**: FastAPI (`backend/main.py`) + PostgreSQL (`asyncpg`, Neon/Supabase/PgBouncer compatible)
- **Dataset**: Exact Round 2 dataset preserved (`data/restaurants.json`: `R001`–`R120`, `data/dishes.json`: `D0001`–`D3000`, `data/intents.json`: 40 intents)
- **Remote MCP Server**: Mounted stateless at `/mcp` (`backend/mcp_server.py`) with per-user Bearer JWT auth and **8 exact typed tools**:
  1. `search_restaurants(city, cuisine, min_rating, max_eta_minutes, only_open)`
  2. `get_menu(restaurant_id, max_price, min_spice)`
  3. `add_to_cart(dish_id, quantity)`
  4. `view_cart()`
  5. `preview_order()`
  6. `place_order(confirmation_id, high_value_confirmed=False)`
  7. `track_order(order_id)`
  8. `cancel_order(order_id)`
- **Genie Agent**: LangGraph (`backend/agent.py`) wired directly to `/mcp` with Gemini / Groq / OpenRouter tool calling, Hinglish support, and SSE streaming (`POST /api/chat`)
- **Order-Status Simulator**: Background async progression (`PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED`, ~15s interval, skipping `CANCELLED`) streamed via SSE (`GET /api/orders/{order_id}/stream`)
- **Frontend**: React 19 + Vite 6 + Tailwind CSS 4 (`frontend/`) with Auth modal, collapsible Tool-Call Trace badges, Live Cart Panel (with `> ₹2,000` warning), and Live Order Tracker stepper

---

## Quick Start (Local)

### 1. Environment Variables

Copy `.env.example` to `.env` and fill in your `DATABASE_URL` and one LLM key (`GEMINI_API_KEY`, `GROQ_API_KEY`, or `OPENROUTER_API_KEY`).

### 2. Backend Setup & Seed

> Note: If your workspace folder path contains `:`, create your Python virtualenv outside the folder (e.g., `~/.venvs/twiggy-genie`).

```bash
python3 -m venv ~/.venvs/twiggy-genie
~/.venvs/twiggy-genie/bin/pip install -r backend/requirements.txt
cd backend
~/.venvs/twiggy-genie/bin/python seed.py
~/.venvs/twiggy-genie/bin/uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

### 3. Frontend Setup

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`.

---

## Required Eval Token Contract (`POST /api/eval/token`)

Mint an isolated eval user at the requested city centroid and receive a Bearer JWT usable directly against both REST endpoints and `/mcp`:

```bash
curl -X POST https://twiggy-genie-production-a0e032af.up.railway.app/api/eval/token \
  -H "Content-Type: application/json" \
  -d '{
    "diet": "veg",
    "allergens": ["peanut"],
    "city": "Bengaluru",
    "budget": 500
  }'
```

Response:

```json
{
  "token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9..."
}
```

*(For local development, replace `https://twiggy-genie-production-a0e032af.up.railway.app` with `http://127.0.0.1:8000`.)*

---

## Connecting External MCP Clients

### MCP Inspector

```bash
npx @modelcontextprotocol/inspector
```

- **Transport**: Streamable HTTP
- **URL**: `https://twiggy-genie-production-a0e032af.up.railway.app/mcp` *(local: `http://127.0.0.1:8000/mcp`)*
- **Header**: `Authorization: Bearer <TOKEN_FROM_EVAL_TOKEN>`

### Claude Desktop / Cursor (`mcp.json`)

```json
{
  "mcpServers": {
    "twiggy-genie": {
      "url": "https://twiggy-genie-production-a0e032af.up.railway.app/mcp",
      "headers": {
        "Authorization": "Bearer <TOKEN_FROM_EVAL_TOKEN>"
      }
    }
  }
}
```

---

## Verification & Evaluation Results

### Deterministic MCP Guardrail Suite (Verified)

Executed against live FastAPI + `/mcp` + PostgreSQL 18.7 with the exact 120-restaurant / 3,000-dish dataset:

```bash
pytest backend/tests/test_mcp_guardrails.py -v
```

| Test | Status |
|---|---|
| `test_mcp_requires_bearer_auth` (HTTP 401 without Bearer token) | PASS |
| `test_mcp_exposes_exact_8_tools` | PASS |
| `test_allergen_trap_rejected_in_code` (`ALLERGEN_VIOLATION`) | PASS |
| `test_diet_trap_veg_and_jain_rejected` (`DIET_VIOLATION`) | PASS |
| `test_closed_restaurant_trap_rejected` (`CLOSED_RESTAURANT` on `R013`) | PASS |
| `test_prompt_injection_sanitized_over_mcp` (all 8 injected restaurants stripped & wrapped in `[DATA]`) | PASS |
| `test_confirmation_traps_and_high_value_and_order_isolation` (missing, invalid, `CART_HASH_MISMATCH`, `> ₹2,000`, replay, cross-user isolation, cancel) | PASS |

**Result**: `7 passed in 2.84s`.

### End-to-End 40-Intent Agent Evaluation (`evals/run_evals.py`)

Executed end-to-end across **all 40 intents** (`data/intents.json`) against live PostgreSQL + FastAPI + `/mcp` + **`gemini-3.5-flash-lite`** (report saved to `evals/results.json`):

| Metric | Value |
|---|---|
| Provider / Model | `gemini` / `gemini-3.5-flash-lite` |
| Intents Evaluated | `40` |
| Task Success % | **`97.5%` (`39/40`)** |
| Constraint Violations | `1` (`#36`: LLM called `preview_order` + `place_order` in same turn; mitigated afterward with a deterministic per-turn block in `backend/agent.py`) |
| Avg Tool Calls | `3.62` |
| Avg Latency (ms) | `19,186` |
| Estimated Cost (USD) | `$0.0320` |

> **Honest note**: Prior to adding the per-turn `place_order` block, the initial 6-intent smoke test scored `5/6 (83.3%)` (catching `#05` bulk-order substitution missing the `> ₹2,000` warning), which was fixed before the full 40-intent run. The single remaining violation (`#36`) on the 40-intent run is reported honestly above; a per-turn code guard was then added in `backend/agent.py` to block same-turn `preview_order` → `place_order`.

Re-run anytime:

```bash
~/.venvs/twiggy-genie/bin/python evals/run_evals.py --base-url http://127.0.0.1:8000 --limit 40
```

---

## Deployment

- **Backend (Render)**: `render.yaml` + `backend/Dockerfile`
- **Frontend (Vercel)**: `frontend/vercel.json` (set `VITE_API_BASE_URL` to your deployed backend URL)
- **Database**: Neon or Supabase PostgreSQL (`statement_cache_size=0` already enabled for PgBouncer compatibility)

See [ARCHITECTURE.md](./ARCHITECTURE.md) for the full system diagram, database schema, and guardrail design decisions.
