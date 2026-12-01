import asyncio
import json
import logging
import os
import re

import httpx
from starlette.requests import Request
from starlette.responses import JSONResponse

try:
    from backend.security.zero_trust import client_ip, rate_limit
except ImportError:  # pragma: no cover
    from security.zero_trust import client_ip, rate_limit

logger = logging.getLogger(__name__)
ISSUES_API = "https://api.github.com/repos/winplaybox-YT/AutoClip-AI/issues"
ISSUE_URL = r"https://github\.com/winplaybox-YT/AutoClip-AI/issues/[1-9][0-9]*"
ORIGIN = r"https://(?:winplaybox\.github\.io|(?:[a-z0-9-]+\.)?winplaybox\.in)"
DESKTOP_ORIGIN = "http://127.0.0.1:8770"
MAX_BYTES = 64 * 1024
LIMITS = {"type": 10, "title": 120, "description": 4000, "steps": 2000, "expected": 1500,
          "actual": 1500, "os": 80, "version": 40, "email": 254, "website": 200}
REQUIRED = ("type", "title", "description", "os", "version")
TYPES = {"bug", "idea", "other"}


def reply(status: int, **payload) -> JSONResponse:
    return JSONResponse(payload, status_code=status, headers={"Cache-Control": "no-store"})


def feedback_fields(value):
    if not isinstance(value, dict) or value.keys() - LIMITS.keys():
        raise ValueError
    fields = {}
    for name, limit in LIMITS.items():
        field = value.get(name, "")
        if not isinstance(field, str) or len(field) > limit or "\0" in field:
            raise ValueError
        field.encode("utf-8")
        fields[name] = field.strip()
    required = REQUIRED + (("steps", "expected", "actual") if fields["type"] == "bug" else ())
    if any(not fields[name] for name in required) or fields["type"] not in TYPES:
        raise ValueError
    if "\n" in fields["title"] or "\r" in fields["title"]:
        raise ValueError
    if fields["email"] and not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", fields["email"]):
        raise ValueError
    return fields


def issue_body(fields):
    sections = []
    for key, heading in (("description", "Description"), ("steps", "Steps to reproduce"),
                         ("expected", "Expected behavior"), ("actual", "Actual behavior"),
                         ("os", "Operating system"), ("version", "App version"), ("email", "Public contact email")):
        if fields[key]:
            sections.append(f"### {heading}\n\n" + "\n".join("    " + line for line in fields[key].splitlines()))
    return "\n\n".join(sections)


async def submit_feedback(request: Request) -> JSONResponse:
    origin = request.headers.get("origin", "")
    if origin != DESKTOP_ORIGIN and not re.fullmatch(ORIGIN, origin):
        return reply(403, error="This feedback form origin is not supported.")
    if request.headers.get("content-type", "").split(";", 1)[0].lower() != "application/json":
        return reply(415, error="Send feedback as JSON.")
    token = os.environ.get("GITHUB_ISSUES_TOKEN", "").strip()
    if not token:
        return reply(503, error="Automatic feedback is not configured yet.")
    allowed, _ = await asyncio.to_thread(rate_limit, "autoclip-feedback", client_ip(request), 5, 3600)
    if not allowed:
        return reply(429, error="Too many feedback submissions. Try again later.")

    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > MAX_BYTES:
            return reply(413, error="Feedback is too large.")
        body.extend(chunk)
    try:
        fields = feedback_fields(json.loads(body))
    except (ValueError, RecursionError):
        return reply(400, error="Check the required feedback fields and their lengths.")
    if fields["website"]:
        return reply(400, error="Invalid feedback submission.")
    allowed, _ = await asyncio.to_thread(rate_limit, "autoclip-feedback-global", "all", 50, 86400)
    if not allowed:
        return reply(429, error="Too many feedback submissions. Try again later.")

    try:
        async with httpx.AsyncClient(timeout=10.0, follow_redirects=False) as client:
            result = await client.post(ISSUES_API, headers={"Authorization": f"Bearer {token}",
                                       "Accept": "application/vnd.github+json", "X-GitHub-Api-Version": "2022-11-28"},
                                       json={"title": fields["title"].replace("@", "＠"), "body": issue_body(fields),
                                             "labels": ["feedback", fields["type"]]})
        if result.status_code == 201:
            value = result.json()
            url = value.get("html_url") if isinstance(value, dict) else None
            if isinstance(url, str) and re.fullmatch(ISSUE_URL, url):
                return reply(201, url=url)
        logger.warning("GitHub feedback issue creation failed (HTTP %s)", result.status_code)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning("GitHub feedback issue creation failed (%s)", type(exc).__name__)
    return reply(502, error="GitHub could not confirm a new issue. Check the issues list before retrying.")
