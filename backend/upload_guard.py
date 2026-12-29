# ============================================================
# DropMind Backend — Upload Guard helpers (stdlib-only)
# ------------------------------------------------------------
# Streaming upload limits, extension policy, magic byte checks,
# filename sanitization, rate limiting and daily byte quota.
# ============================================================

import ipaddress
import os
import re
import shutil
import threading
import time
import uuid
from collections import defaultdict, deque

CHUNK_SIZE = 64 * 1024

# Defaults (override via env in main.py)
DEFAULT_MAX_SHARE_BYTES = 25 * 1024 * 1024      # 25 MiB (Android share)
DEFAULT_MAX_UPLOAD_BYTES = 100 * 1024 * 1024    # 100 MiB (UI upload)
DEFAULT_MAX_DIRECT_BYTES = 25 * 1024 * 1024     # 25 MiB (file-direct)
DEFAULT_MIN_FREE_DISK_MB = 200
DEFAULT_SHARE_DAILY_QUOTA_BYTES = 200 * 1024 * 1024  # 200 MiB/IP/day

# Strict allowlist for Android /share (aligned with manifest share_target)
SHARE_ALLOWED_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".txt"}

# Denylist for ordinary uploads (keep max compatibility, block active/executable types)
ORDINARY_DENY_EXTS = {
    # active web content
    ".html", ".htm", ".xhtml", ".xht", ".shtml", ".shtm", ".mhtml", ".mht",
    ".svg", ".svgz", ".xml", ".xsl", ".xslt",
    # scripts / executables
    ".js", ".mjs", ".cjs", ".jse", ".swf", ".wasm",
    ".php", ".phtml", ".php3", ".php4", ".php5", ".phar",
    ".exe", ".dll", ".bat", ".cmd", ".com", ".scr", ".pif",
    ".ps1", ".vbs", ".vbe", ".wsf", ".hta", ".jar", ".msi", ".reg", ".lnk",
    ".sh", ".bash", ".zsh", ".pl", ".py", ".rb",
}

SAFE_EXT_RE = re.compile(r"^\.[a-z0-9]{1,10}$")

INLINE_SAFE_EXTS = {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf"}


class UploadError(Exception):
    def __init__(self, status_code, detail):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def env_int(name, default, minimum=None):
    """Parse integer env var; malformed/out-of-range values fall back to default."""
    raw = os.environ.get(name)
    if raw is None or str(raw).strip() == "":
        return default
    try:
        value = int(str(raw).strip())
    except (TypeError, ValueError):
        return default
    if minimum is not None and value < minimum:
        return default
    return value


def parse_trusted_proxies(raw):
    """Parse comma-separated IP/CIDR list. Invalid entries are ignored (conservative)."""
    networks = []
    if not raw:
        return networks
    for part in str(raw).split(","):
        candidate = part.strip()
        if not candidate:
            continue
        try:
            networks.append(ipaddress.ip_network(candidate, strict=False))
        except ValueError:
            continue
    return networks


def _is_trusted(ip_str, networks):
    try:
        addr = ipaddress.ip_address(ip_str)
    except ValueError:
        return False
    for net in networks:
        if addr.version == net.version and addr in net:
            return True
    return False


def resolve_client_ip(peer, xff_header, trusted_networks):
    """Resolve client IP conservatively.

    X-Forwarded-For is honored ONLY when the direct peer is a configured trusted proxy.
    Chain is evaluated right-to-left skipping trusted proxies (first non-trusted valid IP).
    Missing/empty/malformed trusted proxy config -> peer address (XFF ignored).
    """
    if not peer:
        return "unknown"
    if not trusted_networks or not _is_trusted(peer, trusted_networks):
        return peer
    if not xff_header:
        return peer
    for candidate in reversed([c.strip() for c in str(xff_header).split(",") if c.strip()]):
        try:
            addr = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        if not _is_trusted(str(addr), trusted_networks):
            return str(addr)
    return peer


def sanitize_original_filename(name):
    """Return a safe display-only original filename (never used as a path)."""
    if not name:
        return "file"
    n = str(name).replace("\\", "/").split("/")[-1]
    n = "".join(ch for ch in n if ord(ch) >= 32 and ord(ch) != 127)
    n = n.strip()
    if len(n) > 200:
        n = n[:200]
    if not n or n in (".", ".."):
        return "file"
    return n


def normalize_ext(filename):
    """Return a safe lowercase extension or '' if missing/unsafe."""
    if not filename:
        return ""
    ext = os.path.splitext(str(filename))[1].lower()
    if SAFE_EXT_RE.match(ext):
        return ext
    return ""


def is_share_ext_allowed(ext):
    return ext in SHARE_ALLOWED_EXTS


def is_ordinary_ext_denied(ext):
    return ext in ORDINARY_DENY_EXTS


def _matches_magic(ext, head):
    if ext in (".jpg", ".jpeg"):
        return head.startswith(b"\xff\xd8\xff")
    if ext == ".png":
        return head.startswith(b"\x89PNG\r\n\x1a\n")
    if ext == ".gif":
        return head[:6] in (b"GIF87a", b"GIF89a")
    if ext == ".webp":
        return len(head) >= 12 and head[:4] == b"RIFF" and head[8:12] == b"WEBP"
    if ext == ".pdf":
        return head.startswith(b"%PDF")
    if ext == ".txt":
        return b"\x00" not in head
    return True


def verify_magic_file(path, ext):
    """Check magic bytes for known formats. Unknown extensions are not checked."""
    if ext not in {".jpg", ".jpeg", ".png", ".gif", ".webp", ".pdf", ".txt"}:
        return True
    try:
        with open(path, "rb") as f:
            head = f.read(4096)
    except OSError:
        return False
    return _matches_magic(ext, head)


def safe_remove(path):
    try:
        os.remove(path)
    except FileNotFoundError:
        pass
    except OSError:
        pass


def free_bytes(path):
    p = path or "/"
    while p and p != os.sep and not os.path.exists(p):
        p = os.path.dirname(p)
    try:
        return shutil.disk_usage(p or "/").free
    except OSError:
        return 0


def disk_free_ok(path, min_free_mb):
    if not min_free_mb or int(min_free_mb) <= 0:
        return True
    return free_bytes(path) >= int(min_free_mb) * 1024 * 1024


def content_disposition(filename, inline_allowed=False):
    """Build Content-Disposition header value (attachment unless explicitly inline-safe)."""
    ext = normalize_ext(filename or "")
    if inline_allowed and ext in INLINE_SAFE_EXTS:
        return "inline"
    safe = "".join(ch for ch in (filename or "") if ch.isascii() and (ch.isalnum() or ch in "._-"))
    if not safe:
        safe = "file" + ext
    if len(safe) > 120:
        safe = safe[:120]
    return f'attachment; filename="{safe}"'


class RateLimiter:
    """In-memory sliding-window rate limiter (per key/IP) with stale-key pruning."""

    def __init__(self, max_events, window_seconds, max_keys=2048):
        self.max_events = int(max_events)
        self.window_seconds = float(window_seconds)
        self.max_keys = int(max_keys)
        self._events = {}
        self._lock = threading.Lock()
        self._last_prune = 0.0

    def _prune_locked(self, now):
        cutoff = now - self.window_seconds
        stale = [k for k, q in self._events.items() if not q or q[-1] <= cutoff]
        for k in stale:
            del self._events[k]
        # hard cap: evict oldest-inserted keys so a new key still fits within max_keys
        while len(self._events) >= self.max_keys and self._events:
            self._events.pop(next(iter(self._events)))
        self._last_prune = now

    def allow(self, key, now=None):
        now = time.time() if now is None else float(now)
        with self._lock:
            interval = min(60.0, max(1.0, self.window_seconds))
            if (now - self._last_prune >= interval) or (len(self._events) >= self.max_keys):
                self._prune_locked(now)
            q = self._events.get(key)
            if q is None:
                q = deque()
                self._events[key] = q
            cutoff = now - self.window_seconds
            while q and q[0] <= cutoff:
                q.popleft()
            if len(q) >= self.max_events:
                retry = max(0.0, q[0] + self.window_seconds - now) if q else self.window_seconds
                return False, retry
            q.append(now)
            return True, 0.0


class DailyByteQuota:
    """In-memory per-key daily byte quota with stale-bucket pruning and atomic reserve."""

    def __init__(self, max_bytes, period_seconds=86400, max_keys=4096):
        self.max_bytes = int(max_bytes)
        self.period_seconds = float(period_seconds)
        self.max_keys = int(max_keys)
        self._buckets = {}
        self._lock = threading.Lock()
        self._last_prune = 0.0

    def _prune_locked(self, now):
        stale = [k for k, e in self._buckets.items() if now >= e[0] + self.period_seconds]
        for k in stale:
            del self._buckets[k]
        while len(self._buckets) >= self.max_keys and self._buckets:
            self._buckets.pop(next(iter(self._buckets)))
        self._last_prune = now

    def _maybe_prune_locked(self, now):
        interval = min(3600.0, max(1.0, self.period_seconds))
        if (now - self._last_prune >= interval) or (len(self._buckets) >= self.max_keys):
            self._prune_locked(now)

    def _bucket(self, key, now):
        entry = self._buckets.get(key)
        if entry is None or now >= entry[0] + self.period_seconds:
            entry = [now, 0]
            self._buckets[key] = entry
        return entry

    def remaining(self, key, now=None):
        if self.max_bytes <= 0:
            return float("inf")
        now = time.time() if now is None else float(now)
        with self._lock:
            self._maybe_prune_locked(now)
            entry = self._bucket(key, now)
            return max(0, self.max_bytes - entry[1])

    def add(self, key, nbytes, now=None):
        if self.max_bytes <= 0:
            return
        now = time.time() if now is None else float(now)
        with self._lock:
            self._maybe_prune_locked(now)
            entry = self._bucket(key, now)
            entry[1] += int(nbytes)

    def reserve_up_to(self, key, max_nbytes, now=None):
        """Atomically reserve min(max_nbytes, remaining) bytes for key.
        Returns reserved bytes (0 if quota exhausted or max_nbytes<=0)."""
        max_nbytes = int(max_nbytes)
        if max_nbytes <= 0:
            return 0
        if self.max_bytes <= 0:
            return max_nbytes
        now = time.time() if now is None else float(now)
        with self._lock:
            self._maybe_prune_locked(now)
            entry = self._bucket(key, now)
            remaining = max(0, self.max_bytes - entry[1])
            reserved = min(max_nbytes, remaining)
            if reserved > 0:
                entry[1] += reserved
            return reserved

    def release(self, key, nbytes, now=None):
        """Release previously reserved/charged bytes (never below zero)."""
        if self.max_bytes <= 0 or int(nbytes) <= 0:
            return
        now = time.time() if now is None else float(now)
        with self._lock:
            entry = self._buckets.get(key)
            if entry is None:
                return
            if now >= entry[0] + self.period_seconds:
                self._buckets.pop(key, None)
                return
            entry[1] = max(0, entry[1] - int(nbytes))


async def _write_chunks_to_temp(chunks, base_dir, max_bytes):
    """Stream chunks to a .part temp file; enforce max_bytes during read."""
    os.makedirs(base_dir, exist_ok=True)
    tmp_path = os.path.join(base_dir, f".upload-{uuid.uuid4().hex}.part")
    size = 0
    try:
        with open(tmp_path, "wb") as out:
            async for chunk in chunks:
                if not chunk:
                    continue
                size += len(chunk)
                if max_bytes is not None and size > max_bytes:
                    raise UploadError(413, "File too large")
                out.write(chunk)
        return tmp_path, size
    except BaseException:
        safe_remove(tmp_path)
        raise


async def save_upload_stream(upload_file, base_dir, max_bytes):
    """Save a FastAPI/Starlette UploadFile in chunks with a hard byte cap."""
    async def chunks():
        while True:
            data = await upload_file.read(CHUNK_SIZE)
            if not data:
                break
            yield data
    return await _write_chunks_to_temp(chunks(), base_dir, max_bytes)


async def save_request_stream(request_stream, base_dir, max_bytes):
    """Save a raw request stream (async iterator) in chunks with a hard byte cap."""
    async def chunks():
        async for data in request_stream:
            if data:
                yield data
    return await _write_chunks_to_temp(chunks(), base_dir, max_bytes)


def finalize_upload(tmp_path, dir_path, final_name, ext):
    """Verify content magic then atomically move temp file to final name."""
    if not verify_magic_file(tmp_path, ext):
        safe_remove(tmp_path)
        raise UploadError(415, "File content does not match its extension")
    final_path = os.path.join(dir_path, final_name)
    try:
        os.replace(tmp_path, final_path)
    except OSError:
        safe_remove(tmp_path)
        raise UploadError(500, "Failed to finalize upload")
    return final_path
