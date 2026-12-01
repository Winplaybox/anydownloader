from pathlib import Path
import shutil
import subprocess
import unittest

from starlette.testclient import TestClient

from backend.main import app
from backend.services import auth_service
from backend.services.video_editor import pipeline
from backend.utils.job_access import job_owner_matches


class TestEditorJobOwnership(unittest.TestCase):
    def test_user_can_access_own_job(self):
        self.assertTrue(job_owner_matches({"client": "user-1"}, {"user_id": "user-1"}))

    def test_guest_can_access_own_job(self):
        self.assertTrue(job_owner_matches({"client": "guest-1"}, {"guest_id": "guest-1"}))

    def test_other_user_cannot_access_job_even_from_same_ip(self):
        self.assertFalse(job_owner_matches(
            {"client": "user-1"}, {"user_id": "user-2"}, fallback_key="same-ip"
        ))

    def test_ip_fallback_only_used_without_stable_identity(self):
        self.assertTrue(job_owner_matches({"client": "ip-hash"}, {}, fallback_key="ip-hash"))
        self.assertFalse(job_owner_matches({"client": "ip-hash"}, {"guest_id": "guest-2"}, fallback_key="ip-hash"))

    def test_missing_job_owner_denies(self):
        self.assertFalse(job_owner_matches({}, {"user_id": "user-1"}))


def test_session_reconciles_guest_cookie_for_headerless_download(monkeypatch, tmp_path):
    stored_guest = "gst_" + "a" * 32
    cookie_guest = "gst_" + "b" * 32
    guests = {id_: {"guest_id": id_, "is_guest": True} for id_ in (stored_guest, cookie_guest)}
    monkeypatch.setattr(auth_service, "get_guest_session", guests.get)
    monkeypatch.setattr(pipeline, "load_job", lambda _: {"client": stored_guest, "status": "done"})
    render = tmp_path / "final.mp4"
    render.write_bytes(b"video")
    monkeypatch.setattr(pipeline, "file_path", lambda *_: str(render))
    client = TestClient(app, base_url="https://api.winplaybox.in")
    client.cookies.set("wpb_guest", cookie_guest, domain="api.winplaybox.in")
    path = "/api/editor/jobs/00000000-0000-0000-0000-000000000000/file/video"
    assert client.get(path).status_code == 404
    response = client.get("/api/auth/session", headers={"x-guest-id": stored_guest, "Origin": "https://ovd.winplaybox.in"})
    assert response.json()["identity"]["guest_id"] == stored_guest
    assert response.cookies["wpb_guest"] == stored_guest
    assert client.get(path).content == b"video"


@unittest.skipUnless(shutil.which("node"), "Node.js is required to exercise concurrent guest registration")
def test_header_and_editor_share_pending_guest_session():
    subprocess.run(
        ["node", "--input-type=module", "-e", """
            import assert from 'node:assert/strict';
            import { ensureSession, loadSession } from './src/utils/session.js';

            const store = new Map();
            globalThis.localStorage = {
              getItem: (key) => store.get(key) ?? null,
              setItem: (key, value) => store.set(key, value),
            };
            let calls = 0;
            let resolve;
            globalThis.fetch = (url, options) => {
              assert.ok(url.endsWith('/api/auth/session'));
              assert.equal(options.credentials, 'include');
              assert.equal(options.headers['x-guest-id'], undefined);
              calls++;
              return new Promise((done) => { resolve = done; });
            };
            const editor = ensureSession();
            const header = loadSession();
            assert.equal(calls, 1);
            const identity = { guest_id: 'gst_shared' };
            resolve({ ok: true, json: async () => ({ ok: true, identity }) });
            assert.deepEqual(await Promise.all([editor, header]), [identity, identity]);
            assert.equal(store.get('wpb_guest_id'), 'gst_shared');
            await ensureSession();
            assert.equal(calls, 1);
        """],
        cwd=Path(__file__).resolve().parents[1],
        check=True,
    )


if __name__ == "__main__":
    unittest.main()
