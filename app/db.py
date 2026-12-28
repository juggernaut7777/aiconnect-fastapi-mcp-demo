"""SQLite storage and seed data for the Amara's Pantry demo storefront."""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "pantry.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS products (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    category TEXT NOT NULL,
    price_ngn INTEGER NOT NULL,
    unit TEXT NOT NULL,
    stock INTEGER NOT NULL,
    description TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS delivery_zones (
    zone TEXT PRIMARY KEY,
    aliases TEXT NOT NULL,
    fee_ngn INTEGER NOT NULL,
    eta TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS orders (
    reference TEXT PRIMARY KEY,
    status TEXT NOT NULL,
    summary TEXT NOT NULL,
    zone TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    reference TEXT UNIQUE,
    name TEXT NOT NULL,
    contact TEXT NOT NULL,
    interest TEXT NOT NULL,
    created_at TEXT NOT NULL
);
"""

# Seed products are shared with the storefront cards in static/app.js via GET /api/products.
PRODUCTS: list[tuple[str, str, str, int, str, int, str]] = [
    ("catfish-1kg", "Smoked Catfish", "protein", 12500, "1 kg pack", 18, "Oven-smoked catfish from Epe, cleaned and ready for soups and stews."),
    ("honey-500ml", "Wildflower Honey", "pantry", 8000, "500 ml jar", 25, "Raw honey harvested in Jos, unfiltered and naturally crystallising."),
    ("palm-oil-1l", "Red Palm Oil", "cooking", 4200, "1 litre bottle", 40, "Fresh-pressed red palm oil with a deep colour and rich aroma."),
    ("egusi-500g", "Egusi Seeds", "cooking", 3800, "500 g bag", 30, "Stone-ground melon seeds, ready for egusi soup."),
    ("black-soap", "African Black Soap", "wellness", 3000, "2 bars", 15, "Gentle handmade black soap with shea butter and plantain ash."),
    ("suya-spice-200g", "Suya Spice Mix", "spices", 2500, "200 g pouch", 50, "Yaji-style spice blend with groundnut, ginger, paprika and clove."),
    ("zobo-leaves-500g", "Zobo Leaves", "pantry", 3200, "500 g bag", 22, "Dried hibiscus petals for a deep red, tart zobo drink."),
    ("plantain-chips", "Plantain Chips", "snacks", 2000, "Family pack", 60, "Crisp, lightly salted plantain chips fried in small batches."),
    ("crayfish-250g", "Ground Crayfish", "protein", 4500, "250 g tub", 12, "Sun-dried, finely ground crayfish from Akwa Ibom."),
    ("garlic-ginger-paste", "Garlic & Ginger Paste", "cooking", 2800, "300 g jar", 0, "Blended fresh garlic and ginger with a little sunflower oil. Restocking soon."),
]

# zone, comma-separated aliases, fee in NGN, estimated delivery window
DELIVERY_ZONES: list[tuple[str, str, int, str]] = [
    ("Lagos Mainland", "mainland,ikeja,yaba,surulere,maryland,oshodi,alimosho,agege,ikotun,okota,festac,amowo", 1500, "Same day or next day"),
    ("Lagos Island", "island,lekki,ikoyi,victoria island,vi,ajah,ikate,oniru,marina,lugbe", 2000, "Same day or next day"),
    ("Ogun State", "ogun,abeokuta,sagamu,ijebu,ota,sango", 2500, "1-2 working days"),
    ("Abuja", "abuja,fct,wuse,garki,maitama,asokoro,kubwa", 4500, "2-3 working days"),
    ("Port Harcourt", "port harcourt,ph,rivers,trans amadi,gra", 4800, "2-3 working days"),
    ("Other states", "", 5500, "3-5 working days"),
]
FREE_DELIVERY_LAGOS_THRESHOLD_NGN = 25000

ORDERS: list[tuple[str, str, str, str, str]] = [
    ("AP-1001", "Dispatched", "Smoked Catfish (1 kg) x1, Suya Spice Mix x2", "Lagos Mainland", "2026-12-27T14:20:00+01:00"),
    ("AP-1002", "Being packed", "Wildflower Honey (500 ml) x2, Red Palm Oil (1 L) x1", "Abuja", "2026-12-28T08:05:00+01:00"),
    ("AP-1003", "Delivered", "Zobo Leaves (500 g) x1, Plantain Chips x3", "Lagos Island", "2026-12-26T17:45:00+01:00"),
]


def resolve_db_path(db_path: str | os.PathLike[str] | None = None) -> Path:
    if db_path is not None:
        return Path(db_path)
    return Path(os.getenv("DATABASE_PATH", str(DEFAULT_DB_PATH)))


def connect(db_path: str | os.PathLike[str] | None = None) -> sqlite3.Connection:
    path = resolve_db_path(db_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, timeout=10)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def init_db(db_path: str | os.PathLike[str] | None = None) -> Path:
    path = resolve_db_path(db_path)
    connection = connect(path)
    try:
        connection.executescript(SCHEMA)
        connection.executemany(
            "INSERT OR IGNORE INTO products (id, name, category, price_ngn, unit, stock, description) VALUES (?, ?, ?, ?, ?, ?, ?)",
            PRODUCTS,
        )
        connection.executemany(
            "INSERT OR IGNORE INTO delivery_zones (zone, aliases, fee_ngn, eta) VALUES (?, ?, ?, ?)",
            DELIVERY_ZONES,
        )
        connection.executemany(
            "INSERT OR IGNORE INTO orders (reference, status, summary, zone, updated_at) VALUES (?, ?, ?, ?, ?)",
            ORDERS,
        )
        connection.commit()
    finally:
        connection.close()
    return path


def now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


def format_ngn(amount: int) -> str:
    return f"\u20a6{amount:,}"


def product_row(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "name": row["name"],
        "category": row["category"],
        "price_ngn": row["price_ngn"],
        "price_display": format_ngn(row["price_ngn"]),
        "unit": row["unit"],
        "stock": row["stock"],
        "in_stock": row["stock"] > 0,
        "description": row["description"],
    }
