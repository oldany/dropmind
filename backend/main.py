# ============================================================
# DropMind Backend
# ------------------------------------------------------------
# FastAPI + SQLite monolithic backend
# Personal project – publication-ready version
# ------------------------------------------------------------
# This file intentionally remains monolithic
# for easier cloning, reading and modification.
# ============================================================

# ============================================================
# STANDARD LIBRARY IMPORTS
# ============================================================

import os
import sqlite3
import uuid
import mimetypes
from datetime import datetime
from typing import Optional
from pathlib import Path
from urllib.parse import quote

import upload_guard

# ============================================================
# THIRD PARTY IMPORTS
# ============================================================

from fastapi import (
    FastAPI,
    UploadFile,
    File,
    Form,
    HTTPException,
    Depends,
    Header,
    Query,
    Request,
    APIRouter,
)

from fastapi.responses import FileResponse, RedirectResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

try:

    from PIL import Image, ImageOps

    PIL_AVAILABLE = True

except ImportError:

    PIL_AVAILABLE = False

# ============================================================
# CONFIGURATION
# ============================================================

DATA_DIR = (os.getenv("DROPMIND_DATA_DIR", "/data").rstrip("/") or "/data")
DB_PATH = os.path.join(DATA_DIR, "db", "messages.db")
ATTACHMENTS_DIR = os.path.join(DATA_DIR, "attachments")
THUMBS_DIR = os.path.join(DATA_DIR, "thumbs")
PREVIEWS_DIR = os.path.join(DATA_DIR, "previews")

MAX_SHARE_BYTES = upload_guard.env_int("DROPMIND_MAX_SHARE_BYTES", 25 * 1024 * 1024, minimum=1)
MAX_UPLOAD_BYTES = upload_guard.env_int("DROPMIND_MAX_UPLOAD_BYTES", 100 * 1024 * 1024, minimum=1)
MAX_DIRECT_BYTES = upload_guard.env_int("DROPMIND_MAX_DIRECT_BYTES", 25 * 1024 * 1024, minimum=1)
MIN_FREE_DISK_MB = upload_guard.env_int("DROPMIND_MIN_FREE_DISK_MB", 200, minimum=0)
ENABLE_DOCS = str(os.getenv("DROPMIND_ENABLE_DOCS", "0")).strip().lower() in ("1", "true", "yes")

TRUSTED_PROXY_NETS = upload_guard.parse_trusted_proxies(
    os.getenv("DROPMIND_TRUSTED_PROXIES", "")
)

SHARE_RATE_LIMIT_MIN = upload_guard.RateLimiter(
    upload_guard.env_int("DROPMIND_RATE_SHARE_PER_MIN", 10, minimum=1), 60
)
SHARE_RATE_LIMIT_HOUR = upload_guard.RateLimiter(
    upload_guard.env_int("DROPMIND_RATE_SHARE_PER_HOUR", 60, minimum=1), 3600
)
UPLOAD_RATE_LIMIT_MIN = upload_guard.RateLimiter(
    upload_guard.env_int("DROPMIND_RATE_UPLOAD_PER_MIN", 30, minimum=1), 60
)
SHARE_DAILY_QUOTA = upload_guard.DailyByteQuota(
    upload_guard.env_int("DROPMIND_SHARE_DAILY_QUOTA_BYTES", 200 * 1024 * 1024, minimum=0)
)

def safe_path(base_dir: str, filename: str) -> str:

    if not filename:
        raise HTTPException(status_code=400, detail="Invalid filename")

    base = Path(base_dir).resolve()

    target = (base / filename).resolve()

    # Ensure resolved path stays inside base directory
    try:
        target.relative_to(base)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid path")

    return str(target)

def delete_file_if_exists(filename: Optional[str]):
    if not filename:
        return

    file_path = safe_path(ATTACHMENTS_DIR, filename)

    if os.path.exists(file_path):
        try:
            os.remove(file_path)
        except Exception as e:
            print(f"[WARN] Failed to delete file {file_path}: {e}")

# ============================================================
# IMAGE THUMBNAILS
# ============================================================

def build_thumbnail(filename: str):

    if not PIL_AVAILABLE:
        return None

    source_path = safe_path(ATTACHMENTS_DIR, filename)
    thumb_path = safe_path(THUMBS_DIR, filename)
    preview_path = safe_path(PREVIEWS_DIR, filename)

    if not os.path.exists(source_path):
        return None

    thumb_exists = os.path.exists(thumb_path)
    preview_exists = os.path.exists(preview_path)

    if thumb_exists and preview_exists:
        return thumb_path

    try:
        with Image.open(source_path) as img:

            img = ImageOps.exif_transpose(img)
            img.thumbnail((320, 320))

            if img.mode in ("RGBA", "P"):
                img = img.convert("RGB")

            img.save(
                thumb_path,
                format="JPEG",
                quality=75,
                optimize=True
            )

            preview = ImageOps.exif_transpose(Image.open(source_path))

            preview.thumbnail((1600, 1600))

            if preview.mode in ("RGBA", "P"):
                preview = preview.convert("RGB")

            preview.save(
                preview_path,
                format="JPEG",
                quality=82,
                optimize=True
            )

        return thumb_path

    except Exception as e:
        print(f"[WARN] Thumbnail failed: {filename} -> {e}")
        return None

# ============================================================
# AUTHENTICATION
# ============================================================

API_TOKEN = os.getenv("DROPMIND_API_TOKEN")

if not API_TOKEN:
    raise RuntimeError("DROPMIND_API_TOKEN environment variable not set")

def verify_token(
    authorization: str = Header(None),
    request: Request = None
):
    # ✅ 1. Allow CORS preflight
    if request and request.method == "OPTIONS":
        return

    # 🔐 2. Standard token control
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Missing token")

    token = authorization.split(" ", 1)[1]

    if token != API_TOKEN:
        raise HTTPException(status_code=403, detail="Invalid token")


def _client_ip(request: Request) -> str:
    peer = request.client.host if request.client and request.client.host else ""
    return upload_guard.resolve_client_ip(
        peer, request.headers.get("x-forwarded-for"), TRUSTED_PROXY_NETS
    )


def _enforce_rate(limiter, key: str):
    allowed, retry_after = limiter.allow(key)
    if not allowed:
        raise HTTPException(
            status_code=429,
            detail="Too many requests",
            headers={"Retry-After": str(max(1, int(retry_after) + 1))},
        )


def _check_disk_space():
    if not upload_guard.disk_free_ok(ATTACHMENTS_DIR, MIN_FREE_DISK_MB):
        raise HTTPException(status_code=507, detail="Insufficient storage")


def _file_response_headers(filename: str, inline_allowed: bool = True):
    return {
        "X-Content-Type-Options": "nosniff",
        "Content-Disposition": upload_guard.content_disposition(
            filename, inline_allowed=inline_allowed
        ),
    }


def _image_response_headers():
    return {"X-Content-Type-Options": "nosniff"}


def _store_attachment_message(filename, original_name, clipboard_id, text=""):
    """Insert attachment message row. Commit success is final: close errors are ignored."""
    now = datetime.utcnow().isoformat()
    conn = None
    try:
        conn = get_db()
        cur = conn.execute(
            """
            INSERT INTO messages
            (text, filename, original_filename, clipboard_id, created_at, updated_at, pinned)
            VALUES (?, ?, ?, ?, ?, ?, 0)
            """,
            (text, filename, original_name, clipboard_id, now, now)
        )
        conn.commit()
        msg_id = cur.lastrowid
    except Exception:
        if conn is not None:
            try:
                conn.close()
            except Exception:
                pass
        raise
    try:
        conn.close()
    except Exception:
        pass
    return msg_id, now


api_router = APIRouter(
    prefix="/api",
    dependencies=[Depends(verify_token)]
)

app = FastAPI(
    title="DropMind API",
    version="2.0",
    docs_url="/docs" if ENABLE_DOCS else None,
    redoc_url="/redoc" if ENABLE_DOCS else None,
    openapi_url="/openapi.json" if ENABLE_DOCS else None,
)

# ============================================================
# CORS (required for browser integrations like bookmarklets)
# ============================================================

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # allow requests from any site
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

@app.middleware("http")
async def add_pna_headers(request: Request, call_next):
    response = await call_next(request)

    # Fix PNA
    response.headers["Access-Control-Allow-Private-Network"] = "true"

    # Hardening CORS (extra safety)
    response.headers["Access-Control-Allow-Origin"] = "*"
    response.headers["Access-Control-Allow-Headers"] = "*"
    response.headers["Access-Control-Allow-Methods"] = "*"

    return response

# ============================================================
# DATABASE INITIALIZATION
# ============================================================

# Create a new SQLite connection
def get_db():
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn

# Initialize storage folders and database schema
@app.on_event("startup")
def startup():
    os.makedirs(os.path.dirname(DB_PATH), exist_ok=True)
    os.makedirs(ATTACHMENTS_DIR, exist_ok=True)
    os.makedirs(THUMBS_DIR, exist_ok=True)
    os.makedirs(PREVIEWS_DIR, exist_ok=True)

    conn = get_db()

    # Build missing thumbnails/previews
    try:

        for filename in os.listdir(ATTACHMENTS_DIR):

            if filename.lower().endswith((
                ".jpg",
                ".jpeg",
                ".png",
                ".webp"
            )):
                build_thumbnail(filename)

    except Exception as e:
        print(f"[WARN] Preview rebuild failed: {e}")

    # Create tables if they do not exist
    conn.execute("""
    CREATE TABLE IF NOT EXISTS clipboards (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        name TEXT UNIQUE NOT NULL,
        created_at TEXT
    )
    """)

    # Messages table
    conn.execute("""
    CREATE TABLE IF NOT EXISTS messages (
        id INTEGER PRIMARY KEY AUTOINCREMENT,
        title TEXT,
        text TEXT,
        filename TEXT,
        clipboard_id INTEGER,
        created_at TEXT,
        updated_at TEXT,
        pinned INTEGER DEFAULT 0,
        FOREIGN KEY (clipboard_id) REFERENCES clipboards(id)
    )
    """)

    # Database migration: add title column if missing
    columns = [
        row["name"]
        for row in conn.execute("PRAGMA table_info(messages)")
    ]

    if "title" not in columns:
        conn.execute("ALTER TABLE messages ADD COLUMN title TEXT")
        columns = [
            row["name"]
            for row in conn.execute("PRAGMA table_info(messages)")
        ]

    if "original_filename" not in columns:
        conn.execute("ALTER TABLE messages ADD COLUMN original_filename TEXT")

    # Create clipboard main if not exist
    now = datetime.utcnow().isoformat()
    conn.execute(
        "INSERT OR IGNORE INTO clipboards (id, name, created_at) VALUES (1, 'main', ?)",
        (now,)
    )

    conn.commit()
    conn.close()

# =========================
# MODELS
# =========================

class MessageIn(BaseModel):
    title: Optional[str] = None
    text: Optional[str] = None
    clipboard_id: int


class MessageOut(BaseModel):
    id: int
    title: Optional[str] = None
    text: Optional[str]
    filename: Optional[str]
    clipboard_id: int
    created_at: str
    updated_at: str
    pinned: int
    file_size: Optional[int] = None
    original_filename: Optional[str] = None

# ============================================================
# CLIPBOARD ROUTES
# ============================================================

@api_router.get("/clipboards")
def list_clipboards():
    conn = get_db()

    rows = conn.execute("""
        SELECT
            clipboards.id,
            clipboards.name,
            clipboards.created_at,
            COUNT(messages.id) as count
        FROM clipboards
        LEFT JOIN messages
        ON messages.clipboard_id = clipboards.id
        GROUP BY clipboards.id
        ORDER BY clipboards.name
    """).fetchall()

    conn.close()

    return [
        {
            "id": r["id"],
            "name": r["name"],
            "created_at": r["created_at"],
            "count": r["count"]
        }
        for r in rows
    ]

@api_router.post("/clipboards")
def create_clipboard(name: str = Form(...)):
    conn = get_db()
    now = datetime.utcnow().isoformat()

    conn.execute(
        "INSERT INTO clipboards (name, created_at) VALUES (?, ?)",
        (name, now)
    )
    conn.commit()
    conn.close()
    return {"status": "created"}

@api_router.put("/clipboards/{clipboard_id}")
def rename_clipboard(clipboard_id: int, name: str = Form(...)):
    conn = get_db()
    conn.execute(
        "UPDATE clipboards SET name = ? WHERE id = ?",
        (name, clipboard_id)
    )
    conn.commit()
    conn.close()
    return {"status": "renamed"}

@api_router.delete("/clipboards/{clipboard_id}")
def delete_clipboard(clipboard_id: int):
    if clipboard_id == 1:
        raise HTTPException(status_code=400, detail="Cannot delete main clipboard")
    conn = get_db()

    # 1. Get all filenames
    rows = conn.execute(
        "SELECT filename FROM messages WHERE clipboard_id = ?",
        (clipboard_id,)
    ).fetchall()

    # 2. Delete files
    for r in rows:
        delete_file_if_exists(r["filename"])

    # 3. Delete messages
    conn.execute(
        "DELETE FROM messages WHERE clipboard_id = ?",
        (clipboard_id,)
    )

    conn.execute(
        "DELETE FROM clipboards WHERE id = ?",
        (clipboard_id,)
    )

    conn.commit()
    conn.close()

    return {"status": "deleted"}

@api_router.put("/messages/{message_id}", response_model=MessageOut)
def update_message(
    message_id: int,
    title: Optional[str] = Form(None),
    text: str = Form(...)
):
    conn = get_db()
    now = datetime.utcnow().isoformat()

    title = title.strip() if title else None

    conn.execute(
        "UPDATE messages SET title = ?, text = ?, updated_at = ? WHERE id = ?",
        (title, text, now, message_id)
    )

    conn.commit()

    row = conn.execute(
        "SELECT * FROM messages WHERE id = ?",
        (message_id,)
    ).fetchone()

    conn.close()

    return dict(row)

# =========================
# MESSAGES
# =========================

@api_router.get("/messages", response_model=list[MessageOut])
def list_messages(
    clipboard_id: Optional[int] = None,
    order: str = "desc"
):
    conn = get_db()

    base_query = "SELECT * FROM messages"
    params = []

    if clipboard_id is not None:
        base_query += " WHERE clipboard_id = ?"
        params.append(clipboard_id)

    # Sorting logic
    if order == "activity":
        base_query += " ORDER BY pinned DESC, updated_at DESC"
    elif order in ["asc", "oldest"]:
        base_query += " ORDER BY pinned DESC, created_at ASC"
    else:  # desc / recent
        base_query += " ORDER BY pinned DESC, created_at DESC"

    rows = conn.execute(base_query, params).fetchall()
    conn.close()

    result = []

    for r in rows:
        message = dict(r)

        # Original filename: prefer stored metadata, fallback to legacy split
        if message.get("filename"):
            stored_original = message.get("original_filename")
            if stored_original:
                message["original_filename"] = stored_original
            else:
                parts = message["filename"].split("_", 1)
                if len(parts) == 2:
                    message["original_filename"] = parts[1]
                else:
                    message["original_filename"] = message["filename"]
        else:
            message["original_filename"] = None

        file_size = None

        if message.get("filename"):
            file_path = os.path.join(ATTACHMENTS_DIR, message["filename"])
            if os.path.exists(file_path):
                file_size = os.path.getsize(file_path)

        message["file_size"] = file_size

        result.append(message)

    return result

@api_router.post("/messages", response_model=MessageOut)
def create_message(msg: MessageIn):
    conn = get_db()
    now = datetime.utcnow().isoformat()

    cur = conn.execute(
        """
        INSERT INTO messages (title, text, filename, clipboard_id, created_at, updated_at, pinned)
        VALUES (?, ?, ?, ?, ?, ?, 0)
        """,
        (msg.title, msg.text, None, msg.clipboard_id, now, now)
    )

    conn.commit()
    msg_id = cur.lastrowid
    conn.close()

    return {
        "id": msg_id,
        "title": msg.title,
        "text": msg.text,
        "filename": None,
        "original_filename": None,
        "clipboard_id": msg.clipboard_id,
        "created_at": now,
        "updated_at": now,
        "pinned": 0,
        "file_size": None
    }

@api_router.post("/messages/{message_id}/pin")
def pin_message(message_id: int, pinned: bool):
    conn = get_db()
    now = datetime.utcnow().isoformat()

    conn.execute(
        "UPDATE messages SET pinned = ?, updated_at = ? WHERE id = ?",
        (1 if pinned else 0, now, message_id)
    )
    conn.commit()
    conn.close()
    return {"status": "ok"}


@api_router.delete("/messages/{message_id}")
def delete_message(message_id: int):
    conn = get_db()

    # 1. Get filename
    row = conn.execute(
        "SELECT filename FROM messages WHERE id = ?",
        (message_id,)
    ).fetchone()

    if not row:
        conn.close()
        raise HTTPException(status_code=404, detail="Message not found")

    filename = row["filename"]

    # 2. Delete file if exists
    delete_file_if_exists(filename)

    # 3. Delete DB record
    conn.execute(
        "DELETE FROM messages WHERE id = ?",
        (message_id,)
    )

    conn.commit()
    conn.close()

    return {"status": "deleted"}

# ============================================
# MOVE MESSAGE
# ============================================

@api_router.post("/messages/{message_id}/move")
def move_message(message_id: int, clipboard_id: int):
    conn = get_db()
    now = datetime.utcnow().isoformat()

    # Update message clipboard and refresh updated_at timestamp
    conn.execute(
        """
        UPDATE messages
        SET clipboard_id = ?, updated_at = ?
        WHERE id = ?
        """,
        (clipboard_id, now, message_id)
    )

    conn.commit()
    conn.close()

    return {"status": "ok"}

# =========================
# CREATE MESSAGE WITH FILE
# =========================

@api_router.post("/messages/file", response_model=MessageOut)
async def create_message_file(
    request: Request,
    file: UploadFile = File(...),
    text: Optional[str] = Form(None),
    clipboard_id: int = Form(...),
    x_filename: Optional[str] = Header(None)
):

    text = text or ""

    ip = _client_ip(request)
    _enforce_rate(UPLOAD_RATE_LIMIT_MIN, ip)
    _check_disk_space()

    original_name = upload_guard.sanitize_original_filename(
        x_filename if x_filename else file.filename
    )
    ext = upload_guard.normalize_ext(original_name)

    if upload_guard.is_ordinary_ext_denied(ext):
        raise HTTPException(status_code=415, detail="File type not allowed")

    try:
        tmp_path, size = await upload_guard.save_upload_stream(
            file, ATTACHMENTS_DIR, MAX_UPLOAD_BYTES
        )
    except upload_guard.UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    filename = f"{uuid.uuid4().hex}{ext}"

    try:
        save_path = upload_guard.finalize_upload(
            tmp_path, ATTACHMENTS_DIR, filename, ext
        )
    except upload_guard.UploadError as exc:
        upload_guard.safe_remove(tmp_path)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    try:
        msg_id, now = _store_attachment_message(filename, original_name, clipboard_id, text)
    except Exception:
        upload_guard.safe_remove(save_path)
        raise HTTPException(status_code=500, detail="Failed to store attachment")

    return {
        "id": msg_id,
        "text": text or "",
        "filename": filename,
        "original_filename": original_name,
        "clipboard_id": clipboard_id,
        "created_at": now,
        "updated_at": now,
        "pinned": 0,
        "file_size": size
    }

# =======================================================
# CREATE MESSAGE WITH FILE (DIRECT BODY - FOR SHORTCUT)
# =======================================================

@api_router.post("/messages/file-direct/{clipboard_id}")
async def create_message_file_direct(
    clipboard_id: int,
    request: Request
):

    ip = _client_ip(request)
    _enforce_rate(UPLOAD_RATE_LIMIT_MIN, ip)
    _check_disk_space()

    original_header = request.headers.get("x-filename")
    content_type = request.headers.get("content-type", "")

    original_name = (
        upload_guard.sanitize_original_filename(original_header)
        if original_header else None
    )

    ext = ""
    if original_name:
        ext = upload_guard.normalize_ext(original_name)

    if not ext:
        guessed = mimetypes.guess_extension(content_type) or ""
        if guessed == ".jpe":
            guessed = ".jpg"
        ext = upload_guard.normalize_ext("x" + guessed) if guessed else ""

    if upload_guard.is_ordinary_ext_denied(ext):
        raise HTTPException(status_code=415, detail="File type not allowed")

    try:
        tmp_path, size = await upload_guard.save_request_stream(
            request.stream(), ATTACHMENTS_DIR, MAX_DIRECT_BYTES
        )
    except upload_guard.UploadError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    if size == 0:
        upload_guard.safe_remove(tmp_path)
        raise HTTPException(status_code=400, detail="Empty file body")

    filename = f"{uuid.uuid4().hex}{ext}"

    try:
        save_path = upload_guard.finalize_upload(
            tmp_path, ATTACHMENTS_DIR, filename, ext
        )
    except upload_guard.UploadError as exc:
        upload_guard.safe_remove(tmp_path)
        raise HTTPException(status_code=exc.status_code, detail=exc.detail)

    stored_original = original_name if original_name else filename

    try:
        msg_id, now = _store_attachment_message(filename, stored_original, clipboard_id, "")
    except Exception:
        upload_guard.safe_remove(save_path)
        raise HTTPException(status_code=500, detail="Failed to store attachment")

    return {
        "id": msg_id,
        "text": "",
        "filename": filename,
        "original_filename": stored_original,
        "clipboard_id": clipboard_id,
        "created_at": now,
        "updated_at": now,
        "pinned": 0
    }

# ============================================================
# ANDROID SHARE TARGET
# ============================================================

@app.api_route("/share", methods=["GET", "POST"])
async def android_share(
    request: Request,
    title: str = Form(None),
    text: str = Form(None),
    url: str = Form(None),
    file: UploadFile = File(None)
):

    clipboard_id = 1
    ip = _client_ip(request)
    _enforce_rate(SHARE_RATE_LIMIT_MIN, ip)
    _enforce_rate(SHARE_RATE_LIMIT_HOUR, ip)

    if file:

        _check_disk_space()

        original_name = upload_guard.sanitize_original_filename(file.filename)
        ext = upload_guard.normalize_ext(original_name)

        if not upload_guard.is_share_ext_allowed(ext):
            raise HTTPException(status_code=415, detail="File type not allowed")

        reserved = SHARE_DAILY_QUOTA.reserve_up_to(ip, MAX_SHARE_BYTES)
        if reserved <= 0:
            raise HTTPException(
                status_code=429,
                detail="Daily share quota exceeded",
                headers={"Retry-After": "3600"},
            )

        try:
            tmp_path, size = await upload_guard.save_upload_stream(
                file, ATTACHMENTS_DIR, reserved
            )
        except upload_guard.UploadError as exc:
            SHARE_DAILY_QUOTA.release(ip, reserved)
            if exc.status_code == 413 and reserved < MAX_SHARE_BYTES:
                raise HTTPException(
                    status_code=429,
                    detail="Daily share quota exceeded",
                    headers={"Retry-After": "3600"},
                )
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        except Exception:
            SHARE_DAILY_QUOTA.release(ip, reserved)
            raise

        if size == 0:
            upload_guard.safe_remove(tmp_path)
            SHARE_DAILY_QUOTA.release(ip, reserved)
            return RedirectResponse("/", status_code=303)

        safe_name = f"{uuid.uuid4().hex}{ext}"

        try:
            upload_guard.finalize_upload(tmp_path, ATTACHMENTS_DIR, safe_name, ext)
        except upload_guard.UploadError as exc:
            SHARE_DAILY_QUOTA.release(ip, reserved)
            upload_guard.safe_remove(tmp_path)
            raise HTTPException(status_code=exc.status_code, detail=exc.detail)
        except Exception:
            SHARE_DAILY_QUOTA.release(ip, reserved)
            upload_guard.safe_remove(tmp_path)
            raise HTTPException(status_code=500, detail="Failed to store attachment")

        SHARE_DAILY_QUOTA.release(ip, reserved - size)

        final_path = os.path.join(ATTACHMENTS_DIR, safe_name)
        try:
            _store_attachment_message(safe_name, original_name, clipboard_id, "")
        except Exception:
            SHARE_DAILY_QUOTA.release(ip, size)
            upload_guard.safe_remove(final_path)
            raise HTTPException(status_code=500, detail="Failed to store attachment")

        return RedirectResponse(
            url=f"/?shared_file={safe_name}",
            status_code=303
        )

    content = ""

    if url:
        content += url

    if text:
        if content:
            content += "\n---\n"
        content += text

    if title and not content:
        content = title

    return RedirectResponse(
        url=f"/?share={quote(content, safe='')}",
        status_code=303
    )

app.include_router(api_router)

from fastapi import Query

@app.get("/api/files/{filename}")
def get_file(
    filename: str,
    token: str = Query(None),
    authorization: str = Header(None)
):
    if not API_TOKEN:
        raise HTTPException(status_code=500, detail="API token not configured")

    if token:
        if token != API_TOKEN:
            raise HTTPException(status_code=403, detail="Invalid token")
    else:
        verify_token(authorization)

    file_path = safe_path(ATTACHMENTS_DIR, filename)

    if not os.path.exists(file_path):
        raise HTTPException(status_code=404, detail="File not found")

    return FileResponse(file_path, headers=_file_response_headers(filename, inline_allowed=True))

@app.get("/api/thumbs/{filename}")
def get_thumb(
    filename: str,
    token: str = Query(None),
    authorization: str = Header(None)
):

    if token:
        if token != API_TOKEN:
            raise HTTPException(status_code=403)
    else:
        verify_token(authorization)

    thumb_path = build_thumbnail(filename)

    # Se thumbs non disponibili → fallback originale
    if not thumb_path:
        original = safe_path(ATTACHMENTS_DIR, filename)

        if not os.path.exists(original):
            raise HTTPException(status_code=404)

        return FileResponse(original, headers=_file_response_headers(filename, inline_allowed=True))

    return FileResponse(thumb_path, media_type="image/jpeg", headers=_image_response_headers())

@app.get("/api/previews/{filename}")
def get_preview(
    filename: str,
    token: str = Query(None),
    authorization: str = Header(None)
):

    if token:
        if token != API_TOKEN:
            raise HTTPException(status_code=403)
    else:
        verify_token(authorization)

    preview_path = safe_path(PREVIEWS_DIR, filename)

    if not os.path.exists(preview_path):
        build_thumbnail(filename)

    if not os.path.exists(preview_path):
        raise HTTPException(status_code=404)

    return FileResponse(preview_path, media_type="image/jpeg", headers=_image_response_headers())