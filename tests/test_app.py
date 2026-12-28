"""Tests for the FastAPI storefront and its hand-written Python MCP server."""

from __future__ import annotations

import json

import pytest
from fastapi.testclient import TestClient

from app.main import create_app


@pytest.fixture()
def client(tmp_path):
    app = create_app(db_path=tmp_path / "pantry.db")
    with TestClient(app) as test_client:
        yield test_client


def mcp(client: TestClient, payload, headers=None):
    return client.post("/mcp", json=payload, headers=headers or {})


def tool_result(response) -> dict:
    body = response.json()
    assert "result" in body, body
    assert not body["result"].get("isError"), body
    return json.loads(body["result"]["content"][0]["text"])


def test_health_and_products(client):
    assert client.get("/healthz").json() == {"status": "ok"}
    payload = client.get("/api/products").json()
    assert payload["currency"] == "NGN"
    assert len(payload["products"]) == 10
    out_of_stock = [p for p in payload["products"] if not p["in_stock"]]
    assert [p["id"] for p in out_of_stock] == ["garlic-ginger-paste"]


def test_index_embeds_chat_and_script(client):
    html = client.get("/").text
    assert "<aiconnect-chat" in html
    assert 'mcp="/mcp"' in html
    assert "aiconnect-elements" in html
    assert "data-site-key" not in html


def test_initialize_negotiates_protocol_version(client):
    response = mcp(
        client,
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "protocolVersion": "2025-06-18",
                "capabilities": {},
                "clientInfo": {"name": "pytest", "version": "1.0"},
            },
        },
    )
    assert response.status_code == 200
    result = response.json()["result"]
    assert result["protocolVersion"] == "2025-06-18"
    assert result["serverInfo"] == {"name": "amara-pantry", "version": "0.1.0"}
    assert result["capabilities"]["tools"] == {"listChanged": False}
    assert "Amara's Pantry" in result["instructions"]

    unknown = mcp(
        client,
        {"jsonrpc": "2.0", "id": 2, "method": "initialize", "params": {"protocolVersion": "1999-01-01"}},
    )
    assert unknown.json()["result"]["protocolVersion"] == "2026-07-28"


def test_notification_returns_202_without_body(client):
    response = mcp(client, {"jsonrpc": "2.0", "method": "notifications/initialized"})
    assert response.status_code == 202
    assert response.content == b""


def test_tools_list(client):
    response = mcp(client, {"jsonrpc": "2.0", "id": 3, "method": "tools/list"})
    tools = response.json()["result"]["tools"]
    assert [tool["name"] for tool in tools] == [
        "search_products",
        "check_delivery",
        "get_order_status",
        "create_lead",
    ]
    assert all(tool["inputSchema"]["type"] == "object" for tool in tools)
    assert all(tool["description"] for tool in tools)


def test_search_products_filters(client):
    all_products = tool_result(
        mcp(
            client,
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "search_products", "arguments": {}},
            },
        )
    )
    assert all_products["count"] == 10

    cheap = tool_result(
        mcp(
            client,
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {"name": "search_products", "arguments": {"max_price_ngn": 3000}},
            },
        )
    )
    assert {product["id"] for product in cheap["products"]} == {
        "black-soap",
        "suya-spice-200g",
        "plantain-chips",
        "garlic-ginger-paste",
    }

    honey = tool_result(
        mcp(
            client,
            {
                "jsonrpc": "2.0",
                "id": 6,
                "method": "tools/call",
                "params": {"name": "search_products", "arguments": {"query": "honey", "category": "pantry"}},
            },
        )
    )
    assert [product["id"] for product in honey["products"]] == ["honey-500ml"]

    none = tool_result(
        mcp(
            client,
            {
                "jsonrpc": "2.0",
                "id": 7,
                "method": "tools/call",
                "params": {"name": "search_products", "arguments": {"query": "caviar"}},
            },
        )
    )
    assert none["count"] == 0


def test_search_products_rejects_bad_category(client):
    response = mcp(
        client,
        {
            "jsonrpc": "2.0",
            "id": 8,
            "method": "tools/call",
            "params": {"name": "search_products", "arguments": {"category": "frozen"}},
        },
    )
    result = response.json()["result"]
    assert result["isError"] is True
    assert "category must be one of" in result["content"][0]["text"]


def test_check_delivery_zones_and_free_lagos_delivery(client):
    def quote(arguments):
        return tool_result(
            mcp(
                client,
                {
                    "jsonrpc": "2.0",
                    "id": 9,
                    "method": "tools/call",
                    "params": {"name": "check_delivery", "arguments": arguments},
                },
            )
        )

    ikeja = quote({"city_or_zone": "Ikeja", "order_total_ngn": 30000})
    assert ikeja["zone"] == "Lagos Mainland"
    assert ikeja["fee_ngn"] == 0
    assert ikeja["free_delivery_applied"] is True

    lekki = quote({"city_or_zone": "Lekki phase 1"})
    assert lekki["zone"] == "Lagos Island"
    assert lekki["fee_ngn"] == 2000
    assert lekki["free_delivery_applied"] is False

    abuja = quote({"city_or_zone": "Wuse, Abuja", "order_total_ngn": 50000})
    assert abuja["zone"] == "Abuja"
    assert abuja["fee_ngn"] == 4500
    assert abuja["free_delivery_applied"] is False

    other = quote({"city_or_zone": "Kano"})
    assert other["zone"] == "Other states"
    assert other["fee_ngn"] == 5500
    assert "not in our delivery table" in other["note"]


def test_order_status(client):
    def lookup(reference):
        return tool_result(
            mcp(
                client,
                {
                    "jsonrpc": "2.0",
                    "id": 10,
                    "method": "tools/call",
                    "params": {"name": "get_order_status", "arguments": {"reference": reference}},
                },
            )
        )

    found = lookup(" ap-1001 ")
    assert found["found"] is True
    assert found["status"] == "Dispatched"
    assert found["summary"].startswith("Smoked Catfish")

    missing = lookup("AP-9999")
    assert missing["found"] is False


def test_create_lead_saves_and_validates(client, tmp_path):
    created = tool_result(
        mcp(
            client,
            {
                "jsonrpc": "2.0",
                "id": 11,
                "method": "tools/call",
                "params": {
                    "name": "create_lead",
                    "arguments": {
                        "name": "Ada Obi",
                        "contact": "+234 803 123 4567",
                        "interest": "Bulk order of honey for a wedding",
                    },
                },
            },
        )
    )
    assert created["reference"] == "LD-0001"

    bad = mcp(
        client,
        {
            "jsonrpc": "2.0",
            "id": 12,
            "method": "tools/call",
            "params": {
                "name": "create_lead",
                "arguments": {"name": "Ada", "contact": "not-a-contact", "interest": "Honey"},
            },
        },
    ).json()["result"]
    assert bad["isError"] is True
    assert "phone number or an email address" in bad["content"][0]["text"]


def test_unknown_tool_and_method(client):
    unknown_tool = mcp(
        client,
        {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {"name": "delete_everything"}},
    ).json()["result"]
    assert unknown_tool["isError"] is True

    unknown_method = mcp(client, {"jsonrpc": "2.0", "id": 14, "method": "resources/list"}).json()
    assert unknown_method["error"]["code"] == -32601

    parse_error = client.post("/mcp", content=b"{not json", headers={"content-type": "application/json"})
    assert parse_error.status_code == 400
    assert parse_error.json()["error"]["code"] == -32700


def test_discovery_documents(client):
    card = client.get("/mcp/server-card")
    assert card.headers["content-type"].startswith("application/mcp-server-card+json")
    body = card.json()
    assert body["name"] == "amara-pantry"
    assert body["remotes"] == [{"type": "streamable-http", "url": "http://testserver/mcp"}]

    catalog = client.get("/.well-known/ai-catalog.json")
    assert catalog.headers["content-type"].startswith("application/ai-catalog+json")
    assert catalog.json()["entries"][0]["url"] == "/mcp/server-card"


def test_cors_preflight(client):
    preflight = client.options(
        "/mcp",
        headers={
            "Origin": "https://shop.example",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "content-type, mcp-protocol-version, mcp-session-id",
        },
    )
    assert preflight.status_code == 200
    assert preflight.headers["access-control-allow-origin"] == "*"
    assert "POST" in preflight.headers["access-control-allow-methods"]
    allowed_headers = preflight.headers["access-control-allow-headers"].lower()
    assert "mcp-protocol-version" in allowed_headers
    assert "mcp-session-id" in allowed_headers

    actual = mcp(
        client,
        {"jsonrpc": "2.0", "id": 15, "method": "ping"},
        headers={"Origin": "https://shop.example"},
    )
    assert actual.status_code == 200
    assert actual.headers["access-control-allow-origin"] == "*"
    assert "mcp-session-id" in actual.headers["access-control-expose-headers"]

    get_mcp = client.get("/mcp")
    assert get_mcp.status_code == 405
