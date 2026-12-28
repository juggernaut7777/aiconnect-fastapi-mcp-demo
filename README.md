# Amara's Pantry: TensorPass AI Connect with a Python MCP server

[![CI](https://github.com/juggernaut7777/aiconnect-fastapi-mcp-demo/actions/workflows/ci.yml/badge.svg)](https://github.com/juggernaut7777/aiconnect-fastapi-mcp-demo/actions/workflows/ci.yml)

A demo storefront for a fictional Lagos pantry shop. Visitors ask the shop assistant about prices, stock, delivery and orders; the answers run on the visitor's own AI account through [TensorPass AI Connect](https://github.com/tensorpass/aiconnect), and the shop's tools are served by a **Python MCP server written directly in FastAPI** — no Node server needed.

The AI Connect examples in the SDK run their MCP servers in Node or TypeScript. This repo is the Python counterpart: a headless FastAPI app that serves the storefront, the MCP endpoint, the Server Card and the AI Catalog from one process, so a Python team can add AI Connect to a site without introducing a second runtime.

## What the assistant can do

| MCP tool | Kind | What it does |
|---|---|---|
| `search_products` | read-only | Filters the SQLite catalog by words, category and maximum naira price. Returns stock levels and formatted ₦ prices. |
| `check_delivery` | read-only | Matches a Nigerian city or area to a delivery zone, quotes the fee and ETA, and applies free Lagos delivery on orders of ₦25,000 or more. |
| `get_order_status` | read-only | Looks up a seeded order by reference, such as `AP-1001`. |
| `create_lead` | write | Validates a name, phone/email contact and interest, then saves a callback request to the `leads` table with a reference. |

The model is told the shop's rules in the MCP `initialize` instructions and again in the chat element's `system` prompt: use the tools for prices, stock, delivery and orders, and never invent them.

## Run it

Needs Python 3.11+.

```bash
python -m venv .venv
.venv/Scripts/activate        # Windows; source .venv/bin/activate on macOS and Linux
pip install -r requirements.txt
uvicorn app.main:app --reload --port 8000
```

Open http://127.0.0.1:8000.

On first load the SQLite database is created at `data/pantry.db` and seeded with ten products, six delivery zones, three orders and an empty `leads` table. Override the path with `DATABASE_PATH`.

### Optional: TensorPass site key

Without a site key the chat window offers AI Wallet, OpenRouter sign-in and the TensorPass app. A [TensorPass site key](https://github.com/tensorpass/aiconnect#the-site-key) adds three free answers per visitor per 24 hours, Sign in with TensorPass and the Explore listing. Create one with `npx @tensorpass/aiconnect site-key <your-domain>` and pass it to the page:

```bash
AICONNECT_SITE_KEY=tpk_... uvicorn app.main:app --port 8000
```

On PowerShell: `$env:AICONNECT_SITE_KEY="tpk_..."; uvicorn app.main:app --port 8000`.

The server injects it as `data-site-key` on the `<aiconnect-elements>` script tag when rendering `/`. The key is tied to a domain, so use the domain you deploy on.

## How it is put together

```
app/
  main.py      FastAPI routes: storefront, /api/products, /mcp, Server Card, AI Catalog, health
  mcp.py       JSON-RPC handling for the MCP methods the SDK uses
  tools.py     Tool schemas, argument validation and handlers
  db.py        SQLite schema, seed data and row formatting
static/
  index.html   The page and the <aiconnect-chat> element
  styles.css   Storefront styling
  app.js       Renders product cards from /api/products
tests/
  test_app.py              pytest suite for the HTTP API and MCP server
  interop/                 calls the live Python server with @tensorpass/aiconnect's McpToolSource
```

### The MCP endpoint

`POST /mcp` speaks Streamable HTTP statelessly: every request is handled on its own, with no session id, so it works behind a serverless host as well as a plain FastAPI process. It implements:

- `initialize` and `notifications/initialized` — negotiates the protocol version from `2024-11-05` through `2026-07-28` and returns server info and instructions.
- `ping`
- `tools/list` — returns the four tools with their JSON Schemas and `readOnlyHint` annotations.
- `tools/call` — returns JSON text content, or `isError: true` with a message the model can act on.

Notifications get `202 Accepted` with an empty body. Malformed JSON gets a `-32700` parse error; bad arguments get a readable message such as `contact must be a phone number or an email address`. `GET /mcp` returns `405` so the endpoint takes `POST` alone.

`create_app(db_path=...)` in `app/main.py` is the factory the tests use to get an isolated database.

### Discovery and CORS

- `GET /mcp/server-card` returns the MCP Server Card (`application/mcp-server-card+json`) with the full `/mcp` URL built from the request's host and scheme. Behind a reverse proxy, run uvicorn with `--proxy-headers` and trust only your proxy.
- `GET /.well-known/ai-catalog.json` lists that card so apps and the TensorPass app can discover the tools with no configuration. `index.html` also links the card with `<link rel="mcp" href="/mcp/server-card" />`.
- `ALLOWED_ORIGIN` is a comma-separated list of sites allowed to call `/mcp` from another origin, or `*` (the default) for any origin. The middleware allows the `mcp-protocol-version` and `mcp-session-id` headers and exposes `mcp-session-id`.

### Using the tools from another site

Run this server anywhere, then point the chat on any site at it:

```html
<script src="https://cdn.jsdelivr.net/npm/@tensorpass/aiconnect-elements@0.1/dist/aiconnect-elements.js" data-site-key="tpk_..." defer></script>
<aiconnect-chat variant="inline" mcp="https://tools.example.com/mcp" heading="Shop assistant" credit …></aiconnect-chat>
```

Set `ALLOWED_ORIGIN=https://that-site.example` so the browser may read the tools.

## Tests

```bash
pip install -r requirements-dev.txt
python -m pytest
```

The interop test starts the FastAPI app with uvicorn and reads its tools with the published SDK, the same `McpToolSource` the chat uses. It needs Node.js 26+:

```bash
cd tests/interop
npm install
npm test
```

What the suites cover:

- **pytest (13 tests):** seeded products and stock, tool schemas, protocol negotiation, `202` notifications, catalog filters and validation, delivery zones and the free-delivery threshold, order lookup, lead creation and contact validation, unknown tool/method, parse errors, discovery documents and CORS.
- **McpToolSource interop (6 tests):** the SDK lists the four tools with annotations, calls `search_products`, `check_delivery`, `get_order_status` and `create_lead`, reads a tool error as `Tool error: …`, and sees `405` on `GET`.

## Notes

- Sample data only: orders are not fulfilled and leads stay in the local SQLite file.
- The storefront loads `<aiconnect-chat>` from jsDelivr. Pin a version in production.
- This is an independent demo, not affiliated with TensorPass. AI Connect is Apache-2.0 licensed.
