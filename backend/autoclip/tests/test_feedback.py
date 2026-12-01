import httpx
import pytest
from starlette.applications import Starlette
from starlette.testclient import TestClient

from backend.autoclip import feedback
from backend.routes_autoclip import routes_autoclip

PATH = "/api/autoclip/feedback"
WEB = {"Origin": "https://winplaybox.github.io"}
BUG = {"type": "bug", "title": "Export failed", "description": "@someone saw this",
       "steps": "Click Export", "expected": "Saved clip", "actual": "Error",
       "os": "Linux", "version": "1.0.0", "email": "reporter@example.org"}


@pytest.fixture
def gateway(monkeypatch):
    monkeypatch.setenv("GITHUB_ISSUES_TOKEN", "test-secret")
    monkeypatch.setattr(feedback, "rate_limit", lambda *args: (True, 1))
    remote = []
    upstream = {"status": 201, "url": "https://github.com/winplaybox-YT/AutoClip-AI/issues/42"}

    def github(request):
        import json
        remote.append((str(request.url), request.headers["Authorization"], json.loads(request.content)))
        return httpx.Response(upstream["status"], json={"html_url": upstream["url"]})

    client = httpx.AsyncClient
    monkeypatch.setattr(feedback.httpx, "AsyncClient", lambda **kw: client(transport=httpx.MockTransport(github), **kw))
    with TestClient(Starlette(routes=routes_autoclip)) as browser:
        yield browser, remote, upstream


def test_feedback_creates_a_labeled_issue(gateway):
    browser, remote, upstream = gateway
    response = browser.post(PATH, headers=WEB, json=BUG)
    assert response.status_code == 201
    assert response.json() == {"url": upstream["url"]}
    url, auth, body = remote.pop()
    assert (url, auth) == (feedback.ISSUES_API, "Bearer test-secret")
    assert body["labels"] == ["feedback", "bug"]
    assert body["title"] == "Export failed"
    assert "\n    @someone saw this" in body["body"]
    assert "reporter@example.org" in body["body"]
    response = browser.post(PATH, headers={"Origin": feedback.DESKTOP_ORIGIN},
                            json={"type": "idea", "title": "New layout", "description": "Add one",
                                  "os": "Mac", "version": "1.0.0"})
    assert response.status_code == 201
    assert remote.pop()[2]["labels"] == ["feedback", "idea"]


@pytest.mark.parametrize(("headers", "payload", "status"), [
    ({"Origin": "https://not-winplaybox.example"}, BUG, 403),
    (WEB, {**BUG, "website": "spam"}, 400),
    (WEB, {**BUG, "steps": " "}, 400),
    (WEB, {**BUG, "title": "x" * 121}, 400),
    (WEB, {**BUG, "description": "x" * 66000}, 413),
])
def test_rejects_invalid_feedback_before_github(gateway, headers, payload, status):
    browser, remote, _ = gateway
    assert browser.post(PATH, headers=headers, json=payload).status_code == status
    assert remote == []


def test_quota_and_missing_token_do_not_contact_github(gateway, monkeypatch):
    browser, remote, _ = gateway
    monkeypatch.setattr(feedback, "rate_limit", lambda *args: (False, 0))
    assert browser.post(PATH, headers=WEB, json=BUG).status_code == 429
    monkeypatch.delenv("GITHUB_ISSUES_TOKEN")
    assert browser.post(PATH, headers=WEB, json=BUG).status_code == 503
    assert remote == []


def test_upstream_failure_does_not_expose_details(gateway):
    browser, _, upstream = gateway
    upstream.update(status=403, url="internal")
    response = browser.post(PATH, headers=WEB, json=BUG)
    assert response.status_code == 502
    assert "internal" not in response.text
    assert "test-secret" not in response.text
