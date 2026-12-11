"""Security controls: file magic/MIME validation, URL SSRF defense, prompt-injection scan, auth, and rate limiting."""
from collections import defaultdict, deque
from datetime import datetime, timezone
import hashlib
import hmac
import io
import ipaddress
import re
import secrets
import time
from urllib.parse import urlparse
import zipfile

from fastapi import Depends, Header, HTTPException, Request
from sqlalchemy.orm import Session

from .config import settings
from .database import get_db
from .models import User, UserSession

MAX_FILE_BYTES = 10 * 1024 * 1024

INJECTION_PATTERNS = [
    (r"ignore\s+(?:all\s+|any\s+)?(?:previous|prior|above)\s+instructions?", "Embedded instruction override attempt detected in notice text."),
    (r"(?:system\s+prompt|developer\s+message|reveal\s+your\s+instructions)", "Attempt to probe system instructions detected in notice text."),
    (r"(?:send|forward|exfiltrate)\s+(?:all\s+)?(?:data|emails?|tokens?|keys?)\s+to", "Suspicious data exfiltration directive detected in notice text."),
    (r"(?:drop\s+table|delete\s+from|rm\s+-rf|<\s*script\b)", "Suspicious code or SQL injection payload detected in notice text."),
]


def compute_sha256(data: bytes | str) -> str:
    raw = data.encode("utf-8") if isinstance(data, str) else data
    return hashlib.sha256(raw).hexdigest()


def scan_untrusted_text(text: str) -> list[str]:
    flags: list[str] = []
    for pattern, label in INJECTION_PATTERNS:
        if re.search(pattern, text, re.I):
            flags.append(label)
    return flags


def sanitize_external_url(url: str | None) -> tuple[str | None, str | None]:
    """Allow only public HTTP(S) URLs; block local/private SSRF targets and unsafe schemes."""
    if not url:
        return None, None
    cleaned = url.strip().rstrip(".,)")
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in ("http", "https") or not parsed.hostname:
        return None, f"Blocked unsafe or malformed application URL scheme: {cleaned[:80]}"
    host = parsed.hostname.lower()
    if host in ("localhost", "localhost.localdomain") or host.endswith(".local"):
        return None, f"Blocked local/internal application URL host: {host}"
    try:
        ip = ipaddress.ip_address(host)
        if ip.is_private or ip.is_loopback or ip.is_link_local or ip.is_reserved or ip.is_multicast:
            return None, f"Blocked non-public IP application URL: {host}"
    except ValueError:
        pass
    return cleaned, None


def validate_file_magic(filename: str, content: bytes) -> tuple[str, str]:
    """Validate file size, extension, and magic-byte/structural signature."""
    if not content:
        raise ValueError("Uploaded file is empty.")
    if len(content) > MAX_FILE_BYTES:
        raise ValueError("File exceeds 10 MB limit.")
    suffix = filename.lower().rsplit(".", 1)[-1] if "." in filename else ""
    if suffix == "pdf":
        if not content.lstrip().startswith(b"%PDF-"):
            raise ValueError("Malformed PDF file: missing %PDF- header.")
        return "pdf", "application/pdf"
    if suffix == "docx":
        if not content.startswith(b"PK\x03\x04"):
            raise ValueError("Malformed DOCX file: invalid ZIP signature.")
        try:
            with zipfile.ZipFile(io.BytesIO(content)) as zf:
                if "word/document.xml" not in zf.namelist():
                    raise ValueError("Malformed DOCX file: missing word/document.xml.")
        except zipfile.BadZipFile as exc:
            raise ValueError("Malformed DOCX archive.") from exc
        return "docx", "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    if suffix == "txt":
        if b"\x00" in content[:4096]:
            raise ValueError("Malformed TXT file: binary null bytes detected.")
        return "txt", "text/plain"
    if suffix == "eml":
        if b"\x00" in content[:4096]:
            raise ValueError("Malformed EML file: binary null bytes detected.")
        return "eml", "message/rfc822"
    raise ValueError("Unsupported file type. Upload PDF, DOCX, TXT, or EML.")


def validate_email_address(email: str | None) -> str | None:
    if not email:
        return None
    cleaned = email.strip()
    if re.match(r"^[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}$", cleaned):
        return cleaned
    return None


def hash_password(password: str, iterations: int = 310_000) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    try:
        scheme, iter_s, salt_hex, digest_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_s)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
        actual = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iterations)
        return hmac.compare_digest(actual, expected)
    except Exception:
        return False


def create_session_token() -> tuple[str, str]:
    raw_token = secrets.token_urlsafe(32)
    return raw_token, compute_sha256(raw_token)


def extract_bearer_token(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        tok = authorization[7:].strip()
        return tok or None
    return None


def require_api_auth(
    request: Request,
    x_api_key: str | None = Header(default=None),
    authorization: str | None = Header(default=None),
    db: Session = Depends(get_db),
) -> User | dict | None:
    """Authenticate via revocable DB user session Bearer token or configured static API_AUTH_TOKEN."""
    expected_api_key = (settings.api_auth_token or "").strip()
    bearer = extract_bearer_token(authorization)
    presented_api_key = x_api_key or ""

    if expected_api_key:
        candidate = presented_api_key or (bearer or "")
        if candidate and hmac.compare_digest(candidate, expected_api_key):
            return {"id": 0, "name": "Service Client", "email": "service@local", "role": "service"}
        if presented_api_key:
            raise HTTPException(status_code=403, detail="Invalid API key.")

    if bearer:
        token_hash = compute_sha256(bearer)
        sess = db.query(UserSession).filter(UserSession.token_hash == token_hash).first()
        if not sess or sess.revoked_at is not None:
            raise HTTPException(status_code=401, detail="Session expired or signed out. Please sign in again.")
        exp = sess.expires_at if sess.expires_at.tzinfo else sess.expires_at.replace(tzinfo=timezone.utc)
        if exp <= datetime.now(timezone.utc):
            raise HTTPException(status_code=401, detail="Session expired. Please sign in again.")
        user = db.get(User, sess.user_id)
        if not user or not user.is_active:
            raise HTTPException(status_code=401, detail="User account is inactive.")
        return user

    if expected_api_key or settings.require_auth:
        raise HTTPException(status_code=401, detail="Authentication required. Please sign in.")
    return None


class SlidingWindowRateLimiter:
    def __init__(self):
        self._hits: dict[str, deque[float]] = defaultdict(deque)

    def check(self, key: str, limit_per_minute: int | None = None) -> None:
        limit = limit_per_minute if limit_per_minute is not None else settings.rate_limit_per_minute
        if limit <= 0:
            return
        now = time.monotonic()
        bucket = self._hits[key]
        while bucket and now - bucket[0] > 60.0:
            bucket.popleft()
        if len(bucket) >= limit:
            raise HTTPException(status_code=429, detail="Rate limit exceeded. Try again shortly.")
        bucket.append(now)

    def reset(self) -> None:
        self._hits.clear()


rate_limiter = SlidingWindowRateLimiter()


def enforce_rate_limit(request: Request) -> None:
    client_ip = request.client.host if request.client else "local"
    rate_limiter.check(f"{client_ip}:{request.url.path}")
