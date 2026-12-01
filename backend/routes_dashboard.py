"""Authenticated views of OVD billing and render history."""
import os

from starlette.responses import JSONResponse
from starlette.routing import Route

from backend.services import auth_service as auth
from backend.services.video_editor import pipeline


async def dashboard(request):
    headers = {"Cache-Control": "no-store"}
    identity = auth.resolve_request_identity(request, create_guest=False)
    if not identity.get("authenticated"):
        return JSONResponse({"error": "Sign in to see your dashboard."}, status_code=401, headers=headers)
    user = identity["user_id"]
    section = request.path_params["section"]
    out = {"ok": True, "identity": identity}
    if section in ("overview", "renders"):
        with auth._connect() as conn:
            owned = {user, *(r["guest_id"] for r in conn.execute("SELECT guest_id FROM guest_sessions WHERE converted_to_user_id=?", (user,)))}
        rows = []
        for name in os.listdir(pipeline.WORK_DIR) if os.path.isdir(pipeline.WORK_DIR) else []:
            job = pipeline.load_job(name)
            if not job or job.get("client") not in owned:
                continue
            settings = job.get("settings") or {}
            rows.append(dict(id=name, status=job.get("status"), created_at=job.get("created_at") or 0,
                             resolution=settings.get("resolution"), voice=settings.get("voice"),
                             credits=(job.get("billing") or {}).get("cost")))
        out["renders"] = sorted(rows, key=lambda r: r["created_at"], reverse=True)[:(5 if section == "overview" else 100)]
    if section == "usage":
        out["ledger"] = auth.get_credit_history("user", user, limit=100)
    if section in ("overview", "billing"):
        with auth._connect() as conn:
            out["subscriptions"] = [dict(r) for r in conn.execute("""SELECT s.subscription_id,s.plan_id,s.status,
                 COALESCE(s.next_billing_at, CASE WHEN s.subscription_id GLOB 'mock_*' THEN
                 (SELECT MAX(l.ends_at) FROM ovd_credit_lots l WHERE l.payment_id=i.initial_payment) END) AS next_billing_at,
                 (i.provider_customer IS NOT NULL) AS portal FROM subscriptions s LEFT JOIN ovd_checkout_intents i
                 ON i.subscription_id=s.subscription_id WHERE s.entity_type='user' AND s.entity_id=? ORDER BY s.updated_at DESC LIMIT 50""", (user,))]
            if section == "billing":
                out["payments"] = [dict(r) for r in conn.execute("""SELECT plan_id,credits,amount_minor,currency,status,created_at
                  FROM payment_grants WHERE entity_type='user' AND entity_id=? ORDER BY created_at DESC LIMIT 100""", (user,))]
    if section not in ("overview", "renders", "usage", "billing"):
        return JSONResponse({"error": "Unknown dashboard section."}, status_code=404, headers=headers)
    return JSONResponse(out, headers=headers)


routes_dashboard = [Route("/api/dashboard/{section}", dashboard)]
