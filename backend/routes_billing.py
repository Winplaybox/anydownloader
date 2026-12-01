"""Public catalogue and authenticated v2 billing controls."""
import os
from urllib.parse import quote, urlsplit

from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, RedirectResponse
from starlette.routing import Route

from backend.routes_editor import calculate_quote
from backend.services import auth_service as auth
from backend.services.billing import checkout, entitlements, plans_catalog
from backend.security.zero_trust import rate_limit, client_ip

NO_STORE = {"Cache-Control": "no-store"}


async def catalog(request):
    return JSONResponse({"ok": True, "enabled": plans_catalog.enabled(), "offers": plans_catalog.offers()}, headers=NO_STORE)


async def quote_action(request):
    if not rate_limit("billing_quote", client_ip(request), 120, 60)[0]:
        return JSONResponse({"error": "Too many quotes."}, status_code=429, headers=NO_STORE)
    identity = entitlements.for_editor(auth.resolve_request_identity(request))
    return JSONResponse(calculate_quote(dict(request.query_params), identity), headers=NO_STORE)


async def balance(request):
    identity = entitlements.for_editor(auth.resolve_request_identity(request))
    return JSONResponse({"ok": True, "credits": identity.get("credits", 0),
                         "entitlement": identity.get("entitlement")}, headers=NO_STORE)


async def mock_payment(request):
    from backend.services import dodo_service
    if not plans_catalog.enabled() or not plans_catalog.mock_enabled() or dodo_service.DODO_API_KEY:
        return JSONResponse({"error": "Mock checkout is disabled."}, status_code=404)
    ref = request.path_params["ref"]
    if request.method == "GET":
        return HTMLResponse('<meta name="viewport" content="width=device-width"><h1>OVD test checkout</h1>'
                            '<p>No money will be charged.</p><form method="post"><button>Simulate payment</button></form>', headers=NO_STORE)
    result = checkout.apply({"type": "payment.succeeded", "data": {"payment_id": "mock_" + ref,
        "metadata": {"app": "ovd_editor_v2", "checkout_ref": ref}}}, mock=True)
    if not result.get("ok"):
        return JSONResponse({"error": "Checkout not found."}, status_code=404, headers=NO_STORE)
    local_origin = os.getenv("OVD_MOCK_FRONTEND_ORIGIN", "http://localhost:5173")
    if urlsplit(local_origin).hostname not in ("localhost", "127.0.0.1", "::1"):
        return HTMLResponse("<p>Payment simulated. Reload your local OVD dashboard.</p>", headers=NO_STORE)
    return RedirectResponse(local_origin.rstrip("/") + "/dashboard/billing", status_code=303, headers=NO_STORE)


async def subscription_action(request: Request):
    identity = auth.resolve_request_identity(request, create_guest=False)
    if not identity.get("authenticated"):
        return JSONResponse({"error": "Sign in to manage billing."}, status_code=401, headers=NO_STORE)
    if request.headers.get("content-type", "").split(";")[0].strip() != "application/json":
        return JSONResponse({"error": "Send application/json."}, status_code=415, headers=NO_STORE)
    action = request.path_params["action"]
    sub_id = request.path_params["subscription"]
    if action not in ("portal", "cancel"):
        return JSONResponse({"error": "Unknown action."}, status_code=404)
    with auth._connect() as conn:
        row = conn.execute("""SELECT i.provider_customer, s.status FROM subscriptions s
             LEFT JOIN ovd_checkout_intents i ON i.subscription_id=s.subscription_id
             WHERE s.subscription_id=? AND s.entity_type='user' AND s.entity_id=?""", (sub_id, identity["user_id"])).fetchone()
    if not row:
        return JSONResponse({"error": "Subscription not found."}, status_code=404, headers=NO_STORE)
    if sub_id.startswith("mock_") and plans_catalog.mock_enabled() and action == "cancel":
        with auth._connect(immediate=True) as conn:
            conn.execute("UPDATE subscriptions SET status='cancelled' WHERE subscription_id=?", (sub_id,))
        return JSONResponse({"ok": True, "notice": "Simulated period end."}, headers=NO_STORE)
    try:
        if action == "portal":
            if not row["provider_customer"]:
                return JSONResponse({"error": "No hosted billing account is available for this subscription."}, status_code=409, headers=NO_STORE)
            data = await checkout.provider("POST", f"/customers/{quote(row['provider_customer'], safe='')}/customer-portal/session")
            return JSONResponse({"ok": True, "url": checkout.https_link(data.get("link"))}, headers=NO_STORE)
        await checkout.provider("PATCH", f"/subscriptions/{quote(sub_id, safe='')}", {"cancel_at_next_billing_date": True})
        return JSONResponse({"ok": True, "notice": "Cancellation scheduled for the end of this billing period."}, headers=NO_STORE)
    except (RuntimeError, ValueError, OSError, checkout.httpx.HTTPError):
        return JSONResponse({"error": "The payment provider could not complete this request."}, status_code=502, headers=NO_STORE)


routes_billing = [
    Route("/api/billing/catalog", catalog), Route("/api/billing/quote", quote_action),
    Route("/api/billing/balance", balance), Route("/api/billing/mock/{ref}", mock_payment, methods=["GET", "POST"]),
    Route("/api/billing/subscriptions/{subscription}/{action}", subscription_action, methods=["POST"]),
]
