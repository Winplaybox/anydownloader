import importlib.util
from email.message import Message
from io import BytesIO
from pathlib import Path
from urllib import request as urllib_request
from urllib.response import addinfourl

import pytest


@pytest.fixture
def smoke_script():
    path = Path(__file__).resolve().parents[1] / "pc-worker" / "smoke_test.py"
    spec = importlib.util.spec_from_file_location("pc_worker_smoke", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@pytest.fixture
def run_smoke(smoke_script, monkeypatch):
    monkeypatch.delenv("WORKER_KEY", raising=False)
    monkeypatch.delenv("WORKER_TEST_MEDIA_URL", raising=False)
    monkeypatch.setattr(smoke_script, "request", lambda *args: pytest.fail(f"unexpected request: {args[0]}"))

    def run(base, *flags, media=None, key=None):
        args = ["smoke_test.py", "--base-url", base, *flags]
        if media:
            args.extend(["--media-url", media])
        if key:
            monkeypatch.setenv("WORKER_KEY", key)
        monkeypatch.setattr(smoke_script.sys, "argv", args)
        return smoke_script.main()

    return run


def stub_requests(smoke_script, monkeypatch, base, *, signed_base=None):
    download = f"{base}/download"
    file_route = f"{base}/download-files"
    invalid = f"{file_route}/{'0' * 32}.mp4?expires=4102444800&sig={'0' * 64}"
    signed_route = f"{signed_base or base}/download-files"
    signed = f"{signed_route}/{'1' * 32}.mp4?expires=4102444800&sig={'1' * 64}"
    tampered = f"{signed_route}/{'1' * 32}.mp4?expires=4102444800&sig=0{'1' * 63}"
    calls = []

    def request(url, timeout, payload=None, key=None):
        calls.append((url, payload, key))
        status, content_type, body = {
            (f"{base}/health", None): (200, "application/json", b'{"ok": true}'),
            (download, None): (401, "application/json", b"{}"),
            (invalid, None): (403, "application/json", b"{}"),
            (download, "test-key"): (200, "application/json", f'{{"ok": true, "url": "{signed}"}}'.encode()),
            (signed, None): (200, "video/mp4", b"test video"),
            (tampered, None): (403, "application/json", b"{}"),
        }[url, key]
        response = BytesIO(body)
        response.status = status
        response.headers = Message()
        response.headers["Content-Type"] = content_type
        response.headers["Content-Length"] = str(len(body))
        return response

    monkeypatch.setattr(smoke_script, "request", request)
    expected_read_only = [(f"{base}/health", None, None), (download, {}, None), (invalid, None, None)]
    return calls, expected_read_only, signed, tampered


@pytest.mark.parametrize("configured", [False, True])
def test_default_is_read_only(smoke_script, run_smoke, monkeypatch, capsys, configured):
    base = "https://worker.example"
    calls, expected_read_only, _, _ = stub_requests(smoke_script, monkeypatch, base)
    env = {"media": "https://media.example/video", "key": "test-key"} if configured else {}
    assert run_smoke(base, **env) == 0
    assert calls == expected_read_only
    assert "SKIP download and signed-file checks that require --allow-write" in capsys.readouterr().out


def test_allow_write_runs_download_and_signed_file_checks(smoke_script, run_smoke, monkeypatch):
    base = "https://worker.example"
    media = "https://media.example/video"
    calls, expected_read_only, signed, tampered = stub_requests(smoke_script, monkeypatch, base)
    assert run_smoke(base, "--allow-write", media=media, key="test-key") == 0
    assert calls == expected_read_only + [
        (f"{base}/download", {"url": media, "kind": "video", "height": 1080}, "test-key"),
        (signed, None, None),
        (tampered, None, None),
    ]


@pytest.mark.parametrize("url", ["http://127.0.0.2:8080/health", "https://[::1]:8443/health"])
def test_loopback_requests_do_not_use_environment_proxy(smoke_script, monkeypatch, url):
    proxy = "http://proxy.example:3128"
    monkeypatch.setattr(urllib_request, "getproxies", lambda: {"http": proxy, "https": proxy})
    monkeypatch.setattr(urllib_request, "proxy_bypass", lambda _host: False)
    seen = []

    def open_request(_handler, req):
        seen.append((req.host, req.selector))
        response = addinfourl(BytesIO(), Message(), req.full_url, 200)
        response.msg = "OK"
        return response

    monkeypatch.setattr(urllib_request.HTTPHandler, "http_open", open_request)
    monkeypatch.setattr(urllib_request.HTTPSHandler, "https_open", open_request)
    with smoke_script.request(url, 1) as response:
        assert response.status == 200
    assert seen == [(urllib_request.Request(url).host, "/health")]


@pytest.mark.parametrize("base", [
    "https://worker.example", "https://127.0.0.1.example", "https://localhost.example",
    "https://128.0.0.1", "https://[::2]",
])
def test_busy_rejects_non_loopback_before_network_io(run_smoke, capsys, base):
    assert run_smoke(base, "--allow-write", "--busy", media="https://media.example/video", key="test-key") == 1
    assert "--busy is only for an isolated test worker on loopback" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--busy", "--ssrf"])
def test_loopback_post_modes_require_allow_write(run_smoke, capsys, flag):
    assert run_smoke("http://localhost:8000", flag) == 1
    assert f"{flag} requires --allow-write" in capsys.readouterr().err


@pytest.mark.parametrize("flag", ["--busy", "--ssrf"])
def test_isolated_modes_refuse_non_loopback_signed_file(
    smoke_script, run_smoke, monkeypatch, capsys, flag,
):
    base = "http://localhost:8000"
    media = "https://media.example/video"
    calls, expected_read_only, _, _ = stub_requests(
        smoke_script, monkeypatch, base, signed_base="https://worker.example",
    )
    assert run_smoke(base, "--allow-write", flag, media=media, key="test-key") == 1
    assert "isolated smoke checks require a loopback signed file URL" in capsys.readouterr().err
    assert calls == expected_read_only + [
        (f"{base}/download", {"url": media, "kind": "video", "height": 1080}, "test-key"),
    ]


@pytest.mark.parametrize("host", ["localhost", "127.0.0.1", "127.42.0.7", "[::1]"])
def test_busy_accepts_loopback_with_allow_write(smoke_script, run_smoke, monkeypatch, host):
    base = f"http://{host}:8000"
    media = "https://media.example/video"
    stub_requests(smoke_script, monkeypatch, base)
    busy_calls = []
    monkeypatch.setattr(smoke_script, "check_busy", lambda *args: busy_calls.append(args))
    assert run_smoke(base, "--allow-write", "--busy", media=media, key="test-key") == 0
    assert busy_calls == [(f"{base}/download", {"url": media, "kind": "video", "height": 1080}, "test-key", 300)]


@pytest.mark.parametrize("media,key", [(None, "test-key"), ("https://media.example/video", None)])
def test_allow_write_requires_media_and_key(run_smoke, capsys, media, key):
    assert run_smoke("https://worker.example", "--allow-write", media=media, key=key) == 1
    assert "--allow-write requires --media-url/WORKER_TEST_MEDIA_URL and WORKER_KEY" in capsys.readouterr().err


@pytest.mark.parametrize(("available", "broken", "expected"), [
    (("deno", "node"), (), "deno"),
    (("node",), (), "node"),
    (("deno", "node"), ("deno",), "node"),
    (("deno",), ("deno",), None),
    ((), (), None),
])
def test_js_runtime_only_checks_service_path_without_worker_key(smoke_script, monkeypatch, capsys, available, broken, expected):
    monkeypatch.setattr(smoke_script.sys, "argv", ["smoke_test.py", "--check-js-runtime-only"])
    monkeypatch.delenv("WORKER_KEY", raising=False)
    monkeypatch.delenv("WORKER_URL", raising=False)
    monkeypatch.delenv("WORKER_TEST_MEDIA_URL", raising=False)
    monkeypatch.setattr(smoke_script.shutil, "which", lambda name: name if name in available else None)
    monkeypatch.setattr(smoke_script, "smoke", lambda *args: pytest.fail("runtime preflight made HTTP requests"))
    invoked = []
    versions = {"deno": "deno 2.9.8", "node": "v22.23.5"}

    def run(command, *, check, timeout, stdout, stderr, encoding, errors):
        runtime, version_flag = command
        assert version_flag == "--version" and check and timeout > 0
        assert stdout == smoke_script.subprocess.PIPE
        assert stderr == smoke_script.subprocess.DEVNULL
        invoked.append(runtime)
        if runtime in broken:
            raise smoke_script.subprocess.CalledProcessError(1, command)
        version_output = f"{versions[runtime]}\n"
        if runtime == "deno":
            version_output += "v8 14.9.207.6\ntypescript 6.0.0\n"
        return smoke_script.subprocess.CompletedProcess(command, 0, stdout=version_output)

    monkeypatch.setattr(smoke_script.subprocess, "run", run)
    assert smoke_script.main() == (0 if expected else 1)
    output = capsys.readouterr()
    if expected:
        assert output.out == f"PASS {expected} runs on PATH: {versions[expected]}\n"
        assert invoked[-1] == expected
    else:
        assert "FAIL no working Deno or Node on PATH" in output.err
