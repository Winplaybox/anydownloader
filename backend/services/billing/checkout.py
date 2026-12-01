"""V2 provider adapter. Legacy subscriptions never pass through this module."""
import time
import uuid

import httpx

from backend.services import auth_service as auth
from backend.services.billing import credit_ledger
from backend.services.billing import plans_catalog as catalog


class OfferChanged(ValueError):
    pass


async def create(plan_id, currency, identity, return_url, *, offer_version):
    from backend.services import dodo_service as dodo
    if not catalog.enabled() or not identity.get("authenticated") or currency not in ("INR", "USD"):
        raise ValueError("V2 checkout requires an account and INR or USD.")
    mock = not dodo.DODO_API_KEY and catalog.mock_enabled()
    auth._init_db()
    ref = uuid.uuid4().hex
    with auth._connect(immediate=True) as conn:
        offer = catalog.read(conn, plan_id)
        if not offer or not offer["active"]:
            raise ValueError("This offer is not available.")
        if type(offer_version) is not int or offer_version != offer["version"]:
            raise OfferChanged("This offer has changed. Review the current terms before checking out.")
        if offer["cadence"] in ("monthly", "yearly"):
            attached = conn.execute("SELECT dodo_subscription_id, plan FROM users WHERE id=?", (identity["user_id"],)).fetchone()
            existing = conn.execute("""SELECT 1 FROM ovd_checkout_intents i JOIN subscriptions s ON s.subscription_id=i.subscription_id
                  WHERE i.user_id=? AND s.status NOT IN ('cancelled','expired','failed')""", (identity["user_id"],)).fetchone()
            recent = conn.execute("""SELECT 1 FROM ovd_checkout_intents i JOIN ovd_offer_versions v ON v.offer_id=i.offer_id AND v.version=i.version
                WHERE i.user_id=? AND i.initial_payment IS NULL AND i.created_at>? AND json_extract(v.data,'$.cadence') IN ('monthly','yearly')""",
                                  (identity["user_id"], time.time() - 1800)).fetchone()
            if (attached and attached["dodo_subscription_id"] and attached["plan"] != "free") or existing or recent:
                raise ValueError("Manage or cancel your existing subscription before starting another.")
        product = catalog.product(offer, currency)
        if not mock and (not product or not dodo.DODO_API_KEY):
            raise ValueError("Checkout is not configured for this offer and currency.")
        conn.execute("""INSERT INTO ovd_checkout_intents (id,user_id,offer_id,version,currency,product_id,created_at)
                     VALUES (?,?,?,?,?,?,?)""", (ref, identity["user_id"], plan_id, offer["version"], currency, product, time.time()))
    if mock:
        return {"ok": True, "checkout_url": f"/api/billing/mock/{ref}", "mode": "sandbox"}
    dest = dodo.safe_return_url(return_url)
    data = await provider("POST", "/checkouts", {
        "billing_currency": currency, "billing": {"country": "IN" if currency == "INR" else "US"},
        "customer": {"email": identity["email"], "name": identity.get("name") or "Creator"},
        "product_cart": [{"product_id": product, "quantity": 1}], "return_url": dest,
        "metadata": {"app": "ovd_editor_v2", "checkout_ref": ref},
    })
    return {"ok": True, "checkout_url": https_link(data.get("checkout_url")), "mode": dodo.DODO_ENV}


def https_link(value):
    if not isinstance(value, str) or not value.startswith("https://"):
        raise RuntimeError("Hosted billing is not available.")
    return value


async def provider(method, path, data=None, params=None):
    from backend.services import dodo_service as dodo
    if not dodo.DODO_API_KEY:
        raise RuntimeError("Hosted billing is not configured.")
    async with httpx.AsyncClient(timeout=15) as client:
        response = await client.request(method, dodo.BASE_URL + path, json=data, params=params,
                                        headers={"Authorization": "Bearer " + dodo.DODO_API_KEY})
    response.raise_for_status()
    return response.json() if response.content else {}


def apply(event, mock=False):
    """Return None for legacy events. All v2 state and payment replay guards share one transaction."""
    from backend.services.dodo_service import _iso_to_epoch
    kind = str(event.get("type") or "")
    data = event.get("data") or {}
    metadata = data.get("metadata") or {}
    if not isinstance(metadata, dict):
        metadata = {}
    is_v2 = metadata.get("app") == "ovd_editor_v2"
    payment = str(data.get("payment_id") or "")
    sub = str(data.get("subscription_id") or "")
    subscriptions = data.get("subscription_ids")
    if not sub and isinstance(subscriptions, list) and len(subscriptions) == 1:
        sub = str(subscriptions[0])
    if not is_v2 and not sub and not (payment and kind in ("refund.succeeded", "dispute.lost")):
        return None
    auth._init_db()
    with auth._connect(immediate=True) as conn:
        ref = metadata.get("checkout_ref") if is_v2 else None
        intent = conn.execute("SELECT * FROM ovd_checkout_intents WHERE id=?", (ref,)).fetchone() if isinstance(ref, str) else None
        if intent is None and sub:
            intent = conn.execute("SELECT * FROM ovd_checkout_intents WHERE subscription_id=?", (sub,)).fetchone()
        if intent is None and payment and kind in ("refund.succeeded", "dispute.lost"):
            intent = conn.execute("""SELECT i.* FROM ovd_checkout_intents i JOIN payment_grants p
              ON p.payment_id=i.initial_payment OR p.subscription_id=i.subscription_id WHERE p.payment_id=?""", (payment,)).fetchone()
        if not intent:
            return {"ok": False, "error": "unknown_checkout", "retry": True} if is_v2 else None
        offer = catalog.read(conn, intent["offer_id"], intent["version"])
        user = intent["user_id"]
        recurring = offer["cadence"] in ("monthly", "yearly")
        if mock and recurring:
            sub = f"mock_{intent['id']}"
        if sub and (not recurring or intent["subscription_id"] not in (None, sub)):
            return {"ok": False, "error": "subscription_mismatch", "retry": True}
        if kind == "payment.succeeded":
            if not payment or recurring and not sub:
                return {"ok": False, "error": "missing_payment_reference", "retry": True}
            if conn.execute("SELECT 1 FROM payment_grants WHERE payment_id=?", (payment,)).fetchone():
                return {"ok": True, "action": "duplicate_payment"}
            charge_type = data.get("charge_type")
            if intent["initial_payment"] and (not recurring or charge_type not in ("renewal", None) and not mock):
                return {"ok": False, "error": "unexpected_repeat_checkout", "retry": True}
            currency = intent["currency"]
            price = offer[f"price_{currency.lower()}_minor"]
            total, tax = data.get("total_amount"), data.get("tax", 0)
            if not mock and (data.get("currency") != currency or type(total) is not int or
                             total != price and (type(tax) is not int or total - tax != price)):
                return {"ok": False, "error": "payment_amount_mismatch", "retry": True}
            now = time.time()
            event_at = _iso_to_epoch(event.get("timestamp")) or now
            next_billing_at = _iso_to_epoch(data.get("next_billing_date"))
            if recurring:
                if mock:
                    next_billing_at = credit_ledger.add_months(now, 12 if offer["cadence"] == "yearly" else 1)
                conn.execute("""INSERT INTO subscriptions (subscription_id,entity_type,entity_id,plan_id,status,next_billing_at,updated_at)
                  VALUES (?,'user',?,?, 'active',?,?) ON CONFLICT(subscription_id) DO UPDATE
                  SET next_billing_at=excluded.next_billing_at WHERE ? AND subscriptions.status='active'""",
                             (sub, user, offer["id"], next_billing_at, _iso_to_epoch(event.get("timestamp")) or 0, mock))
                if not next_billing_at:
                    row = conn.execute("SELECT next_billing_at FROM subscriptions WHERE subscription_id=?", (sub,)).fetchone()
                    next_billing_at = row["next_billing_at"]
            period_start = None
            if not mock and offer["cadence"] == "monthly":
                if intent["initial_payment"] or charge_type == "renewal":
                    period_start = (_iso_to_epoch(data.get("previous_billing_date"))
                                    or credit_ledger.monthly_renewal_start(conn, sub))
                else:
                    period_start = event_at
            conn.execute("""UPDATE ovd_checkout_intents SET initial_payment=COALESCE(initial_payment,?),
                subscription_id=COALESCE(subscription_id,?), provider_customer=COALESCE(provider_customer,?)
                WHERE id=?""", (payment, sub or None, (data.get("customer") or {}).get("customer_id"), intent["id"]))
            conn.execute("""INSERT INTO payment_grants (payment_id,entity_type,entity_id,plan_id,credits,subscription_id,
                  amount_minor,currency,created_at,updated_at) VALUES (?,'user',?,?,?,?,?,?,?,?)""",
                         (payment, user, offer["id"], offer["credits"], sub or None, price if mock else total, currency, event_at, now))
            credit_ledger.refresh(conn, user, now)
            credit_ledger.schedule(conn, user, payment, offer, now, next_billing_at, period_start)
            return {"ok": True, "action": "granted"}
        if kind in ("refund.succeeded", "dispute.lost") and payment and not data.get("is_partial"):
            row = conn.execute("SELECT * FROM payment_grants WHERE payment_id=? AND entity_id=?", (payment, user)).fetchone()
            if not row:
                return {"ok": False, "error": "unknown_payment", "retry": True}
            if row["status"] != "granted":
                return {"ok": True, "action": "duplicate_refund"}
            conn.execute("UPDATE payment_grants SET status='reversed:refunded',updated_at=? WHERE payment_id=?", (time.time(), payment))
            credit_ledger.reverse(conn, user, payment)
            return {"ok": True, "action": "reversed"}
        if kind.startswith("subscription.") and sub and recurring:
            event_status = kind.split(".", 1)[1]
            status = data.get("status") if event_status == "updated" else {"renewed": "active", "unpaused": "active"}.get(event_status, event_status)
            if status not in {"active", "past_due", "cancelled", "expired", "failed", "on_hold", "paused"}:
                return {"ok": True, "action": "ignored_status"}
            at = _iso_to_epoch(event.get("timestamp")) or time.time()
            conn.execute("""UPDATE ovd_checkout_intents SET subscription_id=COALESCE(subscription_id,?),
                 provider_customer=COALESCE(provider_customer,?) WHERE id=?""",
                         (sub, (data.get("customer") or {}).get("customer_id"), intent["id"]))
            next_billing_at = _iso_to_epoch(data.get("next_billing_date"))
            prior = conn.execute("SELECT next_billing_at FROM subscriptions WHERE subscription_id=?", (sub,)).fetchone()
            period_start = _iso_to_epoch(data.get("previous_billing_date"))
            if period_start is None and prior:
                period_start = prior["next_billing_at"]
            if period_start is None and kind == "subscription.active":
                period_start = 0
            updated = conn.execute("""INSERT INTO subscriptions (subscription_id,entity_type,entity_id,plan_id,status,next_billing_at,updated_at)
               VALUES (?,'user',?,?,?,?,?) ON CONFLICT(subscription_id) DO UPDATE SET status=excluded.status,
               next_billing_at=COALESCE(excluded.next_billing_at,subscriptions.next_billing_at),updated_at=excluded.updated_at
               WHERE excluded.updated_at>=subscriptions.updated_at""", (sub, user, offer["id"], status, next_billing_at, at))
            if (updated.rowcount and next_billing_at and period_start is not None and period_start < next_billing_at
                    and offer["cadence"] == "monthly" and status in ("active", "past_due")):
                credit_ledger.sync_monthly_expiry(conn, sub, next_billing_at, period_start, at)
        return {"ok": True, "action": "noted"}
