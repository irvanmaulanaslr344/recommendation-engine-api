from datetime import datetime, timedelta, timezone
import hashlib
import secrets
from typing import Any
import uuid

from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
import jwt
from jwt import ExpiredSignatureError, InvalidTokenError

from app.core.config import settings
from app.core.exceptions import AppException
from fastapi import status

password_hasher = PasswordHasher()


def hash_password(plain_password: str) -> str:
    # Hash password mentah menggunakan algoritma Argon2id
    return password_hasher.hash(plain_password)


def verify_password(plain_password: str, password_hash: str) -> bool:
    # Verifikasi kecocokan password mentah terhadap hash Argon2id tersimpan
    try:
        return password_hasher.verify(password_hash, plain_password)
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


def create_access_token(user_id: int, role: str) -> str:
    # Buat JWT access token singkat yang memuat identitas user dan role
    now = datetime.now(timezone.utc)
    payload = {
        "sub": str(user_id),
        "role": role,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": now,
        "exp": now + timedelta(minutes=settings.access_token_expire_minutes),
    }
    return jwt.encode(payload, settings.jwt_secret_key, algorithm=settings.jwt_algorithm)


def decode_access_token(token: str) -> dict[str, Any]:
    # Validasi signature dan masa berlaku JWT access token
    try:
        payload = jwt.decode(
            token,
            settings.jwt_secret_key,
            algorithms=[settings.jwt_algorithm],
        )
    except ExpiredSignatureError as exc:
        raise AppException(
            code="TOKEN_EXPIRED",
            message="Access token sudah kedaluwarsa",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc
    except InvalidTokenError as exc:
        raise AppException(
            code="INVALID_TOKEN",
            message="Access token tidak valid",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    if payload.get("type") != "access" or "sub" not in payload:
        raise AppException(
            code="INVALID_TOKEN",
            message="Format token tidak sesuai",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return payload


def generate_refresh_token() -> tuple[str, str]:
    # Hasilkan opaque refresh token acak beserta hash SHA-256 untuk disimpan di database
    raw_token = secrets.token_urlsafe(48)
    return raw_token, hash_token(raw_token)


def hash_token(raw_token: str) -> str:
    # Hitung hash SHA-256 token agar nilai mentah tidak pernah tersimpan di database
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def get_refresh_token_expiry() -> datetime:
    # Hitung waktu kedaluwarsa refresh token dalam zona waktu UTC
    return datetime.now(timezone.utc) + timedelta(days=settings.refresh_token_expire_days)