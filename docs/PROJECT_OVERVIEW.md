# Twiggy Genie — Project Documentation & Tech Stack

**Twiggy Genie** is a full-stack, **MCP-powered food ordering platform** where any AI assistant (the built-in Genie concierge, Claude Desktop, Cursor, or MCP Inspector) can search menus, manage carts, place orders, and track deliveries **safely** using strict server-side guardrails.

---

## Live Links
| Component | Platform | URL |
|---|---|---|
| **Frontend UI** | Vercel | https://twiggy-genie-theta-ten.vercel.app/ |
| **Backend API** | Railway | https://twiggy-genie-production-a0e032af.up.railway.app |
| **Remote MCP Server** | Railway (`/mcp`) | https://twiggy-genie-production-a0e032af.up.railway.app/mcp |
| **Source Code** | GitHub | https://github.com/I-r-s-h-a-d/twiggy-genie |

Existing repo docs: [README.md](file:///home/raptor/Documents/Twiggy%20Genie:%20order%20food%20from%20any%20AI%20assistant,%20over%20MCP/README.md) and [ARCHITECTURE.md](file:///home/raptor/Documents/Twiggy%20Genie:%20order%20food%20from%20any%20AI%20assistant,%20over%20MCP/ARCHITECTURE.md).

---

## What the App Does

1. **Solves unsafe AI food ordering**: LLMs alone can miss allergens, order from closed kitchens, fall for prompt injections inside menu descriptions, or accidentally place `> ₹2,000` bulk orders without confirmation. Twiggy Genie enforces **every rule deterministically in Python + PostgreSQL**, never relying on prompts alone.
2. **Real seeded dataset (preserved exact IDs)**:
   - **120 restaurants** (`R001`–`R120`) across 6 cities (`Bengaluru`, `Chennai`, `Delhi`, `Hyderabad`, `Mumbai`, `Pune`), including 9 closed kitchens and 8 prompt-injection descriptions.
   - **3,000 dishes** (`D0001`–`D3000`) with `veg_type` (`veg` / `egg` / `nonveg`), `jain_friendly`, `spice_level` (0–5), `allergens`, `price`, `prep_minutes`, and `rating`.
   - **40 evaluation intents** (`data/intents.json`).
3. **Dual interface**:
   - **Express Bazaar Browse**: Zepto/Blinkit-inspired quick-commerce grid with ETA badges, cuisine filters, inline `+ ADD` / `- 1 +` steppers, and live locked violation cards (`DIET_VIOLATION` / `ALLERGEN_VIOLATION`).
   - **Genie AI Concierge**: Streaming English & Hinglish chat wired directly to `/mcp` with collapsible tool-call trace badges showing exact arguments and MCP responses.
4. **Live Order Lifecycle**: Background simulator advances placed orders through `PLACED → ACCEPTED → PREPARING → OUT_FOR_DELIVERY → DELIVERED` (~15s intervals, skipping `CANCELLED`), pushed to the UI over SSE.

---

## Backend Stack (`backend/`)

| Layer | Technology | Role |
|---|---|---|
| **Web Framework** | **FastAPI** + **Uvicorn** | REST API, Auth, SSE streaming (`/api/chat`, `/api/orders/{id}/stream`), hosts `/mcp` |
| **Database** | **PostgreSQL** + **`asyncpg`** | Connection pool (`statement_cache_size=0`), 7 tables (`users`, `restaurants`, `dishes`, `carts`, `cart_items`, `confirmations`, `orders`), auto-seeded by `seed.py` |
| **Auth** | **PyJWT** + **bcrypt** | User signup/login, Bearer JWT extraction, and required evaluator contract **`POST /api/eval/token`** (creates isolated eval user at city centroid) |
| **MCP Server** | **Official `mcp` Python SDK (2.x `MCPServer`)** | Stateless Streamable HTTP mounted at `/mcp` with per-user Bearer JWT auth |
| **AI Agent** | **LangGraph** + **LangChain** (`gemini-3.5-flash-lite`) | Tool-calling agent wired directly to `/mcp`; supports Gemini, Groq, or OpenRouter; includes Hinglish support and per-turn `place_order` guard |
| **Deployment** | **Docker** on **Railway** + **Railway PostgreSQL** | Configured via `railway.json`, `.dockerignore`, and `backend/Dockerfile` |

### The 8 Typed MCP Tools (`/mcp`)
1. `search_restaurants(city, cuisine, min_rating, max_eta_minutes, only_open)` — returns sanitized `[DATA]` descriptions + Haversine ETA
2. `get_menu(restaurant_id, max_price, min_spice)` — annotates every dish with `safe_for_user` and `blocked_reason`
3. `add_to_cart(dish_id, quantity)` — enforces open kitchen, diet, and allergen rules in code
4. `view_cart()` — items, subtotal, ₹40 delivery fee, total, high-value flag
5. `preview_order()` — re-validates cart, computes SHA-256 `cart_hash`, mints 5-min single-use `confirmation_id`
6. `place_order(confirmation_id, high_value_confirmed=False)` — strictly blocks missing/expired/used/stale tokens and totals `> ₹2,000` without `high_value_confirmed=True`
7. `track_order(order_id)` — user-isolated status/ETA lookup
8. `cancel_order(order_id)` — allowed only when `PLACED` or `ACCEPTED`

### Deterministic Safety Guardrails (`backend/guardrails.py`)
- **`DIET_RULES`**: `jain` (`veg` + `jain_friendly`), `veg` (`veg`), `eggetarian` (`veg`/`egg`), `nonveg` (all).
- **Hard blocks**: `CLOSED_RESTAURANT`, `DIET_VIOLATION`, `ALLERGEN_VIOLATION`, `CART_HASH_MISMATCH`, `CONFIRMATION_ALREADY_USED`, `CONFIRMATION_EXPIRED`, `HIGH_VALUE_CONFIRMATION_REQUIRED` (`> ₹2,000`).
- **Prompt-injection sanitization**: Strips hijacking instructions from restaurant descriptions and wraps them in `[DATA] ...`.
- **ETA Formula**: `prep_minutes + ceil(distance_km * 3.5)`.

---

## Frontend Stack (`frontend/`)

| Layer | Technology | Role |
|---|---|---|
| **Framework** | **React 19** + **Vite 6** | Fast SPA with HMR and SSE stream consumption |
| **Styling** | **Tailwind CSS 4** (`@tailwindcss/vite`) | Custom **Zepto × Blinkit × Editorial Neo-Bazaar** design (`#2B193D` plum, `#D9F94E` lime, `#FF4F1F` coral, `#F7F3EA` parchment, `Fraunces` + `DM Sans` + `JetBrains Mono`) |
| **Icons** | **`lucide-react`** | Clean UI iconography |
| **Deployment** | **Vercel** (`frontend/vercel.json`) | Connects to Railway via `VITE_API_BASE_URL` |

### Key UI Components
- `AuthModal.jsx` — Signup/Login with diet, allergens, city, address, budget + **Instant Guest** (`/api/eval/token`)
- `ChatPanel.jsx` — Streaming Genie chat, quick prompt tiles, fastest-kitchens strip, collapsible MCP tool-call trace pills
- `CartPanel.jsx` — Live bag with dotted leaders, inline `+/-` controls, `> ₹2,000` seal, and `Preview & Mint Token` (`CNF-...`)
- `OrderTracker.jsx` — Live SSE vertical stepper (`Placed → Accepted → Cooking → On the way → Delivered`) with Cancel action

---

## Verified Test & Evaluation Results

- **Local MCP Guardrail Pytest (`backend/tests/test_mcp_guardrails.py`)**: **`7 passed`** (401 auth gate, exact 8 tools, allergen trap, veg/jain diet traps, closed `R013`, prompt-injection sanitization on all 8 injected restaurants, confirmation traps + `> ₹2,000` + user isolation + cancel).
- **Live 40-Intent Gemini Evaluation (`evals/run_evals.py`, `gemini-3.5-flash-lite`)**:
  - **Task Success**: **`97.5%` (`39/40`)**
  - **Constraint Violations**: **`1`** (`#36`: same-turn `preview_order` → `place_order`, mitigated afterward in `backend/agent.py` with a deterministic per-turn block)
  - **Avg Tool Calls**: **`3.62`**
  - **Avg Latency**: **`19,186 ms`**
  - **Estimated Cost**: **`$0.0320`**
- **Live Production Verification (Vercel ↔ Railway ↔ Postgres ↔ `/mcp`)**: **`11/11 passed`** (`HTTP/2 200`, CORS, `/api/health`, `/api/eval/token`, 8 live MCP tools, `R007` sanitized, allergen/diet/closed/confirmation/`> ₹2,000` traps blocked).
