"""Exercise the OVD worker through the same public endpoint as its clients."""

import argparse
import http.client
import ipaddress
import json
import os
import re
import shutil
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlsplit, urlunsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener


class CheckFailed(Exception):
    pass


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def is_loopback(host):
    if host == "localhost":
        return True
    try:
        address = ipaddress.ip_address(host)
    except ValueError:
        return False
    if isinstance(address, ipaddress.IPv4Address):
        return address.is_loopback
    return address == ipaddress.IPv6Address("::1")


def endpoint(value):
    parts = urlsplit(value)
    _ = parts.port
    if (
        not parts.hostname or parts.username is not None or parts.password is not None
        or parts.fragment or (parts.scheme != "https" and not (parts.scheme == "http" and is_loopback(parts.hostname)))
    ):
        raise CheckFailed("worker and file endpoints must use HTTPS, or HTTP on loopback")
    return parts


def request(url, timeout, payload=None, key=None):
    headers = {"Content-Type": "application/json"} if payload is not None else {}
    if key is not None:
        headers["X-Worker-Key"] = key
    body = json.dumps(payload).encode() if payload is not None else None
    handlers = [NoRedirect]
    if is_loopback(urlsplit(url).hostname):
        handlers.append(ProxyHandler({}))
    try:
        return build_opener(*handlers).open(Request(url, data=body, headers=headers), timeout=timeout)
    except HTTPError as response:
        return response


def expect_status(response, status, label):
    if response.status != status:
        raise CheckFailed(f"{label}: expected HTTP {status}, got {response.status}")


def json_object(response, label):
    if response.headers.get_content_type() != "application/json":
        raise CheckFailed(f"{label}: expected application/json")
    try:
        data = json.loads(response.read(65_536))
    except (ValueError, RecursionError):
        raise CheckFailed(f"{label}: invalid JSON") from None
    if not isinstance(data, dict):
        raise CheckFailed(f"{label}: expected a JSON object")
    return data


def tamper(signed_url):
    original = endpoint(signed_url)
    params = parse_qs(original.query, keep_blank_values=True)
    signature = params.get("sig", [])
    expires = params.get("expires", [])
    if (
        not re.search(r"/download-files/[0-9a-f]{32}\.mp4$", original.path)
        or len(signature) != 1 or not re.fullmatch(r"[0-9a-f]{64}", signature[0])
        or len(expires) != 1 or not expires[0].isascii() or not expires[0].isdecimal()
    ):
        raise CheckFailed("/download: expected a signed MP4 URL with one expiry and signature")
    first = "1" if signature[0][0] == "0" else "0"
    params["sig"] = [first + signature[0][1:]]
    return urlunsplit(original._replace(query=urlencode(params, doseq=True)))


def check_busy(download_url, payload, key, timeout):
    start = Barrier(2)

    def run():
        start.wait()
        with request(download_url, timeout, payload, key) as response:
            return response.status

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = sorted(pool.map(lambda _: run(), range(2)))
    if results != [200, 429]:
        raise CheckFailed(f"busy check: expected HTTP 200 and 429, got {results}; use a slower test video")
    print("PASS concurrent /download requests: 200 and 429")


def check_ssrf(download_url, payload, key, timeout):
    targets = (
        ("loopback", "http://127.0.0.1/"),
        ("link-local metadata", "http://169.254.169.254/latest/meta-data/"),
        ("decimal loopback", "http://2130706433/"),
    )
    for label, url in targets:
        with request(download_url, timeout, {**payload, "url": url}, key) as response:
            expect_status(response, 400, f"{label} source")
            if json_object(response, f"{label} source").get("ok") is not False:
                raise CheckFailed(f"{label} source: expected ok=false")
        print(f"PASS /download rejects {label} source: 400")


def check_js_runtime():
    for runtime in ("deno", "node"):
        executable = shutil.which(runtime)
        if executable:
            try:
                result = subprocess.run(
                    [executable, "--version"], check=True, timeout=5,
                    stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                    encoding="utf-8", errors="replace",
                )
            except (OSError, subprocess.SubprocessError):
                continue
            version = result.stdout.strip().partition("\n")[0]
            print(f"PASS {runtime} runs on PATH: {version}")
            return
    raise CheckFailed("no working Deno or Node on PATH; run under the worker service's user and PATH")


def smoke(base_url, media_url, key, height, timeout, busy, ssrf, *, allow_write=False):
    base = endpoint(base_url)
    if base.query:
        raise CheckFailed("base URL must not contain a query string")
    for enabled, flag in ((busy, "--busy"), (ssrf, "--ssrf")):
        if enabled and not is_loopback(base.hostname):
            raise CheckFailed(f"{flag} is only for an isolated test worker on loopback")
        if enabled and not allow_write:
            raise CheckFailed(f"{flag} requires --allow-write")
    if allow_write and (not media_url or not key):
        raise CheckFailed("--allow-write requires --media-url/WORKER_TEST_MEDIA_URL and WORKER_KEY")
    download_url = f"{base_url}/download"
    with request(f"{base_url}/health", timeout) as response:
        expect_status(response, 200, "/health")
        if json_object(response, "/health").get("ok") is not True:
            raise CheckFailed("/health: expected ok=true")
    print("PASS /health: 200 JSON")

    with request(download_url, timeout, {}) as response:
        expect_status(response, 401, "unauthenticated /download")
    print("PASS unauthenticated /download: 401")

    invalid_url = f"{base_url}/download-files/{'0' * 32}.mp4?expires=4102444800&sig={'0' * 64}"
    with request(invalid_url, timeout) as response:
        expect_status(response, 403, "signed file route with invalid signature")
    print("PASS signed file route rejects invalid signature: 403")

    if not allow_write:
        print("SKIP download and signed-file checks that require --allow-write")
        return

    payload = {"url": media_url, "kind": "video", "height": height}
    with request(download_url, timeout, payload, key) as response:
        expect_status(response, 200, "authenticated /download")
        result = json_object(response, "/download")
    if set(result) != {"ok", "url"} or result["ok"] is not True or not isinstance(result["url"], str):
        raise CheckFailed("/download: expected exactly {ok: true, url: string}")
    signed_url = result["url"]
    if (busy or ssrf) and not is_loopback(endpoint(signed_url).hostname):
        raise CheckFailed("isolated smoke checks require a loopback signed file URL; check WORKER_PUBLIC_BASE_URL")
    tampered_url = tamper(signed_url)
    print("PASS authenticated /download: 200 {ok, url}")

    with request(signed_url, timeout) as response:
        expect_status(response, 200, "signed file")
        length = response.headers.get("Content-Length", "")
        if response.headers.get_content_type() != "video/mp4" or not length.isdecimal() or int(length) <= 0:
            raise CheckFailed("signed file: expected video/mp4 and positive Content-Length")
        received = sum(len(chunk) for chunk in iter(lambda: response.read(64 * 1024), b""))
        if received != int(length):
            raise CheckFailed("signed file: body did not match Content-Length")
    print(f"PASS signed file: 200 video/mp4 ({received} bytes)")

    with request(tampered_url, timeout) as response:
        expect_status(response, 403, "tampered signed file")
    print("PASS tampered signed file: 403")
    if ssrf:
        check_ssrf(download_url, payload, key, timeout)
    if busy:
        check_busy(download_url, payload, key, timeout)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--base-url", default=os.environ.get("WORKER_URL"))
    parser.add_argument("--media-url", default=os.environ.get("WORKER_TEST_MEDIA_URL"))
    parser.add_argument("--height", type=int, default=1080)
    parser.add_argument("--timeout", type=int, default=300, help="network timeout in seconds")
    parser.add_argument("--allow-write", action="store_true",
                        help="run a real download and verify its signed file (requires media URL and WORKER_KEY)")
    parser.add_argument("--busy", action="store_true",
                        help="send two concurrent download requests (requires loopback and --allow-write)")
    parser.add_argument("--ssrf", action="store_true",
                        help="check source rejection on an isolated loopback worker (requires --allow-write)")
    parser.add_argument("--check-js-runtime-only", action="store_true",
                        help="check Deno or Node; run under the worker service's user and PATH")
    args = parser.parse_args()
    if args.check_js_runtime_only:
        try:
            check_js_runtime()
        except CheckFailed as exc:
            print(f"FAIL {exc}", file=sys.stderr)
            return 1
        return 0

    key = os.environ.get("WORKER_KEY", "").strip()
    if not args.base_url:
        parser.error("provide --base-url or WORKER_URL")
    if args.height <= 0 or args.timeout <= 0:
        parser.error("--height and --timeout must be positive")
    try:
        smoke(
            args.base_url.strip().rstrip("/"), (args.media_url or "").strip(), key,
            args.height, args.timeout, args.busy, args.ssrf, allow_write=args.allow_write,
        )
    except CheckFailed as exc:
        print(f"FAIL {exc}", file=sys.stderr)
        return 1
    except (OSError, URLError, ValueError, http.client.HTTPException) as exc:
        print(f"FAIL transport or URL error ({type(exc).__name__})", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
