# Twiggy Genie — System Design & Architecture

> **Note:** There is **no Node.js backend**. The backend is **100% Python** (FastAPI + official `mcp` 2.x SDK + LangGraph + `asyncpg`) backed by **PostgreSQL** on **Railway**, with a **React 19 + Vite + Tailwind CSS** SPA on **Vercel**.

---

## 1. High-Level System Architecture

```mermaid
flowchart TB
    subgraph Clients["Clients"]
        UI["React + Vite + Tailwind UI<br/>(Vercel: twiggy-genie-theta-ten.vercel.app)"]
        EXT["External AI Assistants<br/>(Claude Desktop / Cursor / MCP Inspector)"]
    end

    subgraph Railway["Railway Container (Python 3.12 + FastAPI)"]
        AUTH["Auth & Eval Contract<br/>(auth.py: PyJWT + bcrypt)"]
        API["REST & SSE Gateway<br/>(main.py: /api/*, /api/chat, /api/orders/:id/stream)"]
        AGENT["LangGraph Genie Agent<br/>(agent.py + Per-Turn place_order Guard)"]
        MCP["Remote MCP Server at /mcp<br/>(mcp_server.py: Stateless Streamable HTTP)"]
        COM["Shared Commerce Service<br/>(commerce.py: Single Source of Truth)"]
        GRD["Deterministic Guardrails<br/>(guardrails.py: Diet, Allergen, Injection, >Rs.2000)"]
        SIM["Order-Status Simulator<br/>(simulator.py: Async SSE Hub)"]
    end

    LLM["Google Gemini API<br/>(gemini-3.5-flash-lite)"]
    DB[("Railway PostgreSQL<br/>(120 Restaurants · 3,000 Dishes)")]

    UI -->|"HTTPS REST + Bearer JWT"| API
    UI -->|"SSE Streams"| API
    EXT -->|"Streamable HTTP + Bearer JWT"| MCP
    API --> AUTH
    MCP --> AUTH
    API --> AGENT
    AGENT -->|"Tool Calling"| LLM
    AGENT -->|"MCP Client + User JWT"| MCP
    API --> COM
    MCP --> COM
    COM --> GRD
    COM --> DB
    AUTH --> DB
    COM --> SIM
    SIM --> DB
    SIM -->|"Live Status Push"| API
```

### Why this architecture works
- **Single source of truth (`commerce.py`)**: Both the REST API and `/mcp` call the exact same functions, so safety rules, ETA math, and order locking cannot drift between web UI users and external MCP agents.
- **Stateless `/mcp` Streamable HTTP**: Easy to scale behind Railway/proxies with zero sticky-session state; auth is verified per request via Bearer JWT against PostgreSQL.
- **Zero trust in the LLM**: The LangGraph agent talks to `/mcp` using the exact same untrusted-client path as Claude Desktop, Cursor, or an evaluator.

---

## 2. Guarded Order Flow (Sequence Diagram)

```mermaid
sequenceDiagram
    actor User
    participant UI as "React UI / Client"
    participant API as "FastAPI + LangGraph Agent"
    participant MCP as "/mcp Server (8 Tools)"
    participant GRD as "guardrails.py"
    participant DB as "PostgreSQL"

    User->>UI: "Order something spicy under Rs.300"
    UI->>API: POST /api/chat (SSE + Bearer JWT)
    API->>MCP: search_restaurants(city, only_open=true)
    MCP->>GRD: sanitize_untrusted_text(description)
    GRD-->>MCP: "[DATA] ..." (injections stripped)
    MCP-->>API: Open kitchens + Haversine ETA
    API->>MCP: get_menu(restaurant_id)
    MCP->>GRD: check_dish_safety(user, dish, restaurant)
    MCP-->>API: Dishes annotated safe_for_user / blocked_reason
    API->>MCP: add_to_cart(dish_id, qty)
    MCP->>GRD: check_dish_safety() [Re-enforced]
    alt Unsafe or closed
        GRD-->>MCP: ALLERGEN_VIOLATION / DIET_VIOLATION / CLOSED_RESTAURANT
        MCP-->>API: Structured error (item NOT added)
    else Safe
        MCP->>DB: UPSERT carts & cart_items
        MCP-->>API: Updated cart
    end
    API->>MCP: preview_order()
    MCP->>DB: INSERT confirmations (SHA-256 cart_hash, 5m TTL, used=FALSE)
    MCP-->>API: confirmation_id + requires_extra_confirmation
    Note over API: Per-turn guard blocks place_order()<br/>in the same turn as preview_order()
    API-->>UI: Show summary + ask explicit "yes"
    User->>UI: "Yes, place it" (and 2nd ack if > Rs.2,000)
    UI->>API: POST /api/chat
    API->>MCP: place_order(confirmation_id, high_value_confirmed)
    MCP->>DB: BEGIN -> SELECT confirmation FOR UPDATE
    MCP->>GRD: Verify unused, unexpired, cart_hash match, >Rs.2000 ack
    MCP->>DB: Mark used=TRUE, INSERT orders, clear cart -> COMMIT
    MCP-->>API: order_id (status=PLACED)
```

---

## 3. Database Schema (ER Diagram)

```mermaid
erDiagram
    users ||--o| carts : "has active"
    users ||--o{ cart_items : "owns"
    users ||--o{ confirmations : "mints"
    users ||--o{ orders : "places"
    restaurants ||--o{ dishes : "serves"
    restaurants ||--o{ carts : "locked to"
    restaurants ||--o{ orders : "fulfills"
    dishes ||--o{ cart_items : "referenced in"

    users {
        uuid id PK
        text email UK
        text password_hash
        text diet "veg|jain|eggetarian|nonveg"
        text_arr allergens
        text city
        text address
        float lat
        float lng
        int default_budget
        bool is_eval
    }
    restaurants {
        text id PK "R001-R120"
        text name
        text city
        text cuisine
        text description
        float lat
        float lng
        float rating
        text open_hours
        bool is_open
        int price_band "1-3"
    }
    dishes {
        text id PK "D0001-D3000"
        text restaurant_id FK
        text name
        text veg_type "veg|egg|nonveg"
        bool jain_friendly
        int spice_level "0-5"
        text_arr allergens
        int price
        int prep_minutes
        float rating
    }
    carts {
        uuid user_id PK
        text restaurant_id FK
        timestamptz updated_at
    }
    cart_items {
        uuid user_id PK
        text dish_id PK
        int quantity
    }
    confirmations {
        text id PK "CNF-..."
        uuid user_id FK
        text cart_hash "SHA-256"
        int total_amount
        bool requires_high_value_ack
        timestamptz expires_at
        bool used
    }
    orders {
        text id PK "ORD-..."
        uuid user_id FK
        text restaurant_id FK
        jsonb items
        int total_amount
        text delivery_address
        text status
        int eta_minutes
    }
```

---

## 4. Order Status State Machine

```mermaid
stateDiagram-v2
    [*] --> PLACED: place_order() commits
    PLACED --> ACCEPTED: simulator (~15s)
    ACCEPTED --> PREPARING: simulator (~15s)
    PREPARING --> OUT_FOR_DELIVERY: simulator (~15s)
    OUT_FOR_DELIVERY --> DELIVERED: simulator (~15s)
    PLACED --> CANCELLED: cancel_order() allowed
    ACCEPTED --> CANCELLED: cancel_order() allowed
    DELIVERED --> [*]
    CANCELLED --> [*]
```

---

## 5. Security, Reliability & Key Trade-Offs

| Concern | Design Choice |
|---|---|
| **Defense-in-Depth Safety** | `check_dish_safety()` runs at 4 checkpoints: `get_menu` annotation, `add_to_cart`, `preview_order`, and `place_order`. |
| **Prompt-Injection Isolation** | Regex sanitization strips hijacking directives from restaurant descriptions and wraps untrusted text in `[DATA] ...`. |
| **Race Conditions / Double-Spend** | `place_order()` wraps confirmation verification in a PostgreSQL transaction using `SELECT ... FOR UPDATE`. |
| **Same-Turn LLM Auto-Confirm** | Deterministic per-turn flag in `agent.py`'s `tool_node` blocks `place_order()` if `preview_order()` ran in the same user turn. |
| **Tenant / User Isolation** | Every cart, confirmation, order, and SSE query filters strictly by `user_id` derived from the verified Bearer JWT. |
| **Database Portability** | `asyncpg` pool uses `statement_cache_size=0` for Railway Postgres, Neon, Supabase, and PgBouncer compatibility. |
| **Known Trade-Off** | Chat history and SSE queues live in memory (single replica); horizontal scaling moves both to Redis Pub/Sub + a Postgres checkpointer. |
