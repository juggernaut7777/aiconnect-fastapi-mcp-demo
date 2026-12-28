"""A small stateless MCP server over Streamable HTTP, written directly in Python.

It implements the JSON-RPC methods the AI Connect SDK's McpToolSource uses: initialize,
notifications/initialized, ping, tools/list and tools/call. No session state is kept between
requests, so it works on serverless hosts as well as a plain FastAPI process.
"""

from __future__ import annotations

from typing import Any

from . import db
from .tools import TOOLS, call_tool

SERVER_NAME = "amara-pantry"
SERVER_VERSION = "0.1.0"
LATEST_PROTOCOL_VERSION = "2026-07-28"
SUPPORTED_PROTOCOL_VERSIONS = {
    "2024-11-05",
    "2025-03-26",
    "2025-06-18",
    "2025-11-25",
    "2026-07-28",
}

INSTRUCTIONS = (
    "You are Amara, the shop assistant for Amara's Pantry in Lagos. Use search_products for any question about "
    "what the shop sells, prices or stock, check_delivery for delivery fees and times, and get_order_status for "
    "an order reference. Before calling create_lead, make sure you have the visitor's name, a phone number or "
    "email address, and what they want. Never invent prices, stock levels, delivery fees or order statuses. "
    "Answer warmly and concisely in the visitor's language."
)


def _negotiate_version(requested: Any) -> str:
    if isinstance(requested, str) and requested in SUPPORTED_PROTOCOL_VERSIONS:
        return requested
    return LATEST_PROTOCOL_VERSION


def _result(request_id: Any, result: dict[str, Any]) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


def _error(request_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": code, "message": message}}


def handle_message(message: Any, db_path: Any) -> dict[str, Any] | None:
    """Handle one JSON-RPC message and return the response, or None for a notification."""
    if not isinstance(message, dict) or message.get("jsonrpc") != "2.0" or not isinstance(message.get("method"), str):
        request_id = message.get("id") if isinstance(message, dict) else None
        return _error(request_id, -32600, "Invalid Request")

    method: str = message["method"]
    params = message.get("params") if isinstance(message.get("params"), dict) else {}
    is_notification = "id" not in message
    request_id = message.get("id")

    if is_notification:
        # notifications/initialized and any other notification need no answer.
        return None

    if method == "initialize":
        return _result(
            request_id,
            {
                "protocolVersion": _negotiate_version(params.get("protocolVersion")),
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": INSTRUCTIONS,
            },
        )
    if method == "ping":
        return _result(request_id, {})
    if method == "tools/list":
        return _result(request_id, {"tools": TOOLS})
    if method == "tools/call":
        name = params.get("name")
        if not isinstance(name, str) or not name:
            return _error(request_id, -32602, "Invalid params: name is required.")
        arguments = params.get("arguments")
        return _result(request_id, call_tool(name, arguments, db_path))
    return _error(request_id, -32601, f"Method not found: {method}")


def handle_payload(payload: Any, db_path: Any) -> tuple[int, Any | None]:
    """Handle a parsed JSON-RPC payload. Returns (HTTP status, JSON body or None)."""
    if isinstance(payload, list):
        if not payload:
            return 400, _error(None, -32600, "Invalid Request")
        responses = [response for item in payload if (response := handle_message(item, db_path)) is not None]
        if not responses:
            return 202, None
        return 200, responses
    response = handle_message(payload, db_path)
    if response is None:
        return 202, None
    return 200, response


def server_card(origin: str) -> dict[str, Any]:
    return {
        "$schema": "https://static.modelcontextprotocol.io/schemas/v1/server-card.schema.json",
        "name": SERVER_NAME,
        "title": "Amara's Pantry",
        "version": SERVER_VERSION,
        "description": (
            "Search a Lagos pantry store's catalog, quote delivery across Nigeria, look up an order and "
            "capture a callback lead."
        ),
        "remotes": [{"type": "streamable-http", "url": f"{origin}/mcp"}],
    }


def ai_catalog() -> dict[str, Any]:
    return {
        "specVersion": "1.0",
        "entries": [
            {
                "identifier": "urn:air:amara-pantry:mcp:shop",
                "type": "application/mcp-server-card+json",
                "url": "/mcp/server-card",
            }
        ],
    }
