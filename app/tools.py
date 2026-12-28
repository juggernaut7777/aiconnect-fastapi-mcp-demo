"""MCP tools for Amara's Pantry: catalog search, delivery quotes, order lookup and lead capture."""

from __future__ import annotations

import json
import math
import re
from typing import Any, Callable

from . import db

CATEGORIES = ("cooking", "pantry", "protein", "snacks", "spices", "wellness")

TOOLS: list[dict[str, Any]] = [
    {
        "name": "search_products",
        "description": (
            "Find products sold by Amara's Pantry with their price in Nigerian naira (NGN), unit, stock level and "
            "description. Call this whenever a visitor asks what the shop sells, whether an item is in stock, or "
            "what something costs. Leave every argument out to list the full catalog."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "query": {
                    "type": "string",
                    "description": "Words to match against product names, descriptions and categories, such as honey or soup.",
                },
                "category": {
                    "type": "string",
                    "enum": list(CATEGORIES),
                    "description": "Only return products in this category. Leave out for every category.",
                },
                "max_price_ngn": {
                    "type": "number",
                    "minimum": 0,
                    "description": "The most a product may cost in naira. Leave out for any price.",
                },
            },
            "required": [],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "check_delivery",
        "description": (
            "Quote delivery for a city or area in Nigeria: the fee in naira and the estimated delivery window. "
            "Delivery inside Lagos is free on orders of 25,000 naira or more; pass order_total_ngn when the "
            "visitor is ordering so the free-delivery threshold is applied."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "city_or_zone": {
                    "type": "string",
                    "description": "The visitor's city, town or area, such as Ikeja, Lekki or Abuja.",
                },
                "order_total_ngn": {
                    "type": "number",
                    "minimum": 0,
                    "description": "The value of the order in naira, if the visitor is placing one.",
                },
            },
            "required": ["city_or_zone"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "get_order_status",
        "description": (
            "Look up an order's status and summary by its reference, such as AP-1001. Use this when a visitor "
            "asks where their order is or what stage it is at."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "reference": {
                    "type": "string",
                    "description": "The order reference printed on the receipt, such as AP-1001.",
                },
            },
            "required": ["reference"],
        },
        "annotations": {"readOnlyHint": True},
    },
    {
        "name": "create_lead",
        "description": (
            "Save a callback request for a visitor who wants to order, ask about a bulk order or speak to the "
            "shop owner. Only call this after the visitor has given their name, a phone number or email address, "
            "and what they are interested in. The shop team follows up within one business day."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "name": {"type": "string", "description": "The visitor's name."},
                "contact": {"type": "string", "description": "The visitor's phone number or email address."},
                "interest": {"type": "string", "description": "What the visitor wants, such as an order or a question."},
            },
            "required": ["name", "contact", "interest"],
        },
        "annotations": {"readOnlyHint": False},
    },
]

_EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")


class ToolArgumentError(ValueError):
    """An argument problem the model can read and correct in its next call."""


def _text_arg(args: dict[str, Any], key: str, *, minimum: int = 1, maximum: int = 240) -> str:
    value = args.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ToolArgumentError(f"{key} must be a non-empty string.")
    value = value.strip()
    if len(value) < minimum or len(value) > maximum:
        raise ToolArgumentError(f"{key} must be between {minimum} and {maximum} characters.")
    return value


def _amount_arg(args: dict[str, Any], key: str) -> float | None:
    value = args.get(key)
    if value is None:
        return None
    if isinstance(value, str) and value.strip() != "":
        try:
            value = float(value.strip())
        except ValueError:
            pass
    if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value):
        raise ToolArgumentError(f"{key} must be a number of naira, such as 5000, or left out. It was {json.dumps(value)}.")
    if value < 0:
        raise ToolArgumentError(f"{key} cannot be negative.")
    return float(value)


def _valid_contact(contact: str) -> bool:
    if _EMAIL_RE.match(contact):
        return True
    if not re.fullmatch(r"[+\d\s().-]+", contact):
        return False
    digits = re.sub(r"\D", "", contact)
    return 7 <= len(digits) <= 15


def search_products(args: dict[str, Any], db_path: Any) -> dict[str, Any]:
    query = ""
    if args.get("query") is not None:
        if not isinstance(args["query"], str):
            raise ToolArgumentError("query must be text.")
        query = args["query"].strip().lower()
    category = ""
    if args.get("category") is not None:
        if not isinstance(args["category"], str) or args["category"].strip().lower() not in CATEGORIES:
            raise ToolArgumentError(f"category must be one of {', '.join(CATEGORIES)}, or left out.")
        category = args["category"].strip().lower()
    max_price = _amount_arg(args, "max_price_ngn")

    connection = db.connect(db_path)
    try:
        rows = connection.execute("SELECT * FROM products ORDER BY price_ngn, name").fetchall()
    finally:
        connection.close()

    terms = [term for term in re.split(r"\s+", query) if term]
    products: list[dict[str, Any]] = []
    for row in rows:
        product = db.product_row(row)
        haystack = f"{row['name']} {row['description']} {row['category']} {row['unit']}".lower()
        if terms and not all(term in haystack for term in terms):
            continue
        if category and row["category"] != category:
            continue
        if max_price is not None and row["price_ngn"] > max_price:
            continue
        products.append(product)

    result: dict[str, Any] = {"currency": "NGN", "count": len(products), "products": products[:20]}
    if not products:
        result["message"] = "No products matched. Try a broader search or ask for a category."
    return result


def check_delivery(args: dict[str, Any], db_path: Any) -> dict[str, Any]:
    place = _text_arg(args, "city_or_zone", maximum=120)
    order_total = _amount_arg(args, "order_total_ngn")
    lowered = place.lower()

    connection = db.connect(db_path)
    try:
        zones = connection.execute("SELECT * FROM delivery_zones ORDER BY fee_ngn").fetchall()
    finally:
        connection.close()

    chosen = None
    recognised = False
    for row in zones:
        if row["zone"] == "Other states":
            continue
        aliases = [alias.strip().lower() for alias in row["aliases"].split(",") if alias.strip()]
        aliases.append(row["zone"].lower())
        if any(re.search(rf"\b{re.escape(alias)}\b", lowered) for alias in aliases):
            chosen = row
            recognised = True
            break
    if chosen is None:
        chosen = next(row for row in zones if row["zone"] == "Other states")

    fee = int(chosen["fee_ngn"])
    free_delivery = False
    if (
        recognised
        and chosen["zone"] in ("Lagos Mainland", "Lagos Island")
        and order_total is not None
        and order_total >= db.FREE_DELIVERY_LAGOS_THRESHOLD_NGN
    ):
        fee = 0
        free_delivery = True

    result: dict[str, Any] = {
        "zone": chosen["zone"],
        "city_or_area": place,
        "fee_ngn": fee,
        "fee_display": db.format_ngn(fee) if fee else "Free",
        "eta": chosen["eta"],
        "free_delivery_applied": free_delivery,
        "pickup_available": True,
        "pickup_note": "Free pickup in Yaba, Lagos by appointment.",
    }
    if order_total is not None:
        result["order_total_ngn"] = int(order_total)
    if not recognised:
        result["note"] = (
            "That city was not in our delivery table, so this is our standard nationwide rate. "
            "If you are in Lagos, share your area for a cheaper delivery fee."
        )
    return result


def get_order_status(args: dict[str, Any], db_path: Any) -> dict[str, Any]:
    reference = _text_arg(args, "reference", maximum=40).upper().replace(" ", "")
    connection = db.connect(db_path)
    try:
        row = connection.execute("SELECT * FROM orders WHERE reference = ?", (reference,)).fetchone()
    finally:
        connection.close()
    if row is None:
        return {"found": False, "reference": reference, "message": f"No order found with reference {reference}. Check the reference on your receipt."}
    return {
        "found": True,
        "reference": row["reference"],
        "status": row["status"],
        "summary": row["summary"],
        "zone": row["zone"],
        "updated_at": row["updated_at"],
    }


def create_lead(args: dict[str, Any], db_path: Any) -> dict[str, Any]:
    name = _text_arg(args, "name", minimum=2, maximum=80)
    contact = _text_arg(args, "contact", minimum=5, maximum=120)
    interest = _text_arg(args, "interest", minimum=2, maximum=240)
    if not _valid_contact(contact):
        raise ToolArgumentError("contact must be a phone number or an email address, such as 0803 123 4567 or ada@example.com.")

    connection = db.connect(db_path)
    try:
        cursor = connection.execute(
            "INSERT INTO leads (name, contact, interest, created_at) VALUES (?, ?, ?, ?)",
            (name, contact, interest, db.now_iso()),
        )
        lead_id = cursor.lastrowid
        reference = f"LD-{lead_id:04d}"
        connection.execute("UPDATE leads SET reference = ? WHERE id = ?", (reference, lead_id))
        connection.commit()
    finally:
        connection.close()

    return {
        "reference": reference,
        "name": name,
        "message": f"Lead {reference} saved. Amara's team will follow up within one business day.",
    }


TOOL_HANDLERS: dict[str, Callable[[dict[str, Any], Any], dict[str, Any]]] = {
    "search_products": search_products,
    "check_delivery": check_delivery,
    "get_order_status": get_order_status,
    "create_lead": create_lead,
}


def call_tool(name: str, arguments: dict[str, Any] | None, db_path: Any) -> dict[str, Any]:
    """Run a tool and wrap its result in an MCP CallToolResult."""
    handler = TOOL_HANDLERS.get(name)
    if handler is None:
        return {
            "isError": True,
            "content": [{"type": "text", "text": f"Unknown tool {name}. Available tools: {', '.join(TOOL_HANDLERS)}."}],
        }
    if arguments is None:
        arguments = {}
    if not isinstance(arguments, dict):
        return {"isError": True, "content": [{"type": "text", "text": "arguments must be an object."}]}
    try:
        result = handler(arguments, db_path)
    except ToolArgumentError as error:
        return {"isError": True, "content": [{"type": "text", "text": str(error)}]}
    except Exception:  # pragma: no cover - defensive boundary for the MCP client
        return {"isError": True, "content": [{"type": "text", "text": f"The {name} tool failed unexpectedly."}]}
    return {"content": [{"type": "text", "text": json.dumps(result, ensure_ascii=False)}]}
