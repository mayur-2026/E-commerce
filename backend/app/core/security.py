import base64
from datetime import datetime, timedelta, timezone
from enum import StrEnum
import hashlib
import hmac
import json
import secrets
from typing import Iterable


class AgentScope(StrEnum):
    """Least-privilege permissions assignable to Zivva API keys."""

    PRODUCTS_READ = "products:read"
    CART_READ = "cart:read"
    CART_WRITE = "cart:write"
    ORDERS_READ = "orders:read"
    ORDERS_WRITE = "orders:write"


ALL_AGENT_SCOPES: tuple[str, ...] = tuple(scope.value for scope in AgentScope)
DEFAULT_AGENT_SCOPES: list[str] = [
    AgentScope.PRODUCTS_READ.value,
    AgentScope.CART_READ.value,
    AgentScope.CART_WRITE.value,
    AgentScope.ORDERS_READ.value,
    AgentScope.ORDERS_WRITE.value,
]


def generate_api_key(environment: str = "development") -> tuple[str, str]:
    """Generate a high-entropy Zivva API key and its indexed lookup prefix.

    Format: zva_<mode>_<10-char-id>_<32-char-secret>
    Returns: (full_plaintext_key, key_prefix)
    """
    mode = "live" if environment.lower() == "production" else "test"
    key_id = secrets.token_hex(5)  # 10 hex chars
    secret_part = secrets.token_urlsafe(24)
    key_prefix = f"zva_{mode}_{key_id}"
    full_key = f"{key_prefix}_{secret_part}"
    return full_key, key_prefix


def extract_key_prefix(raw_key: str) -> str | None:
    """Extract the lookup prefix (zva_<mode>_<10-char-id>) from a raw key."""
    parts = raw_key.split("_", 3)
    if len(parts) < 4 or parts[0] != "zva" or parts[1] not in ("test", "live"):
        return None
    if not parts[2]:
        return None
    return f"{parts[0]}_{parts[1]}_{parts[2]}"


def hash_api_key(raw_key: str, pepper: str) -> str:
    """Compute an HMAC-SHA256 digest of a raw API key for storage at rest."""
    return hmac.new(
        pepper.encode("utf-8"),
        raw_key.encode("utf-8"),
        hashlib.sha256,
    ).hexdigest()


def verify_api_key(raw_key: str, expected_hash: str, pepper: str) -> bool:
    """Constant-time verification of a raw API key against its stored hash."""
    candidate_hash = hash_api_key(raw_key, pepper)
    return hmac.compare_digest(candidate_hash, expected_hash)


def verify_admin_key(provided_key: str, configured_key: str) -> bool:
    """Constant-time check for the admin API key."""
    if not configured_key:
        return False
    return hmac.compare_digest(provided_key, configured_key)


def validate_scopes(scopes: Iterable[str]) -> list[str]:
    """Validate and deduplicate requested agent scopes."""
    allowed = set(ALL_AGENT_SCOPES)
    normalized: list[str] = []
    for scope in scopes:
        if scope not in allowed:
            raise ValueError(f"Unsupported scope: {scope}")
        if scope not in normalized:
            normalized.append(scope)
    return normalized


def hash_password(password: str) -> str:
    """Hash a customer password using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, 200_000)
    return f"pbkdf2_sha256$200000${base64.b64encode(salt).decode()}${base64.b64encode(dk).decode()}"


def verify_password(password: str, encoded_hash: str) -> bool:
    """Verify a customer password in constant time."""
    try:
        algo, iters_str, salt_b64, dk_b64 = encoded_hash.split("$", 3)
        if algo != "pbkdf2_sha256":
            return False
        iters = int(iters_str)
        salt = base64.b64decode(salt_b64.encode())
        expected_dk = base64.b64decode(dk_b64.encode())
    except Exception:
        return False
    candidate_dk = hashlib.pbkdf2_hmac("sha256", password.encode("utf-8"), salt, iters)
    return hmac.compare_digest(candidate_dk, expected_dk)


def create_customer_token(customer_id: str, secret: str, ttl_hours: int = 72) -> str:
    """Issue a signed bearer token (`zvc_<payload>.<sig>`) for authenticated storefront customers."""
    exp = int((datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).timestamp())
    payload_bytes = json.dumps({"sub": customer_id, "exp": exp}, separators=(",", ":")).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"zvc_{payload_b64}.{sig}"


def verify_customer_token(token: str, secret: str) -> str | None:
    """Validate customer token signature and expiration, returning customer_id or None."""
    if not token.startswith("zvc_") or "." not in token:
        return None
    body = token[4:]
    payload_b64, sig = body.split(".", 1)
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if int(data["exp"]) < int(datetime.now(timezone.utc).timestamp()):
            return None
        return str(data["sub"])
    except Exception:
        return None


def create_admin_token(admin_id: str, secret: str, ttl_hours: int = 24) -> str:
    """Issue a signed bearer token (`adm_<payload>.<sig>`) for store admin portal users."""
    exp = int((datetime.now(timezone.utc) + timedelta(hours=ttl_hours)).timestamp())
    payload_bytes = json.dumps(
        {"sub": admin_id, "role": "admin", "exp": exp},
        separators=(",", ":"),
    ).encode("utf-8")
    payload_b64 = base64.urlsafe_b64encode(payload_bytes).decode("ascii").rstrip("=")
    sig = hmac.new(secret.encode("utf-8"), payload_b64.encode("ascii"), hashlib.sha256).hexdigest()
    return f"adm_{payload_b64}.{sig}"


def verify_admin_token(token: str, secret: str) -> str | None:
    """Validate admin token signature and expiration, returning admin_id or None."""
    if not token.startswith("adm_") or "." not in token:
        return None
    body = token[4:]
    payload_b64, sig = body.split(".", 1)
    expected_sig = hmac.new(
        secret.encode("utf-8"),
        payload_b64.encode("ascii"),
        hashlib.sha256,
    ).hexdigest()
    if not hmac.compare_digest(sig, expected_sig):
        return None
    try:
        padded = payload_b64 + "=" * (-len(payload_b64) % 4)
        data = json.loads(base64.urlsafe_b64decode(padded.encode("ascii")).decode("utf-8"))
        if data.get("role") != "admin":
            return None
        if int(data["exp"]) < int(datetime.now(timezone.utc).timestamp()):
            return None
        return str(data["sub"])
    except Exception:
        return None
