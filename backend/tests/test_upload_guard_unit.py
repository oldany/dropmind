# ============================================================
# M1 — Unit tests for backend/upload_guard.py (stdlib only)
# Run: python3 -m unittest discover -s backend/tests -p 'test_upload_guard_unit.py'
# ============================================================

import asyncio
import os
import shutil
import sys
import tempfile
import unittest
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

import upload_guard as ug  # noqa: E402


PNG_BYTES = b"\x89PNG\r\n\x1a\n" + b"\x00" * 32
JPG_BYTES = b"\xff\xd8\xff\xe0" + b"\x00" * 32
GIF_BYTES = b"GIF89a" + b"\x00" * 32
WEBP_BYTES = b"RIFF" + b"\x00\x00\x00\x00" + b"WEBP" + b"\x00" * 32
PDF_BYTES = b"%PDF-1.4\n" + b"hello"
TXT_BYTES = b"hello world\n"


class FakeUpload:
    def __init__(self, data):
        self._data = data
        self._pos = 0
        self.max_read_requested = 0

    async def read(self, n):
        self.max_read_requested = max(self.max_read_requested, n)
        if self._pos >= len(self._data):
            return b""
        chunk = self._data[self._pos:self._pos + n]
        self._pos += len(chunk)
        return chunk


async def stream_zeros(total_bytes, chunk_size=64 * 1024):
    remaining = total_bytes
    block = b"\x00" * chunk_size
    while remaining > 0:
        n = min(chunk_size, remaining)
        remaining -= n
        yield block[:n]


class TestConstants(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(ug.DEFAULT_MAX_SHARE_BYTES, 25 * 1024 * 1024)
        self.assertEqual(ug.DEFAULT_MAX_UPLOAD_BYTES, 100 * 1024 * 1024)
        self.assertEqual(ug.DEFAULT_MAX_DIRECT_BYTES, 25 * 1024 * 1024)
        self.assertEqual(ug.DEFAULT_MIN_FREE_DISK_MB, 200)
        self.assertEqual(ug.DEFAULT_SHARE_DAILY_QUOTA_BYTES, 200 * 1024 * 1024)
        self.assertEqual(ug.CHUNK_SIZE, 64 * 1024)

    def test_share_allowlist(self):
        self.assertEqual(ug.SHARE_ALLOWED_EXTS, {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".txt"})
        self.assertTrue(ug.is_share_ext_allowed(".png"))
        self.assertFalse(ug.is_share_ext_allowed(".html"))
        self.assertFalse(ug.is_share_ext_allowed(".svg"))

    def test_ordinary_denylist(self):
        for ext in (".html", ".htm", ".svg", ".js", ".mjs", ".xml", ".exe", ".php", ".sh"):
            self.assertTrue(ug.is_ordinary_ext_denied(ext), ext)
        for ext in (".png", ".pdf", ".zip", ".txt", ".mp4", ".bin", ""):
            self.assertFalse(ug.is_ordinary_ext_denied(ext), ext)


class TestSanitize(unittest.TestCase):
    def test_traversal_and_separators(self):
        self.assertEqual(ug.sanitize_original_filename("../../etc/passwd"), "passwd")
        self.assertEqual(ug.sanitize_original_filename("C:\\dir\\evil.png"), "evil.png")
        self.assertEqual(ug.sanitize_original_filename("a/b\\c.txt"), "c.txt")

    def test_html_and_control_chars(self):
        cleaned = ug.sanitize_original_filename("<img src=x onerror=alert(1)>.png")
        self.assertEqual(cleaned, "<img src=x onerror=alert(1)>.png")  # escaped at render time, not stripped
        self.assertEqual(ug.sanitize_original_filename("ev\x01il\x7f.png"), "evil.png")

    def test_length_and_empty(self):
        self.assertEqual(len(ug.sanitize_original_filename("a" * 500)), 200)
        self.assertEqual(ug.sanitize_original_filename(""), "file")
        self.assertEqual(ug.sanitize_original_filename(None), "file")
        self.assertEqual(ug.sanitize_original_filename(".."), "file")

    def test_normalize_ext(self):
        self.assertEqual(ug.normalize_ext("Photo.PNG"), ".png")
        self.assertEqual(ug.normalize_ext("photo.html"), ".html")
        self.assertEqual(ug.normalize_ext("weird.jpg\"><script>"), "")
        self.assertEqual(ug.normalize_ext("noext"), "")


class TestMagic(unittest.TestCase):
    def test_valid_magic(self):
        cases = [(".png", PNG_BYTES), (".jpg", JPG_BYTES), (".jpeg", JPG_BYTES),
                 (".gif", GIF_BYTES), (".webp", WEBP_BYTES), (".pdf", PDF_BYTES),
                 (".txt", TXT_BYTES)]
        with tempfile.TemporaryDirectory() as d:
            for ext, data in cases:
                p = os.path.join(d, "f" + ext)
                with open(p, "wb") as f:
                    f.write(data)
                self.assertTrue(ug.verify_magic_file(p, ext), ext)

    def test_invalid_magic(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "fake.png")
            with open(p, "wb") as f:
                f.write(b"<html>not a png</html>")
            self.assertFalse(ug.verify_magic_file(p, ".png"))
            p2 = os.path.join(d, "null.txt")
            with open(p2, "wb") as f:
                f.write(b"abc\x00def")
            self.assertFalse(ug.verify_magic_file(p2, ".txt"))

    def test_unknown_ext_not_checked(self):
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "file.zip")
            with open(p, "wb") as f:
                f.write(b"PK\x03\x04anything")
            self.assertTrue(ug.verify_magic_file(p, ".zip"))


class TestRateLimiter(unittest.TestCase):
    def test_sliding_window(self):
        rl = ug.RateLimiter(3, 60)
        for i in range(3):
            ok, retry = rl.allow("ip1", now=100 + i)
            self.assertTrue(ok)
            self.assertEqual(retry, 0.0)
        ok, retry = rl.allow("ip1", now=104)
        self.assertFalse(ok)
        self.assertGreater(retry, 0)
        # other key independent
        ok, _ = rl.allow("ip2", now=104)
        self.assertTrue(ok)
        # after window expires
        ok, _ = rl.allow("ip1", now=100 + 61)
        self.assertTrue(ok)


class TestDailyQuota(unittest.TestCase):
    def test_quota(self):
        q = ug.DailyByteQuota(1000, period_seconds=86400)
        self.assertEqual(q.remaining("ip", now=10), 1000)
        q.add("ip", 400, now=10)
        self.assertEqual(q.remaining("ip", now=11), 600)
        q.add("ip", 600, now=12)
        self.assertEqual(q.remaining("ip", now=13), 0)
        # reset after period from first write
        self.assertEqual(q.remaining("ip", now=10 + 86400 + 1), 1000)
        self.assertEqual(q.remaining("other", now=13), 1000)


class TestStreaming(unittest.IsolatedAsyncioTestCase):
    async def test_save_upload_stream_success_and_chunked(self):
        with tempfile.TemporaryDirectory() as d:
            data = PNG_BYTES + b"A" * (100 * 1024)
            up = FakeUpload(data)
            tmp, size = await ug.save_upload_stream(up, d, 200 * 1024)
            self.assertEqual(size, len(data))
            self.assertLessEqual(up.max_read_requested, ug.CHUNK_SIZE)
            self.assertEqual(os.path.basename(tmp).startswith(".upload-"), True)
            with open(tmp, "rb") as fh:
                self.assertEqual(fh.read(), data)
            os.remove(tmp)

    async def test_save_upload_stream_over_limit_cleans_temp(self):
        with tempfile.TemporaryDirectory() as d:
            big = b"\x89PNG\r\n\x1a\n" + b"\x00" * (25 * 1024 * 1024)
            up = FakeUpload(big)
            with self.assertRaises(ug.UploadError) as ctx:
                await ug.save_upload_stream(up, d, ug.DEFAULT_MAX_SHARE_BYTES)
            self.assertEqual(ctx.exception.status_code, 413)
            self.assertEqual(os.listdir(d), [])
            # also 100MiB UI limit
            up2 = FakeUpload(b"\x00" * (100 * 1024 * 1024 + 1))
            with self.assertRaises(ug.UploadError) as ctx2:
                await ug.save_upload_stream(up2, d, ug.DEFAULT_MAX_UPLOAD_BYTES)
            self.assertEqual(ctx2.exception.status_code, 413)
            self.assertEqual(os.listdir(d), [])

    async def test_save_request_stream_limit_and_success(self):
        with tempfile.TemporaryDirectory() as d:
            tmp, size = await ug.save_request_stream(stream_zeros(1024), d, 2048)
            self.assertEqual(size, 1024)
            os.remove(tmp)
            with self.assertRaises(ug.UploadError) as ctx:
                await ug.save_request_stream(stream_zeros(4096), d, 2048)
            self.assertEqual(ctx.exception.status_code, 413)
            self.assertEqual(os.listdir(d), [])
            # default file-direct limit (25 MiB) enforced while streaming, no residue
            with self.assertRaises(ug.UploadError) as ctx2:
                await ug.save_request_stream(
                    stream_zeros(ug.DEFAULT_MAX_DIRECT_BYTES + 1), d, ug.DEFAULT_MAX_DIRECT_BYTES
                )
            self.assertEqual(ctx2.exception.status_code, 413)
            self.assertEqual(os.listdir(d), [])

    async def test_finalize_magic_and_atomic_replace(self):
        with tempfile.TemporaryDirectory() as d:
            bad = os.path.join(d, ".upload-bad.part")
            with open(bad, "wb") as f:
                f.write(b"not an image")
            with self.assertRaises(ug.UploadError) as ctx:
                ug.finalize_upload(bad, d, "final.png", ".png")
            self.assertEqual(ctx.exception.status_code, 415)
            self.assertEqual(os.listdir(d), [])
            good = os.path.join(d, ".upload-good.part")
            with open(good, "wb") as f:
                f.write(PNG_BYTES)
            final = ug.finalize_upload(good, d, "final.png", ".png")
            self.assertEqual(final, os.path.join(d, "final.png"))
            self.assertTrue(os.path.exists(final))
            self.assertFalse(os.path.exists(good))


class TestContentDisposition(unittest.TestCase):
    def test_inline_safe_types(self):
        for n in ("a.png", "a.jpg", "a.pdf", "a.webp"):
            self.assertEqual(ug.content_disposition(n, inline_allowed=True), "inline")
        self.assertEqual(ug.content_disposition("a.zip", inline_allowed=True).split(";")[0], "attachment")
        self.assertEqual(ug.content_disposition("a.html", inline_allowed=False).split(";")[0], "attachment")
        self.assertIn('filename="a.html"', ug.content_disposition("a.html", inline_allowed=True))


class TestDisk(unittest.TestCase):
    def test_disk_free_ok(self):
        self.assertTrue(ug.disk_free_ok("/", 0))
        self.assertTrue(ug.disk_free_ok("/tmp", 1))
        self.assertFalse(ug.disk_free_ok("/tmp", 10 ** 12))




class TestEnvInt(unittest.TestCase):
    def test_env_int_validation(self):
        os.environ["DM_TEST_INT"] = "123"
        self.assertEqual(ug.env_int("DM_TEST_INT", 5, minimum=1), 123)
        os.environ["DM_TEST_INT"] = "abc"
        self.assertEqual(ug.env_int("DM_TEST_INT", 5, minimum=1), 5)
        os.environ["DM_TEST_INT"] = "-3"
        self.assertEqual(ug.env_int("DM_TEST_INT", 5, minimum=1), 5)
        os.environ["DM_TEST_INT"] = "0"
        self.assertEqual(ug.env_int("DM_TEST_INT", 5, minimum=1), 5)
        self.assertEqual(ug.env_int("DM_TEST_INT", 5, minimum=0), 0)
        os.environ["DM_TEST_INT"] = ""
        self.assertEqual(ug.env_int("DM_TEST_INT", 5), 5)
        os.environ.pop("DM_TEST_INT", None)
        self.assertEqual(ug.env_int("DM_TEST_INT", 5), 5)


class TestTrustedProxies(unittest.TestCase):
    def test_parse_trusted_proxies(self):
        nets = ug.parse_trusted_proxies("172.18.0.0/16, 127.0.0.1/32, garbage, 10.0.0.5")
        self.assertEqual(len(nets), 3)
        self.assertEqual(ug.parse_trusted_proxies(""), [])
        self.assertEqual(ug.parse_trusted_proxies(None), [])
        self.assertEqual(ug.parse_trusted_proxies("bad,also-bad"), [])

    def test_resolve_client_ip(self):
        nets = ug.parse_trusted_proxies("172.18.0.0/16,127.0.0.1/32")
        # untrusted peer: XFF ignored (conservative)
        self.assertEqual(ug.resolve_client_ip("192.168.0.50", "1.2.3.4", nets), "192.168.0.50")
        self.assertEqual(ug.resolve_client_ip("192.168.0.50", "1.2.3.4", []), "192.168.0.50")
        # trusted peer with single XFF
        self.assertEqual(ug.resolve_client_ip("172.18.0.2", "192.168.0.77", nets), "192.168.0.77")
        # proxy chain: rightmost non-trusted valid IP wins (left spoof ignored)
        self.assertEqual(
            ug.resolve_client_ip("172.18.0.2", "1.2.3.4, 192.168.0.77, 172.18.0.2", nets),
            "192.168.0.77",
        )
        # all entries trusted -> fallback peer
        self.assertEqual(ug.resolve_client_ip("172.18.0.2", "172.18.0.5", nets), "172.18.0.2")
        # malformed entries skipped
        self.assertEqual(ug.resolve_client_ip("127.0.0.1", "garbage, 192.168.0.88", nets), "192.168.0.88")
        # no peer
        self.assertEqual(ug.resolve_client_ip("", "1.2.3.4", nets), "unknown")
        # IPv6 trusted proxy
        nets6 = ug.parse_trusted_proxies("::1/128")
        self.assertEqual(ug.resolve_client_ip("::1", "2001:db8::1", nets6), "2001:db8::1")


class TestPruningAndReserve(unittest.TestCase):
    def test_rate_limiter_prunes_stale_keys(self):
        rl = ug.RateLimiter(5, 60, max_keys=100)
        for i in range(10):
            rl.allow(f"ip{i}", now=100)
        self.assertEqual(len(rl._events), 10)
        rl.allow("fresh", now=1000)
        self.assertEqual(set(rl._events.keys()), {"fresh"})

    def test_rate_limiter_hard_cap(self):
        rl = ug.RateLimiter(5, 3600, max_keys=3)
        for i in range(10):
            rl.allow(f"ip{i}", now=100)
        self.assertLessEqual(len(rl._events), 3)
        self.assertIn("ip9", rl._events)

    def test_daily_quota_prunes_stale_buckets(self):
        q = ug.DailyByteQuota(1000, period_seconds=100, max_keys=100)
        for i in range(5):
            q.add(f"ip{i}", 10, now=0)
        self.assertEqual(len(q._buckets), 5)
        q.add("fresh", 10, now=300)
        self.assertEqual(set(q._buckets.keys()), {"fresh"})

    def test_daily_quota_hard_cap(self):
        q = ug.DailyByteQuota(1000, period_seconds=3600, max_keys=3)
        for i in range(10):
            q.add(f"ip{i}", 10, now=100)
        self.assertLessEqual(len(q._buckets), 3)
        self.assertIn("ip9", q._buckets)

    def test_daily_quota_reserve_release_atomic(self):
        q = ug.DailyByteQuota(100)
        self.assertEqual(q.reserve_up_to("ip", 60, now=1), 60)
        self.assertEqual(q.remaining("ip", now=1), 40)
        self.assertEqual(q.reserve_up_to("ip", 60, now=2), 40)
        self.assertEqual(q.reserve_up_to("ip", 60, now=3), 0)
        q.release("ip", 50, now=4)
        self.assertEqual(q.remaining("ip", now=4), 50)
        q.release("ip", 1000, now=5)
        self.assertEqual(q.remaining("ip", now=5), 100)
        # unlimited quota (0) and zero request
        q2 = ug.DailyByteQuota(0)
        self.assertEqual(q2.reserve_up_to("ip", 123), 123)
        self.assertEqual(q2.reserve_up_to("ip", 0), 0)


class TestFinalizeReplaceFailure(unittest.IsolatedAsyncioTestCase):
    async def test_os_replace_failure_cleans_temp(self):
        with tempfile.TemporaryDirectory() as d:
            tmp = os.path.join(d, ".upload-x.part")
            with open(tmp, "wb") as fh:
                fh.write(PNG_BYTES)
            with mock.patch("os.replace", side_effect=OSError("disk full")):
                with self.assertRaises(ug.UploadError) as ctx:
                    ug.finalize_upload(tmp, d, "final.png", ".png")
            self.assertEqual(ctx.exception.status_code, 500)
            self.assertEqual(os.listdir(d), [])


if __name__ == "__main__":
    unittest.main()
