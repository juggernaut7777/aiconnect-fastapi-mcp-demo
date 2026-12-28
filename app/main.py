"""Amara's Pantry: a FastAPI storefront with an AI Connect chat and a Python MCP server."""

from __future__ import annotations

import json
import os
from html import escape
from pathlib import Path
from typing import Any

from fastapi import FastAPI, Request, Response
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles

from . import db, mcp

APP_DIR = Path(__file__).resolve().parent
PROJECT_DIR = APP_DIR.parent
STATIC_DIR = PROJECT_DIR / "static"


def _allowed_origins() -> list[str]:
    raw = os.getenv("ALLOWED_ORIGIN", "*").strip()
    origins = [origin.strip() for origin in raw.split(",") if origin.strip()]
    return origins or ["*"]


def _render_index() -> HTMLResponse:
    html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
    site_key = os.getenv("AICONNECT_SITE_KEY", "").strip()
    site_key_attr = f' data-site-key="{escape(site_key)}"' if site_key else ""
    html = html.replace("__SITE_KEY_ATTR__", site_key_attr)
    return HTMLResponse(html)


def create_app(db_path: str | os.PathLike[str] | None = None) -> FastAPI:
    database = db.init_db(db_path)

    app = FastAPI(
        title="Amara's Pantry",
        description="Demo storefront with an AI Connect chat backed by a Python MCP server.",
        version=mcp.SERVER_VERSION,
    )
    app.state.db_path = database

    app.add_middleware(
        CORSMiddleware,
        allow_origins=_allowed_origins(),
        allow_credentials=False,
        allow_methods=["POST", "OPTIONS", "GET", "HEAD"],
        allow_headers=["*"],
        expose_headers=["mcp-session-id"],
        max_age=600,
    )

    app.mount("/static", StaticFiles(directory=STATIC_DIR), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        return _render_index()

    @app.get("/healthz")
    def healthz() -> dict[str, str]:
        return {"status": "ok"}

    @app.get("/api/products")
    def products() -> dict[str, Any]:
        connection = db.connect(app.state.db_path)
        try:
            rows = connection.execute("SELECT * FROM products ORDER BY price_ngn, name").fetchall()
        finally:
            connection.close()
        return {"currency": "NGN", "products": [db.product_row(row) for row in rows]}

    @app.post("/mcp")
    async def mcp_endpoint(request: Request) -> Response:
        raw = await request.body()
        try:
            payload = json.loads(raw) if raw else None
        except json.JSONDecodeError:
            return JSONResponse(mcp._error(None, -32700, "Parse error"), status_code=400)
        status, body = mcp.handle_payload(payload, app.state.db_path)
        if body is None:
            return Response(status_code=status)
        return JSONResponse(body, status_code=status)

    @app.get("/mcp/server-card")
    def server_card(request: Request) -> Response:
        origin = str(request.base_url).rstrip("/")
        payload = json.dumps(mcp.server_card(origin), indent=2) + "\n"
        return Response(content=payload, media_type="application/mcp-server-card+json")

    @app.get("/.well-known/ai-catalog.json")
    def ai_catalog() -> Response:
        payload = json.dumps(mcp.ai_catalog(), indent=2) + "\n"
        return Response(content=payload, media_type="application/ai-catalog+json")

    return app


app = create_app()
