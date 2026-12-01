# OVD Billing v2 rollout

The new catalogue is opt-in: set `OVD_BILLING_V2_ENABLED=1` only on staging until prices, product mappings, signed lifecycle events, taxes, and refunds have been verified. The existing `plan1`–`plan6` monthly/yearly plans, 24-hour pass and four top-up packs retain their existing grants and checkout path. The v2 schema is additive in the existing SQLite `auth.db` under `WPB_DATA_DIR`; no Supabase migration is needed for OVD. Back up SQLite consistently before rollout, and keep API and worker pointed at the same database and render directory.

The proposed INR catalogue runs from ₹49/month through ₹999/month, with yearly billing at ten monthly payments, a ₹1,499 Creator Pass, and ₹29/₹99/₹299/₹799 packs. USD values are independent. This matrix is provisional until the owner signs off on cost per render minute, voice and LLM costs, and taxes. Live subscriber counts and cost telemetry are not in the repository.

### Configure

- Use the existing Google OAuth client and verified `sagarsuthar530@gmail.com` OVD account for the owner console. Browser login to Google Cloud is not the same as this OVD account session. Do not change the existing production OAuth client or publishable origin as part of staging.
- In Dodo Test, create distinct fixed-price products for monthly, yearly, single-payment passes, and packs. Save each INR and USD product in **Owner billing console → Plans & prices**, or set `DODO_PRODUCT_<UPPERCASE_OFFER_ID>_INR` / `_USD`. The provider product's price and cadence must match the selected catalogue version. Use new product IDs for changed recurring prices rather than modifying old products used by active subscribers.
- Use the existing Dodo secrets and signed `/api/payments/dodo/webhook` endpoint in the correct environment. Configure payment success, subscription lifecycle, and full refund events; verify the actual payloads, total/currency and tax treatment in test mode before using LIVE. Never store API/webhook secrets in catalogue entries.
- Nonproduction with no Dodo key: set `WPB_ENABLE_MOCK_CHECKOUT=1` to enable the local confirmation page. Set `OVD_MOCK_FRONTEND_ORIGIN` if Vite is not at `http://localhost:5173`.
- The existing Redis worker remains optional locally. For persistent queuing, use the existing `EDITOR_QUEUE=redis` and `REDIS_URL` configuration (including Redis persistence and a shared render directory). Test the watermark with the deployed FFmpeg build, which must include the drawtext filter.

### Compatibility and limits

New offer versions apply to new checkouts; recorded purchases retain their original terms. Existing paid plan limits and access remain in place. The owner bypasses credit and per-user render limits, but upload and infrastructure safety limits still apply. Monthly subscription credits expire on their cycle and yearly plans release monthly lots. Pass and pack credits do not expire. A full confirmed refund removes only its unused, attributable credits. A second recurring checkout is blocked while a current subscription is active. For an interval change, cancel renewal, wait for period end, then purchase the new interval. In-place plan switching, proration, partial refund allocation, and provider invoices are not included.
