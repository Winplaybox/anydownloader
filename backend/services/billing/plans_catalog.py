"""Versioned offers kept alongside the live OVD SQLite billing ledger."""
import json
import os
import re
import time

from backend.services import auth_service as auth

MATRIX = (
    ("mini", "Mini", 49, 490, 99, 990, 8, 720, 60, "standard"),
    ("starter", "Starter", 99, 990, 149, 1490, 18, 1080, 90, "standard"),
    ("creator", "Creator", 249, 2490, 349, 3490, 50, 1080, 120, "premium"),
    ("pro", "Pro", 499, 4990, 699, 6990, 110, 2160, 180, "premium"),
    ("studio", "Studio", 999, 9990, 1299, 12990, 240, 2160, 300, "premium"),
)


def enabled():
    return os.getenv("OVD_BILLING_V2_ENABLED", "0") == "1"


def mock_enabled():
    return not auth._is_production() and os.getenv("WPB_ENABLE_MOCK_CHECKOUT") == "1"


def _seed():
    for slug, name, monthly, yearly, usd_month, usd_year, credits, res, duration, tier in MATRIX:
        for term, inr, usd in (("monthly", monthly, usd_month), ("yearly", yearly, usd_year)):
            yield dict(id=f"v2_{slug}_{term}", name=name, cadence=term, price_inr_minor=inr * 100,
                       price_usd_minor=usd, credits=credits, max_res=res, max_duration=duration, voices_tier=tier)
    yield dict(id="v2_creator_pass", name="Creator Pass", cadence="pass", price_inr_minor=149900, price_usd_minor=1999,
               credits=120, max_res=1080, max_duration=120, voices_tier="premium")
    for credits, price, usd in ((5, 29, 49), (20, 99, 149), (75, 299, 399), (220, 799, 999)):
        yield dict(id=f"v2_pack_{credits}", name=f"{credits} credits", cadence="pack", price_inr_minor=price * 100,
                   price_usd_minor=usd, credits=credits, max_res=720, max_duration=30, voices_tier="standard")


def init(conn):
    conn.execute("""CREATE TABLE IF NOT EXISTS ovd_offer_versions (
        offer_id TEXT NOT NULL, version INTEGER NOT NULL, data TEXT NOT NULL, created_at REAL NOT NULL,
        PRIMARY KEY (offer_id, version))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS ovd_billing_audit (
        id INTEGER PRIMARY KEY, actor TEXT NOT NULL, action TEXT NOT NULL, target TEXT NOT NULL, created_at REAL NOT NULL)""")
    conn.execute("""CREATE TABLE IF NOT EXISTS ovd_checkout_intents (
        id TEXT PRIMARY KEY, user_id TEXT NOT NULL, offer_id TEXT NOT NULL, version INTEGER NOT NULL,
        currency TEXT NOT NULL, product_id TEXT NOT NULL, created_at REAL NOT NULL, subscription_id TEXT UNIQUE,
        provider_customer TEXT, initial_payment TEXT UNIQUE,
        FOREIGN KEY (offer_id, version) REFERENCES ovd_offer_versions(offer_id, version))""")
    conn.execute("""CREATE TABLE IF NOT EXISTS ovd_voice_overrides (
        id TEXT PRIMARY KEY, tier TEXT NOT NULL, enabled INTEGER NOT NULL, credits INTEGER NOT NULL)""")
    conn.executemany("INSERT OR IGNORE INTO ovd_offer_versions VALUES (?,1,?,?)",
                     ((offer["id"], json.dumps(dict(offer, active=True)), time.time()) for offer in _seed()))


def product(offer, currency):
    suffix = currency.lower()
    return offer.get(f"product_{suffix}") or os.getenv(f"DODO_PRODUCT_{offer['id'].upper()}_{currency}", "")


def read(conn, offer_id, version=None):
    row = (conn.execute("SELECT * FROM ovd_offer_versions WHERE offer_id=? ORDER BY version DESC LIMIT 1", (offer_id,)) if version is None
           else conn.execute("SELECT * FROM ovd_offer_versions WHERE offer_id=? AND version=?", (offer_id, version))).fetchone()
    return dict(json.loads(row["data"]), version=row["version"]) if row else None


def offers(admin=False):
    if not admin and not enabled():
        return []
    auth._init_db()
    with auth._connect() as conn:
        rows = [read(conn, r["offer_id"]) for r in conn.execute("SELECT DISTINCT offer_id FROM ovd_offer_versions ORDER BY offer_id")]
    if admin:
        return rows
    fields = {"id", "name", "cadence", "price_inr_minor", "price_usd_minor", "credits", "max_res", "max_duration", "voices_tier", "version"}
    return [dict({k: v for k, v in row.items() if k in fields},
                 available=[c for c in ("INR", "USD") if product(row, c) or mock_enabled()])
            for row in rows if row["active"]]


def audit(conn, actor, action, target):
    conn.execute("INSERT INTO ovd_billing_audit (actor, action, target, created_at) VALUES (?,?,?,?)",
                 (actor, action, target, time.time()))


def save(body, actor):
    from backend.services.video_editor.options import RESOLUTION_PRESETS

    offer_id = body.get("id", "")
    name = body.get("name", "")
    cadence = body.get("cadence")
    if not isinstance(offer_id, str) or not re.fullmatch(r"v2_[a-z0-9_]{2,45}", offer_id):
        raise ValueError("Use a unique v2_ offer ID.")
    if not isinstance(name, str) or not name.strip() or len(name) > 80 or cadence not in ("monthly", "yearly", "pass", "pack"):
        raise ValueError("Provide a valid name and cadence.")
    offer = dict(id=offer_id, name=name.strip(), cadence=cadence, active=body.get("active") is True)
    for field, lo, hi in (("price_inr_minor", 1, 100_000_000), ("price_usd_minor", 1, 10_000_000), ("credits", 1, 100_000),
                          ("max_res", 480, 4320), ("max_duration", 1, 300)):
        value = body.get(field)
        if type(value) is not int or not lo <= value <= hi:
            raise ValueError(f"Invalid {field}.")
        offer[field] = value
    if str(offer["max_res"]) not in RESOLUTION_PRESETS:
        raise ValueError("Maximum resolution must match a render preset.")
    if body.get("voices_tier") not in ("standard", "premium"):
        raise ValueError("Invalid voice tier.")
    offer["voices_tier"] = body["voices_tier"]
    for field in ("product_inr", "product_usd"):
        value = body.get(field, "")
        if not isinstance(value, str) or value and not re.fullmatch(r"pdt_[a-zA-Z0-9_-]{3,100}", value):
            raise ValueError("Invalid Dodo product ID.")
        offer[field] = value
    auth._init_db()
    with auth._connect(immediate=True) as conn:
        existing = read(conn, offer_id)
        if existing and existing["cadence"] != cadence:
            raise ValueError("Create a new offer to change an existing cadence.")
        version = existing["version"] + 1 if existing else 1
        conn.execute("INSERT INTO ovd_offer_versions VALUES (?,?,?,?)", (offer_id, version, json.dumps(offer), time.time()))
        audit(conn, actor, "offer_version_created", f"{offer_id}:{version}")
    return dict(offer, version=version)
