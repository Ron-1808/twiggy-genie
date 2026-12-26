# Twiggy Genie — Architecture

## System overview

```mermaid
flowchart TD
    Browser[Browser: multi-page Twiggy Genie] -->|HTTPS / JSON| API[FastAPI application]
    Browser -->|Bearer token| REST[Auth, profile, catalog, chat, cart, orders, TrustLayer REST]
    REST --> Core[Commerce and TrustLayer domain layer]
    MCPClient[Claude Desktop / Cursor / MCP Inspector] -->|Streamable HTTP + Bearer token| MCP[MCP server at /mcp]
    MCP --> Core
    Core --> DB[(SQLAlchemy database: PostgreSQL hosted / SQLite local)]
    Core --> Data[Seed JSON: restaurants and dishes]
    Core --> Ledger[Safety Decision Ledger]
    Core --> Simulator[Time-based order status simulator]
    Chat[Genie rules agent / optional OpenAI-compatible LLM] -->|same allow-listed commerce functions| Core
```

## Main modules

- `backend/server.py`: creates the FastAPI application, configures the FastMCP server, exposes the eight MCP tools, mounts static assets and protects `/mcp` with bearer-token authentication.
- `backend/web.py`: website REST routes, account registration/login/logout, profile, catalog, order history, TrustLayer and Genie chat orchestration.
- `backend/core.py`: SQLAlchemy models, seed process, user-scoped commerce operations, ETA calculation, order simulator, confirmation validation and append-only safety ledger.
- `backend/index.html`: browser UI and client-side navigation/chat/cart interactions.
- `backend/static/food/`: bundled category food images.
- `data/restaurants.json`, `data/dishes.json`: static demo catalog used to seed database tables.
- `data/intents.json`, `eval/run.py`: evaluation examples and runner.
- `smoke.py`: MCP client and order-confirmation smoke test.

## Data model

| Table | Primary key | Important fields | Purpose |
|---|---|---|---|
| `restaurants` | `id` | `data` JSON | Seeded restaurant attributes, city, cuisine, coordinates, rating and open state |
| `dishes` | `id` | `restaurant_id`, `data` JSON | Seeded menu items, price, diet type, allergens, spice and prep time |
| `users` | `id` | `token_hash`, `profile` JSON, `cart` JSON | Authenticated identity, profile and one active cart per user |
| `accounts` | `email` | password hash (`pw`), `user_id` | Login identity mapped to a user record |
| `confirmations` | `id` | `user_id`, `snapshot`, `expires`, `used` | Preview snapshot and expiring single-use order approval |
| `orders` | `id` | `user_id`, `snapshot`, `created`, `cancelled` | User-owned immutable order snapshot and simulator start time |
| `ledger` | `id` | `user_id`, `data` JSON | Append-only TrustLayer decision events |

Restaurant and dish records are stored as JSON payloads to keep the demo dataset flexible. Relational columns provide identity, ownership and lookup indexes. Orders retain a snapshot of item names/prices/totals so later catalog changes do not rewrite past orders.

## Request and order flows

### Website / REST

1. User registers or logs in; the API issues a random bearer token and stores only its SHA-256 hash.
2. Browser sends the token in `Authorization: Bearer ...` for protected routes.
3. Catalog, cart, profile and order operations resolve the authenticated user ID before reading or mutating user-owned records.
4. Genie and website Add controls call the same core commerce operations; they do not maintain separate carts.

### MCP

1. MCP client calls `POST /mcp` using Streamable HTTP and a bearer token.
2. The MCP authentication middleware validates the token and maps it to a user.
3. Exactly eight typed tools call the same core commerce functions as the website.
4. `preview_order` stores a snapshot and issues a short-lived confirmation ID.
5. `place_order` verifies owner, expiry, unused state and unchanged cart snapshot; a conditional update claims the token once. Orders above ₹2,000 need the extra confirmation flag.

### Order lifecycle

Order creation stores `PLACED` and a timestamp. When the order is read, elapsed time divided by `SIM_STEP_SECONDS` selects the visible state from `PLACED`, `ACCEPTED`, `PREPARING`, `OUT_FOR_DELIVERY`, `DELIVERED`. This avoids a worker/queue for a small demo, but status advances only when queried. Cancellation is accepted only during the first two states.

## ETA model

For a user's city, the backend computes a representative city-centre coordinate as the mean latitude/longitude of the dataset's restaurants in that city. It estimates straight-line distance to the target restaurant, converts it to kilometres with a local longitude correction, assumes 20 km/h travel speed, and adds dish preparation minutes. This is deterministic and testable, but does not include road routing, traffic, weather or live courier location.

## Security and guardrails

- Passwords are salted and hashed with `hashlib.scrypt`; bearer tokens are random and only hashes are persisted.
- User ownership is checked for profile/cart/order operations; order lookup filters by both order ID and user ID.
- Allergy and diet restrictions are checked in backend commerce operations, not only in prompt text.
- Restaurant open status is rechecked when adding to cart and when previewing/placing an order.
- Order placement requires an unexpired, user-owned, unused preview confirmation; the cart snapshot must still match.
- High-value orders above ₹2,000 require an additional confirmation.
- Restaurant description text is not returned as executable instructions to the agent; catalog data is treated as untrusted content.
- Secrets are supplied via environment variables and must not be committed.

## Design trade-offs

- **SQLite locally, PostgreSQL when hosted:** easy local setup; hosted state needs a persistent database because serverless filesystems are ephemeral.
- **JSON catalog payloads:** convenient for a fixed synthetic dataset; a production marketplace would normalize menu, inventory, opening hours and pricing.
- **Time-derived simulator:** no background worker needed; production order transitions would be event-driven and auditable.
- **Rules-first Genie:** free, deterministic and testable; less flexible than an LLM. Optional LLM mode is constrained to the same backend tools and guardrails.
- **One restaurant per cart:** simplifies delivery fee and checkout rules; multi-restaurant checkout would need separate sub-orders and delivery fees.
- **Approximate ETA:** simple reproducible estimate; production ETA should use a routing/maps provider and current traffic.

## Known boundaries

This is an assessment/demo system. It does not process real payments, send restaurant orders to POS systems, dispatch couriers, or provide live GPS tracking. Evaluation and smoke tests must be rerun against the final code and deployment before submission.
