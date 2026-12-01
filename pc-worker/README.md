# OVD PC Worker

YouTube blocks Render's server IP, so YouTube downloads for the Make.com
automation run on your PC (home internet) instead.

The Telegram bot and other callers send `POST /download` with
`{"url":"…","kind":"video","height":1080}` and either `X-Worker-Key` or
`Authorization: Bearer <key>`. The worker runs yt-dlp on YouTube, Instagram,
and the existing supported platforms. It returns `{"ok":true,"url":"…"}`;
fetch that URL without the worker key. It expires after 15 minutes or when
the worker restarts. A busy worker returns HTTP 429.

## One-time setup (Windows)
1. Install Python 3.11+ (python.org, tick "Add to PATH").
2. Install ngrok: `winget install ngrok.ngrok`, sign up free at ngrok.com, then
   `ngrok config add-authtoken <your token>`.
3. ngrok dashboard → **Domains** → claim your free static domain.
4. Put this folder somewhere permanent, e.g. `C:\OVD-Worker`, with `worker.env`
   next to `start_worker.bat`. Set `NGROK_DOMAIN` in `worker.env`.
5. Double-click `start_worker.bat` (first run installs everything).

## Start with Windows
`Win + R` → `shell:startup` → create a shortcut to `start_worker.bat` there.

## Check it
Open `https://<NGROK_DOMAIN>/health` — expect `{"ok": true, ...}`.

## Serving files
Set `WORKER_PUBLIC_BASE_URL` when the public address differs from the ngrok
domain or `https://worker.winplaybox.in`. Use `http://127.0.0.1:8787` for
same-host callers. A reverse proxy must forward `/download-files/*` (including
the query string) to the worker, not serve that path from disk. Avoid logging
the query string on this route: it contains the file access signature.

The worker stores files outside the web root, in `WORKER_MEDIA_DIR` or a private
directory under the system temp directory. Do not expose it through static
hosting. The old `STATIC_*` and `OVD_API_KEY`/`OVD_BASE` settings are no longer
used by this worker. Remove any old static files after switching.
If needed, set `COOKIES_FILE` to a server-side Netscape cookie file.
`INSTAGRAM_COOKIES_FILE` overrides it for links on `instagram.com` and its
subdomains. The worker reads the configured source on each request and gives
yt-dlp a private writable copy. Never put a cookie file in the media directory
or include it in a request. See the [VPS runbook](../docs/VPS_DEPLOY.md#11-ovd-download-worker-youtube-and-instagram)
for cookie refresh, missing-file failures, YouTube runtimes, and extraction
troubleshooting.

`/download` and `/extract` reject initial URLs with non-public IPs or DNS
answers. The yt-dlp subprocess also checks DNS answers and actual Python
socket destinations, including redirects and media fetches. It runs without
proxies, local yt-dlp config or plugins, or the native curl transport, and
limits FFmpeg inputs to local files and pipes. Live streams that require
network access from FFmpeg will fail. This is not an OS network sandbox;
deny private destinations at the network boundary as defense in depth.

## PC load
One download at a time, below-normal CPU priority, ~40 MB RAM when idle.
Scratch files are removed after each download; expired results are purged every minute.

## Rollout smoke test
On the VPS, first run `smoke_test.py --check-js-runtime-only` with the
[worker service user and PATH](../docs/VPS_DEPLOY.md#11-ovd-download-worker-youtube-and-instagram).
This preflight checks that Deno or Node runs and needs no worker key or URLs.

After an approved rollout, run the read-only checks through the public proxy:

```sh
python3 pc-worker/smoke_test.py --base-url https://worker.winplaybox.in
```

The default needs no key or media URL. It checks health, unauthenticated
download rejection (401), and invalid file signature rejection (403).

For an approved real download, export `WORKER_KEY` from your secret store, and
add `--allow-write --media-url '<test video URL>'` with a small video you are
permitted to download. This creates a media file, occupies the worker's
download slot, and checks the signed file fetch and tampered signature. The
script exits nonzero on failure and does not print the key or signed URL.
`WORKER_URL` and `WORKER_TEST_MEDIA_URL` can replace the respective URL flags.

`--busy` and `--ssrf` both require `--allow-write` and a loopback base URL
(`localhost`, `127.0.0.0/8`, or `::1`). Set the isolated worker's
`WORKER_PUBLIC_BASE_URL` to its loopback listener (for example,
`http://127.0.0.1:8080` if it listens on port 8080), and use that same URL as
`--base-url`. These modes refuse non-loopback signed file URLs, and loopback
requests bypass environment proxies. On an otherwise idle local worker,
`--busy` uses a test video slow enough for two requests to overlap and expects
one 200 and one 429. On an isolated worker running the source URL guard,
`--ssrf` expects HTTP 400 for the loopback, link-local metadata, and decimal
loopback test URLs. Stub yt-dlp in this environment so no real download or
metadata request can be made if the guard is missing.
