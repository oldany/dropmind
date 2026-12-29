# ============================================================
# M1 — Isolated integration tests for DropMind backend (/api + /share)
# Uses DROPMIND_DATA_DIR in a temp dir; never touches real data.
# Requires: fastapi, httpx, python-multipart, pillow (temporary venv).
# Run: python -m unittest discover -s backend/tests -p 'test_m1_api.py'
# ============================================================

import os
import re
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock
from urllib.parse import parse_qs, quote, unquote, urlsplit

TMP_ROOT = tempfile.mkdtemp(prefix="dm_m1_api_")
os.environ["DROPMIND_DATA_DIR"] = TMP_ROOT
os.environ["DROPMIND_API_TOKEN"] = "test-token-m1"
os.environ["DROPMIND_MAX_SHARE_BYTES"] = str(4 * 1024)
os.environ["DROPMIND_MAX_UPLOAD_BYTES"] = str(8 * 1024)
os.environ["DROPMIND_MAX_DIRECT_BYTES"] = str(4 * 1024)
os.environ["DROPMIND_MIN_FREE_DISK_MB"] = "0"
os.environ["DROPMIND_RATE_SHARE_PER_MIN"] = "50"
os.environ["DROPMIND_RATE_SHARE_PER_HOUR"] = "200"
os.environ["DROPMIND_RATE_UPLOAD_PER_MIN"] = "50"
os.environ["DROPMIND_SHARE_DAILY_QUOTA_BYTES"] = str(6 * 1024)
os.environ["DROPMIND_TRUSTED_PROXIES"] = "127.0.0.1/32"
os.environ.pop("DROPMIND_ENABLE_DOCS", None)

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import main  # noqa: E402
from fastapi.testclient import TestClient  # noqa: E402

PNG = b"\x89PNG\r\n\x1a\n" + b"\x00" * 64
JPG = b"\xff\xd8\xff\xe0" + b"\x00" * 64
GIF = b"GIF89a" + b"\x00" * 64
WEBP = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 64
PDF = b"%PDF-1.4\nhello"
TXT = b"hello text\n"
TOKEN = "test-token-m1"


def valid_png_bytes():
    import io
    from PIL import Image
    buf = io.BytesIO()
    Image.new("RGB", (8, 8), (120, 40, 200)).save(buf, "PNG")
    return buf.getvalue()


def auth(ip="10.9.9.9"):
    return {"Authorization": f"Bearer {TOKEN}", "X-Forwarded-For": ip}


def xff(ip):
    return {"X-Forwarded-For": ip}


def db_rows(sql, params=()):
    conn = sqlite3.connect(main.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, params).fetchall()]
    finally:
        conn.close()


def attachments_files():
    return sorted(os.listdir(main.ATTACHMENTS_DIR))


def part_files():
    if not os.path.isdir(main.ATTACHMENTS_DIR):
        return []
    return [f for f in os.listdir(main.ATTACHMENTS_DIR) if f.endswith(".part")]


class TestM1Api(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        assert main.DATA_DIR == TMP_ROOT, "DATA_DIR must point to temp dir"
        cls.client = TestClient(main.app, client=("127.0.0.1", 50000))
        cls.client.__enter__()

    @classmethod
    def tearDownClass(cls):
        try:
            cls.client.__exit__(None, None, None)
        finally:
            shutil.rmtree(TMP_ROOT, ignore_errors=True)

    # ---------- docs disabled ----------
    def test_01_docs_disabled_by_default(self):
        for path in ("/docs", "/redoc", "/openapi.json"):
            r = self.client.get(path)
            self.assertEqual(r.status_code, 404, path)

    # ---------- /share valid types ----------
    def test_02_share_valid_types_allowed(self):
        cases = [
            ("photo.jpg", JPG),
            ("photo.jpeg", JPG),
            ("photo.png", PNG),
            ("photo.gif", GIF),
            ("photo.webp", WEBP),
            ("doc.pdf", PDF),
            ("note.txt", TXT),
        ]
        for idx, (name, data) in enumerate(cases):
            ip = f"10.9.1.{idx}"
            r = self.client.post(
                "/share",
                files={"file": (name, data, "application/octet-stream")},
                headers=xff(ip),
                follow_redirects=False,
            )
            self.assertEqual(r.status_code, 303, f"{name}: {r.status_code} {r.text}")
            loc = r.headers["location"]
            m = re.match(r"^/\?shared_file=([0-9a-f]{32}\.(jpg|jpeg|png|gif|webp|pdf|txt))$", loc)
            self.assertIsNotNone(m, loc)
            safe = m.group(1)
            path = os.path.join(main.ATTACHMENTS_DIR, safe)
            self.assertTrue(os.path.exists(path), path)
            with open(path, "rb") as fh:
                self.assertEqual(fh.read(), data)
            rows = db_rows("SELECT * FROM messages WHERE filename = ?", (safe,))
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["clipboard_id"], 1)
            self.assertEqual(rows[0]["text"], "")
            self.assertEqual(rows[0]["original_filename"], name)

    # ---------- /share rejected extensions ----------
    def test_03_share_rejects_disallowed_extensions(self):
        for name in ("evil.html", "evil.svg", "evil.js", "evil.exe", "evil.zip", "noext"):
            r = self.client.post(
                "/share", files={"file": (name, PNG, "image/png")}, headers=xff("10.9.2.1")
            )
            self.assertEqual(r.status_code, 415, name)
        self.assertEqual(part_files(), [])

    # ---------- magic mismatch ----------
    def test_04_magic_mismatch_rejected(self):
        before_files = attachments_files()
        before_rows = db_rows("SELECT COUNT(*) AS c FROM messages")[0]["c"]
        r = self.client.post(
            "/share",
            files={"file": ("fake.png", b"<html>not a png</html>", "image/png")},
            headers=xff("10.9.2.2"),
        )
        self.assertEqual(r.status_code, 415)
        # ordinary UI upload too
        r2 = self.client.post(
            "/api/messages/file",
            files={"file": ("fake.png", b"not a png", "image/png")},
            data={"clipboard_id": "1"},
            headers=auth("10.9.2.3"),
        )
        self.assertEqual(r2.status_code, 415)
        self.assertEqual(attachments_files(), before_files)
        self.assertEqual(db_rows("SELECT COUNT(*) AS c FROM messages")[0]["c"], before_rows)
        self.assertEqual(part_files(), [])

    # ---------- oversize limits ----------
    def test_05_share_oversize_413(self):
        before = attachments_files()
        big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (4 * 1024)
        r = self.client.post(
            "/share", files={"file": ("big.png", big, "image/png")}, headers=xff("10.9.2.4")
        )
        self.assertEqual(r.status_code, 413)
        self.assertEqual(attachments_files(), before)
        self.assertEqual(part_files(), [])

    def test_06_ui_upload_oversize_413(self):
        big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (8 * 1024)
        r = self.client.post(
            "/api/messages/file",
            files={"file": ("big.png", big, "image/png")},
            data={"clipboard_id": "1"},
            headers=auth("10.9.2.5"),
        )
        self.assertEqual(r.status_code, 413)
        self.assertEqual(part_files(), [])

    def test_07_file_direct_oversize_413(self):
        big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (4 * 1024)
        r = self.client.post(
            "/api/messages/file-direct/1",
            content=big,
            headers={**auth("10.9.2.6"), "Content-Type": "image/png", "X-Filename": "big.png"},
        )
        self.assertEqual(r.status_code, 413)
        self.assertEqual(part_files(), [])

    # ---------- text/link redirect encoded ----------
    def test_08_share_text_redirect_url_encoded(self):
        url = "https://example.com/a?b=1&c=2"
        text = "hello & 100% ok"
        r = self.client.post(
            "/share", data={"url": url, "text": text}, headers=xff("10.9.3.1"),
            follow_redirects=False,
        )
        self.assertEqual(r.status_code, 303)
        loc = r.headers["location"]
        self.assertTrue(loc.startswith("/?share="), loc)
        raw = loc[len("/?share="):]
        self.assertNotIn(" ", raw)
        parsed = parse_qs(urlsplit(loc).query)["share"][0]
        self.assertEqual(parsed, url + "\n---\n" + text)

        # GET /share has Form() params: FastAPI reads them from POST body; GET without body
        # keeps legacy behaviour (redirect to /?share=). Only POST is used by Android share target.
        r2 = self.client.post("/share", data={"title": "Hello World"}, headers=xff("10.9.3.2"), follow_redirects=False)
        self.assertEqual(r2.status_code, 303)
        self.assertEqual(parse_qs(urlsplit(r2.headers["location"]).query)["share"][0], "Hello World")

    # ---------- rate limit /share ----------
    def test_09_share_rate_limit(self):
        ip = "10.9.4.1"
        old_min = main.SHARE_RATE_LIMIT_MIN.max_events
        main.SHARE_RATE_LIMIT_MIN._events.pop(ip, None)
        main.SHARE_RATE_LIMIT_MIN.max_events = 3
        try:
            for i in range(3):
                r = self.client.post("/share", data={"title": f"t{i}"}, headers=xff(ip), follow_redirects=False)
                self.assertEqual(r.status_code, 303)
            r4 = self.client.post("/share", data={"title": "t4"}, headers=xff(ip), follow_redirects=False)
            self.assertEqual(r4.status_code, 429)
            self.assertIn("retry-after", {k.lower() for k in r4.headers})
        finally:
            main.SHARE_RATE_LIMIT_MIN.max_events = old_min

    # ---------- daily quota ----------
    def test_10_share_daily_quota(self):
        ip = "10.9.4.2"
        payload = b"\x89PNG\r\n\x1a\n" + b"\x00" * (3072 - 8)  # 3072 bytes, < 4096 max
        self.assertEqual(len(payload), 3072)
        r1 = self.client.post("/share", files={"file": ("q1.png", payload, "image/png")}, headers=xff(ip), follow_redirects=False)
        r2 = self.client.post("/share", files={"file": ("q2.png", payload, "image/png")}, headers=xff(ip), follow_redirects=False)
        self.assertEqual(r1.status_code, 303)
        self.assertEqual(r2.status_code, 303)
        r3 = self.client.post("/share", files={"file": ("q3.png", payload, "image/png")}, headers=xff(ip), follow_redirects=False)
        self.assertEqual(r3.status_code, 429)

    # ---------- disk threshold ----------
    def test_11_share_disk_threshold_507(self):
        with mock.patch.object(main.upload_guard, "disk_free_ok", return_value=False):
            r = self.client.post(
                "/share",
                files={"file": ("ok.png", PNG, "image/png")},
                headers=xff("10.9.4.3"),
            )
        self.assertEqual(r.status_code, 507)

    # ---------- UI upload valid + sanitized original ----------
    def test_12_ui_upload_valid_uuid_and_original(self):
        r = self.client.post(
            "/api/messages/file",
            files={"file": ("my photo.png", PNG, "image/png")},
            data={"clipboard_id": "1", "text": "desc"},
            headers=auth("10.9.5.1"),
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertRegex(data["filename"], r"^[0-9a-f]{32}\.png$")
        self.assertEqual(data["original_filename"], "my photo.png")
        path = os.path.join(main.ATTACHMENTS_DIR, data["filename"])
        self.assertTrue(os.path.exists(path))
        rows = db_rows("SELECT * FROM messages WHERE id = ?", (data["id"],))
        self.assertEqual(rows[0]["original_filename"], "my photo.png")
        self.assertEqual(rows[0]["filename"], data["filename"])

    def test_13_ui_upload_sanitizes_traversal(self):
        r = self.client.post(
            "/api/messages/file",
            files={"file": ("../../evil.png", PNG, "image/png")},
            data={"clipboard_id": "1"},
            headers=auth("10.9.5.2"),
        )
        self.assertEqual(r.status_code, 200, r.text)
        data = r.json()
        self.assertEqual(data["original_filename"], "evil.png")
        self.assertNotIn("..", data["filename"])

    def test_14_ui_upload_rejects_dangerous_ext(self):
        for name in ("x.html", "x.svg", "x.js", "x.exe", "x.htm"):
            r = self.client.post(
                "/api/messages/file",
                files={"file": (name, b"<html>x</html>", "text/html")},
                data={"clipboard_id": "1"},
                headers=auth("10.9.5.3"),
            )
            self.assertEqual(r.status_code, 415, name)

    # ---------- file-direct ----------
    def test_15_file_direct_valid_and_rejects(self):
        r = self.client.post(
            "/api/messages/file-direct/1",
            content=PNG,
            headers={**auth("10.9.6.1"), "Content-Type": "image/png", "X-Filename": "note.png"},
        )
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        self.assertRegex(d["filename"], r"^[0-9a-f]{32}\.png$")
        self.assertEqual(d["original_filename"], "note.png")
        self.assertTrue(os.path.exists(os.path.join(main.ATTACHMENTS_DIR, d["filename"])))

        bad_ext = self.client.post(
            "/api/messages/file-direct/1",
            content=b"<html>",
            headers={**auth("10.9.6.2"), "Content-Type": "text/html", "X-Filename": "evil.html"},
        )
        self.assertEqual(bad_ext.status_code, 415)

        bad_magic = self.client.post(
            "/api/messages/file-direct/1",
            content=b"not png",
            headers={**auth("10.9.6.3"), "Content-Type": "image/png", "X-Filename": "note.png"},
        )
        self.assertEqual(bad_magic.status_code, 415)

        no_header = self.client.post(
            "/api/messages/file-direct/1",
            content=PNG,
            headers={**auth("10.9.6.4"), "Content-Type": "image/png"},
        )
        self.assertEqual(no_header.status_code, 200, no_header.text)
        d2 = no_header.json()
        self.assertEqual(d2["original_filename"], d2["filename"])

    # ---------- DB failure rollback ----------
    def test_16_db_failure_no_orphan_file(self):
        before = attachments_files()
        with mock.patch.object(main, "get_db", side_effect=RuntimeError("db down")):
            r = self.client.post(
                "/share",
                files={"file": ("orphan.png", PNG, "image/png")},
                headers=xff("10.9.7.1"),
            )
        self.assertEqual(r.status_code, 500)
        self.assertEqual(attachments_files(), before)
        self.assertEqual(part_files(), [])

    # ---------- auth stays required on /api ----------
    def test_17_api_requires_token(self):
        self.assertEqual(self.client.get("/api/messages").status_code, 401)
        r = self.client.post(
            "/api/messages/file",
            files={"file": ("a.png", PNG, "image/png")},
            data={"clipboard_id": "1"},
        )
        self.assertEqual(r.status_code, 401)

    # ---------- legacy attachment compatibility ----------
    def test_18_legacy_attachments_compatible(self):
        legacy_png = "abcdef012345_legacy file.png"
        legacy_html = "abcdef012346_evil.html"
        with open(os.path.join(main.ATTACHMENTS_DIR, legacy_png), "wb") as f:
            f.write(valid_png_bytes())
        with open(os.path.join(main.ATTACHMENTS_DIR, legacy_html), "wb") as f:
            f.write(b"<html>legacy</html>")
        conn = sqlite3.connect(main.DB_PATH)
        now = "2026-01-01T00:00:00"
        conn.execute(
            "INSERT INTO messages (text, filename, clipboard_id, created_at, updated_at, pinned) VALUES (?,?,?,?,?,0)",
            ("", legacy_png, 1, now, now),
        )
        conn.execute(
            "INSERT INTO messages (text, filename, clipboard_id, created_at, updated_at, pinned) VALUES (?,?,?,?,?,0)",
            ("", legacy_html, 1, now, now),
        )
        conn.commit()
        conn.close()

        r = self.client.get("/api/messages?clipboard_id=1", headers=auth())
        self.assertEqual(r.status_code, 200)
        msgs = {m["filename"]: m for m in r.json()}
        self.assertEqual(msgs[legacy_png]["original_filename"], "legacy file.png")
        self.assertEqual(msgs[legacy_html]["original_filename"], "evil.html")

        # file served with headers, inline only for safe type
        r_png = self.client.get(f"/api/files/{quote(legacy_png)}?token={TOKEN}")
        self.assertEqual(r_png.status_code, 200)
        self.assertEqual(r_png.headers.get("x-content-type-options"), "nosniff")
        self.assertTrue(r_png.headers.get("content-disposition", "").startswith("inline"))

        r_html = self.client.get(f"/api/files/{quote(legacy_html)}?token={TOKEN}")
        self.assertEqual(r_html.status_code, 200)
        self.assertEqual(r_html.headers.get("x-content-type-options"), "nosniff")
        self.assertTrue(r_html.headers.get("content-disposition", "").startswith("attachment"))

        # thumbs/previews still work for legacy png (PIL installed in test venv)
        r_thumb = self.client.get(f"/api/thumbs/{quote(legacy_png)}?token={TOKEN}")
        self.assertEqual(r_thumb.status_code, 200)
        self.assertEqual(r_thumb.headers.get("x-content-type-options"), "nosniff")
        r_prev = self.client.get(f"/api/previews/{quote(legacy_png)}?token={TOKEN}")
        self.assertEqual(r_prev.status_code, 200)

    # ---------- existing CRUD ----------
    def test_19_crud_regression(self):
        r = self.client.post(
            "/api/messages", json={"text": "hello crud", "clipboard_id": 1}, headers=auth()
        )
        self.assertEqual(r.status_code, 200, r.text)
        msg_id = r.json()["id"]
        r2 = self.client.get("/api/messages?clipboard_id=1", headers=auth())
        self.assertEqual(r2.status_code, 200)
        self.assertTrue(any(m["id"] == msg_id for m in r2.json()))
        r3 = self.client.post(f"/api/messages/{msg_id}/pin?pinned=true", headers=auth())
        self.assertEqual(r3.status_code, 200)
        r4 = self.client.delete(f"/api/messages/{msg_id}", headers=auth())
        self.assertEqual(r4.status_code, 200)
        r5 = self.client.get("/api/clipboards", headers=auth())
        self.assertEqual(r5.status_code, 200)

    # ---------- upload 100MiB default constant verified via subprocess ----------
    def _run_default_subprocess(self, extra_env=None):
        code = (
            "import os,sys,json;"
            "os.environ['DROPMIND_DATA_DIR']=%r;"
            "os.environ['DROPMIND_API_TOKEN']='x';"
            "[os.environ.pop(k,None) for k in list(os.environ) if k.startswith('DROPMIND_') and k not in ('DROPMIND_DATA_DIR','DROPMIND_API_TOKEN')];"
            "os.environ.update(%r);"
            "sys.path.insert(0,%r);"
            "import main;"
            "print(json.dumps({'share':main.MAX_SHARE_BYTES,'upload':main.MAX_UPLOAD_BYTES,"
            "'direct':main.MAX_DIRECT_BYTES,'disk':main.MIN_FREE_DISK_MB,'docs':main.ENABLE_DOCS,"
            "'docs_url':main.app.docs_url,'rmin':main.SHARE_RATE_LIMIT_MIN.max_events,"
            "'rhour':main.SHARE_RATE_LIMIT_HOUR.max_events,'rupload':main.UPLOAD_RATE_LIMIT_MIN.max_events,"
            "'quota':main.SHARE_DAILY_QUOTA.max_bytes,'trusted':len(main.TRUSTED_PROXY_NETS)}))"
        ) % (
            tempfile.mkdtemp(prefix="dm_m1_def_"),
            extra_env or {},
            str(Path(__file__).resolve().parents[1]),
        )
        out = subprocess.check_output([sys.executable, "-c", code], text=True)
        import json as _json
        return _json.loads(out.strip().splitlines()[-1])

    def test_20_default_env_values_and_docs(self):
        d = self._run_default_subprocess()
        self.assertEqual(d["share"], 25 * 1024 * 1024)
        self.assertEqual(d["upload"], 100 * 1024 * 1024)
        self.assertEqual(d["direct"], 25 * 1024 * 1024)
        self.assertEqual(d["disk"], 200)
        self.assertFalse(d["docs"])
        self.assertIsNone(d["docs_url"])
        self.assertEqual(d["rmin"], 10)
        self.assertEqual(d["rhour"], 60)
        self.assertEqual(d["rupload"], 30)
        self.assertEqual(d["quota"], 200 * 1024 * 1024)
        self.assertEqual(d["trusted"], 0)

    def test_21_malformed_env_falls_back_to_safe_defaults(self):
        d = self._run_default_subprocess({
            "DROPMIND_MAX_SHARE_BYTES": "oops",
            "DROPMIND_MAX_UPLOAD_BYTES": "-5",
            "DROPMIND_RATE_SHARE_PER_MIN": "notanumber",
            "DROPMIND_RATE_SHARE_PER_HOUR": "-1",
            "DROPMIND_RATE_UPLOAD_PER_MIN": "0",
            "DROPMIND_MIN_FREE_DISK_MB": "-200",
            "DROPMIND_SHARE_DAILY_QUOTA_BYTES": "-10",
            "DROPMIND_TRUSTED_PROXIES": "not-a-cidr,also-bad",
        })
        self.assertEqual(d["share"], 25 * 1024 * 1024)
        self.assertEqual(d["upload"], 100 * 1024 * 1024)
        self.assertEqual(d["direct"], 25 * 1024 * 1024)
        self.assertEqual(d["disk"], 200)
        self.assertEqual(d["rmin"], 10)
        self.assertEqual(d["rhour"], 60)
        self.assertEqual(d["rupload"], 30)
        self.assertEqual(d["quota"], 200 * 1024 * 1024)
        self.assertEqual(d["trusted"], 0)

    def test_22_commit_failure_removes_file_no_record(self):
        import sqlite3 as _sqlite3

        class FailCommitConn:
            def __init__(self, real):
                self._real = real
            def execute(self, *a, **k):
                return self._real.execute(*a, **k)
            def commit(self):
                raise RuntimeError("commit failed")
            def close(self):
                self._real.close()

        before_files = attachments_files()
        before_count = db_rows("SELECT COUNT(*) AS c FROM messages")[0]["c"]
        with mock.patch.object(
            main, "get_db", side_effect=lambda: FailCommitConn(_sqlite3.connect(main.DB_PATH))
        ):
            r = self.client.post(
                "/api/messages/file",
                files={"file": ("commitfail.png", valid_png_bytes(), "image/png")},
                data={"clipboard_id": "1"},
                headers=auth("10.9.8.1"),
            )
        self.assertEqual(r.status_code, 500)
        self.assertEqual(attachments_files(), before_files)
        self.assertEqual(db_rows("SELECT COUNT(*) AS c FROM messages")[0]["c"], before_count)

    def test_23_close_failure_after_commit_keeps_record_and_file(self):
        import sqlite3 as _sqlite3

        class FailCloseConn:
            def __init__(self, real):
                self._real = real
            def execute(self, *a, **k):
                return self._real.execute(*a, **k)
            def commit(self):
                self._real.commit()
            def close(self):
                self._real.close()
                raise RuntimeError("close failed")

        with mock.patch.object(
            main, "get_db", side_effect=lambda: FailCloseConn(_sqlite3.connect(main.DB_PATH))
        ):
            r = self.client.post(
                "/api/messages/file",
                files={"file": ("closefail.png", valid_png_bytes(), "image/png")},
                data={"clipboard_id": "1"},
                headers=auth("10.9.8.2"),
            )
        self.assertEqual(r.status_code, 200, r.text)
        d = r.json()
        rows = db_rows("SELECT * FROM messages WHERE id = ?", (d["id"],))
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["original_filename"], "closefail.png")
        self.assertTrue(os.path.exists(os.path.join(main.ATTACHMENTS_DIR, d["filename"])))

    def test_24_share_commit_failure_rolls_back_file_and_quota(self):
        import sqlite3 as _sqlite3

        class FailCommitConn:
            def __init__(self, real):
                self._real = real
            def execute(self, *a, **k):
                return self._real.execute(*a, **k)
            def commit(self):
                raise RuntimeError("commit failed")
            def close(self):
                self._real.close()

        ip = "10.9.9.9"
        payload = b"\x89PNG\r\n\x1a\n" + b"\x00" * (3072 - 8)
        before_files = attachments_files()
        before_count = db_rows("SELECT COUNT(*) AS c FROM messages")[0]["c"]
        with mock.patch.object(
            main, "get_db", side_effect=lambda: FailCommitConn(_sqlite3.connect(main.DB_PATH))
        ):
            r = self.client.post(
                "/share",
                files={"file": ("failshare.png", payload, "image/png")},
                headers=xff(ip),
                follow_redirects=False,
            )
        self.assertEqual(r.status_code, 500)
        self.assertEqual(attachments_files(), before_files)
        self.assertEqual(part_files(), [])
        self.assertEqual(db_rows("SELECT COUNT(*) AS c FROM messages")[0]["c"], before_count)
        # Reserved quota must have been released: two 3072-byte uploads still fit (6144 total)
        ok1 = self.client.post("/share", files={"file": ("ok1.png", payload, "image/png")}, headers=xff(ip), follow_redirects=False)
        ok2 = self.client.post("/share", files={"file": ("ok2.png", payload, "image/png")}, headers=xff(ip), follow_redirects=False)
        over = self.client.post("/share", files={"file": ("ok3.png", payload, "image/png")}, headers=xff(ip), follow_redirects=False)
        self.assertEqual(ok1.status_code, 303)
        self.assertEqual(ok2.status_code, 303)
        self.assertEqual(over.status_code, 429)


if __name__ == "__main__":
    unittest.main()
