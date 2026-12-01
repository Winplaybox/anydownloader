# OVD on the Hostinger VPS (KVM 2) — go-live runbook

Stack (one `docker compose`): **caddy** (TLS for `api.winplaybox.in`) → **api** (FastAPI/Starlette) →
**redis** (private, password) ← **editor-worker** (FFmpeg / Whisper / Kokoro renders). The frontend
`ovd.winplaybox.in` stays a static site and calls `https://api.winplaybox.in`.

There is no public `workers.winplaybox.in`: workers only pull jobs from Redis and need no inbound port.

## 1. DNS (Hostinger hPanel → DNS)

| Type | Name | Value |
|---|---|---|
| A | `api` | VPS IPv4 |

Leave `ovd` pointing at the current static frontend host.

## 2. One-time server setup (as root over SSH)

```sh
apt-get update && apt-get -y upgrade
curl -fsSL https://get.docker.com | sh
ufw default deny incoming && ufw allow OpenSSH && ufw allow 80/tcp && ufw allow 443/tcp && ufw allow 443/udp && ufw --force enable
git clone https://github.com/winplaybox-YT/anydownloader /opt/ovd
cd /opt/ovd
cp deploy/env.production.example .env && chmod 600 .env
nano .env        # fill every secret (one `python3 -c "import secrets;print(secrets.token_urlsafe(48))"` each)
mkdir -p cookies # optional yt-dlp cookies, read-only in the container
```

No container publishes a port except Caddy (80/443), so Docker's iptables rules cannot expose Redis or the API.

## 3. Start

```sh
docker compose up -d --build
docker compose ps                          # all healthy
curl -fsS https://api.winplaybox.in/health
curl -fsS https://api.winplaybox.in/api/editor/health   # ffmpeg:true, fonts listed, queue_mode:redis
docker compose logs -f editor-worker       # "editor worker ... started"
```

The API refuses to start in production if a required secret is missing or weak (see logs).

## 4. Google Sign-In

Google Cloud Console → Credentials → OAuth client (Web) → *Authorized JavaScript origins*:
`https://ovd.winplaybox.in`. Put the same client id in `.env` as `GOOGLE_CLIENT_ID`
(the frontend already uses `259545227984-…apps.googleusercontent.com`). The server rejects Google tokens
issued for any other client id and any unverified email.

## 5. Dodo Payments LIVE

1. Dodo dashboard → switch to **Live mode**.
2. Create the live products (plans, yearly plans, day pass, packs) and copy each `pdt_…` into
   `DODO_PRODUCT_*` in `.env`. A plan without a live id cannot be bought (the checkout says so).
3. Developer → API keys → live key → `DODO_PAYMENTS_API_KEY`.
4. Developer → Webhooks → Add endpoint `https://api.winplaybox.in/api/payments/dodo/webhook` with the events
   listed in `deploy/env.production.example`; copy the `whsec_…` into `DODO_PAYMENTS_WEBHOOK_SECRET`.
5. `docker compose up -d` to reload env, then in Dodo send a test event → API logs show
   `Dodo webhook … -> …`. A bad signature returns 401, a replay returns `duplicate`.
6. Make one real small purchase (e.g. the cheapest pack) with your own account and verify the credits,
   then refund it from Dodo and verify the credits are clawed back.

Payment rules the code enforces: credits are granted only by a verified `payment.succeeded`, exactly once per
payment id; subscription events only change plan status; refunds/disputes reverse the grant once; buying
requires a signed-in account (a guest cookie can be lost).

## 6. Integration tokens (Make.com, n8n, Colab, cron)

Never use `ADMIN_API_KEY` in an integration. Create a scoped, revocable token:

```sh
curl -s -X POST https://api.winplaybox.in/admin/ovd/service-tokens \
  -H "X-Admin-Key: $ADMIN_API_KEY" -H "Content-Type: application/json" \
  -d '{"name":"make.com dhrusa","scopes":["media:resolve","media:download"],"ttl_days":365}'
```

Use it as `X-API-Key: ovd_st_…`. Scopes: `media:resolve`, `media:download`, `media:upload`, `editor:render`,
`editor:read`, `admin:read`. List: `GET /admin/ovd/service-tokens`; revoke: `POST /admin/ovd/service-tokens/{id}/revoke`.
Signing in on OVD with a Google-verified email listed in `WPB_ADMIN_EMAILS` also counts as admin.

Other admin endpoints: `POST /admin/ovd/credits/grant` (`{"user":"email|username|id","amount":10,"reason":"…"}`),
`GET /admin/ovd/payments` (grants, webhook log, subscriptions).

## 7. Backups and updates

`deploy/backup.sh` takes a consistent online SQLite snapshot (`auth.db`, `jobs.db`, `autoclip.db`), packs a `0600` tarball + `.sha256` checksum, and optionally encrypts (AES-256 GPG) and ships it off-box using free tools (`rclone`, `rsync`, or `scp`).

**Free off-box setup (recommended: `rclone` + Google Drive 15 GB free, no billing):**

```sh
# 1. One-time on the VPS: install rclone and configure a free remote (e.g. "gdrive")
curl -fsS https://rclone.org/install.sh | sh
rclone config          # create remote named "gdrive" (credentials stay in ~/.config/rclone/rclone.conf, chmod 600)

# 2. Optional (recommended): client-side AES-256 encryption before off-box upload
install -m 600 /dev/null /root/.ovd-backup-passphrase
python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > /root/.ovd-backup-passphrase
# Store a copy of this passphrase in your password manager — without it, .gpg backups cannot be restored.

# 3. Nightly cron (fails loud if off-box upload fails or BACKUP_OFFBOX_DEST is unset)
crontab -e
# 17 3 * * * BACKUP_OFFBOX_REQUIRED=1 BACKUP_OFFBOX_DEST=gdrive:ovd-backups BACKUP_GPG_PASSPHRASE_FILE=/root/.ovd-backup-passphrase /opt/ovd/deploy/backup.sh >> /var/log/ovd-backup.log 2>&1
```

Alternative free transports: set `BACKUP_OFFBOX_MODE=rsync` or `BACKUP_OFFBOX_MODE=scp` with `BACKUP_OFFBOX_DEST=user@backup-host:/path/to/ovd-backups` (optional `BACKUP_SSH_KEY` with `chmod 600` and `BACKUP_SSH_PORT`). Never put backup credentials or passphrases in `.env` or git.

Update: `cd /opt/ovd && git pull && docker compose up -d --build`. Rollback: `git checkout <previous-sha> && docker compose up -d --build`.

Restore:
1. Verify checksum: `sha256sum -c ovd-<stamp>.tar.gz[.gpg].sha256`
2. If encrypted, decrypt: `gpg --decrypt --output ovd-<stamp>.tar.gz ovd-<stamp>.tar.gz.gpg`
3. Stop the stack, extract the `.db` files into the `ovd_data` volume (`/data/db/auth.db`, `/data/jobs/jobs.db`, `/data/jobs/autoclip/autoclip.db`), and start.

## 8. Capacity on KVM 2

Two vCPUs: one render at a time (`EDITOR_CONCURRENCY=1`), up to `EDITOR_MAX_PENDING=25` jobs queued; beyond that
uploads get a clear "busy, try again" (503) instead of piling up. Watch `docker stats`; raise concurrency only
after measuring a render's real CPU/RAM.

## 9. Other apps on this VPS

This Caddy is the only thing on ports 80/443. Other stacks (Creator Intelligence) join the `winplaybox_edge`
network that this stack creates, and get a site file in `deploy/sites/`:

```sh
cp deploy/sites/creator.caddy.example deploy/sites/creator.caddy   # after the Creator stack is up
docker compose restart caddy
```

## 10. After go-live

- Render.com service: suspend it once `api.winplaybox.in` is healthy (the keep-alive workflow is retired).
- The hourly health monitor now checks `https://api.winplaybox.in`.

## 11. OVD download worker: YouTube and Instagram

This is the standalone `pc-worker` service behind `worker.winplaybox.in`, not
the Compose editor worker. After rollout approval, configure its private
`worker.env`, not the Compose `.env`:

| Setting | Meaning |
|---|---|
| `COOKIES_FILE` | Default Netscape cookie file; use a fresh export for YouTube. |
| `INSTAGRAM_COOKIES_FILE` | Fresh signed-in Instagram Netscape cookie file; overrides the default for direct Instagram URLs only. |
| `WORKER_YOUTUBE_PLAYER_CLIENTS` | Optional comma-separated yt-dlp client names for direct YouTube URLs. Leave blank for upstream defaults; use an override only after testing against the installed yt-dlp version and the same account. |

Keep the cookie files outside web and media roots with mode `0600`. yt-dlp
rewrites its cookie jar on exit; the worker copies it per invocation so
concurrent requests and upstream cookie changes do not overwrite the export.
Re-export YouTube and Instagram cookies from a logged-in browser about every
two weeks, and sooner if you see a YouTube bot check or an Instagram login
error. Copy the fresh Netscape exports to the VPS at the configured paths,
ensure the worker user owns them, and run `chmod 600` on both files. Restart
the worker as part of the approved refresh, then smoke-test both sites. Replacing
a file at the same path is picked up on the next request without a restart;
changes to `worker.env` paths require one.

A missing or unreadable configured `COOKIES_FILE` or
`INSTAGRAM_COOKIES_FILE` is a hard failure for requests that select that
file: `/extract` and `/download` return HTTP 502 before running yt-dlp.
The worker does not retry without cookies or fall back to the default file when
the selected Instagram file cannot be read. Unset paths are optional, and an
unreadable file does not stop the service or make `/health` fail.

Use a current `yt-dlp[default]` and a supported Deno or Node runtime visible to
the service. yt-dlp prefers Deno; the worker also enables Node when on PATH.

- **YouTube bot check/429:** Test with a fresh cookie export and the JS runtime
  installed. A player override or working challenge runtime does not fix an
  upstream block on the VPS egress IP. If the block persists, use a trusted
  worker host or operator-managed network route with suitable egress and
  public-only destination filtering. Do not set an HTTP or SOCKS proxy in
  yt-dlp: it would hide the destination of redirects and media requests from
  the worker's socket guard. `YTDLP_PROXY` remains disabled.
- **Instagram connection errors:** An HTTP 400 on the worker indicates its
  initial source URL/DNS check. For a 502, use authenticated `/extract` to see
  the extractor error. If it reports a login wall or empty media response,
  try the separate Instagram export and confirm the account can view the
  exact post. If it reports DNS, TLS or timeout errors, verify DNS answers and
  IPv4/IPv6 connectivity from the worker's service environment before changing
  egress. Do not re-enable native curl impersonation, which would bypass the
  Python socket checks.

After approval and rollout, first run the worker smoke script's runtime
preflight on the VPS as the worker service user with the same PATH as the
running worker, not your SSH shell's PATH. For systemd, get the user and PID
with `systemctl show -p User -p MainPID <worker-unit>`; use the `PATH` entry
from that PID's `/proc/<pid>/environ` without printing the rest of the environment.
Substitute the actual service user, PATH and absolute paths:

```sh
sudo -u '<worker-user>' env PATH='<worker-service-PATH>' /usr/bin/python3 \
  /path/to/anydownloader/pc-worker/smoke_test.py --check-js-runtime-only
```

The preflight needs no key or URLs. It reports whether `deno --version` or
`node --version` runs; check that the version is supported by your yt-dlp release.
Then run the [worker smoke test](../pc-worker/README.md#rollout-smoke-test) once
in its default read-only mode. If real downloads are approved, rerun with
`--allow-write` once for an authorized public YouTube video and once for an
authorized public Instagram reel. Each run fetches a real signed file and
verifies that changing its 64-hex signature returns HTTP 403. Do not use
`--busy` or `--ssrf` against the public proxy. For these modes, set
`WORKER_PUBLIC_BASE_URL` on the isolated worker to its loopback listener and
use the same loopback URL for `--base-url`; non-loopback signed file URLs are
rejected before fetching.
