from datetime import datetime, timezone

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cache.redis_client import redis_client
from app.core.config import settings
from app.core.exceptions import AppException
from app.core.logging import get_logger
from app.core.security import (
    create_access_token,
    generate_refresh_token,
    get_refresh_token_expiry,
    hash_password,
    hash_token,
    verify_password,
)
from app.models.user import User
from app.repositories.token_repository import TokenRepository
from app.repositories.user_repository import UserRepository
from app.schemas.auth import (
    AuthUserResponse,
    ChangePasswordRequest,
    LoginRequest,
    RegisterRequest,
    TokenResponse,
)

logger = get_logger(__name__)

LOGIN_RATE_LIMIT_MAX_ATTEMPTS = 5
LOGIN_RATE_LIMIT_WINDOW_SECONDS = 60


def _as_utc(dt: datetime) -> datetime:
    # Pastikan datetime dari MySQL memiliki informasi zona waktu UTC sebelum dibandingkan
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


class AuthService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.token_repo = TokenRepository(db)

    def _login_rate_key(self, email: str, client_ip: str) -> str:
        # Bentuk key Redis unik per kombinasi IP klien dan email login
        return f"rate_limit:login:{client_ip}:{email.lower()}"

    def _check_login_rate_limit(self, email: str, client_ip: str) -> None:
        # Batasi percobaan login gagal beruntun untuk mencegah brute force
        key = self._login_rate_key(email, client_ip)
        attempts = redis_client.increment_with_ttl(key, LOGIN_RATE_LIMIT_WINDOW_SECONDS)
        if attempts is not None and attempts > LOGIN_RATE_LIMIT_MAX_ATTEMPTS:
            logger.warning("Login rate limit exceeded for ip=%s", client_ip)
            raise AppException(
                code="TOO_MANY_REQUESTS",
                message="Terlalu banyak percobaan login. Coba lagi dalam 1 menit",
                status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            )

    def _issue_token_pair(self, user: User) -> TokenResponse:
        # Terbitkan pasangan access token JWT dan refresh token baru dalam transaksi aktif
        access_token = create_access_token(user_id=user.user_id, role=user.role.value)
        raw_refresh, refresh_hash = generate_refresh_token()
        self.token_repo.create(
            user_id=user.user_id,
            token_hash=refresh_hash,
            expires_at=get_refresh_token_expiry(),
        )
        return TokenResponse(
            access_token=access_token,
            refresh_token=raw_refresh,
            expires_in=settings.access_token_expire_minutes * 60,
            user=AuthUserResponse.model_validate(user),
        )

    def register(self, payload: RegisterRequest) -> AuthUserResponse:
        # Daftarkan akun baru beserta profil awal secara atomik
        if self.user_repo.get_by_email(payload.email):
            raise AppException(
                code="EMAIL_ALREADY_EXISTS",
                message="Email sudah terdaftar",
                status_code=status.HTTP_409_CONFLICT,
            )
        if self.user_repo.get_by_username(payload.username):
            raise AppException(
                code="USERNAME_ALREADY_EXISTS",
                message="Username sudah digunakan",
                status_code=status.HTTP_409_CONFLICT,
            )

        try:
            user = self.user_repo.create(
                username=payload.username,
                email=payload.email,
                password_hash=hash_password(payload.password),
                preferred_genre=payload.preferred_genre,
            )
            self.db.commit()
            self.db.refresh(user)
            logger.info("New user registered: user_id=%s", user.user_id)
            return AuthUserResponse.model_validate(user)
        except IntegrityError as exc:
            self.db.rollback()
            raise AppException(
                code="USER_CONFLICT",
                message="Email atau username sudah terdaftar",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

    def login(self, payload: LoginRequest, client_ip: str) -> TokenResponse:
        # Autentikasi kredensial user dengan proteksi rate limit dan penerbitan token
        self._check_login_rate_limit(payload.email, client_ip)

        user = self.user_repo.get_by_email(payload.email)
        if not user or not verify_password(payload.password, user.password_hash):
            logger.warning("Failed login attempt from ip=%s", client_ip)
            raise AppException(
                code="INVALID_CREDENTIALS",
                message="Email atau password salah",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        redis_client.delete(self._login_rate_key(payload.email, client_ip))
        token_response = self._issue_token_pair(user)
        self.db.commit()
        logger.info("User logged in: user_id=%s", user.user_id)
        return token_response

    def refresh(self, raw_refresh_token: str | None) -> TokenResponse:
        # Rotasi refresh token dan cabut semua sesi jika terdeteksi penggunaan ulang token lama
        if not raw_refresh_token:
            raise AppException(
                code="REFRESH_TOKEN_MISSING",
                message="Refresh token tidak ditemukan",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        stored_token = self.token_repo.get_by_hash(hash_token(raw_refresh_token))
        if not stored_token:
            raise AppException(
                code="INVALID_REFRESH_TOKEN",
                message="Refresh token tidak valid",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if stored_token.revoked_at is not None:
            # Deteksi reuse attack: cabut seluruh sesi aktif milik user tersebut
            self.token_repo.revoke_all_for_user(stored_token.user_id)
            self.db.commit()
            logger.warning("Refresh token reuse detected for user_id=%s", stored_token.user_id)
            raise AppException(
                code="TOKEN_REUSE_DETECTED",
                message="Sesi dicabut karena terdeteksi penggunaan ulang refresh token",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        if _as_utc(stored_token.expires_at) <= datetime.now(timezone.utc):
            self.token_repo.revoke(stored_token)
            self.db.commit()
            raise AppException(
                code="REFRESH_TOKEN_EXPIRED",
                message="Refresh token sudah kedaluwarsa, silakan login ulang",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        user = self.user_repo.get_by_id(stored_token.user_id)
        if not user:
            raise AppException(
                code="USER_NOT_FOUND",
                message="Pengguna tidak ditemukan",
                status_code=status.HTTP_401_UNAUTHORIZED,
            )

        self.token_repo.revoke(stored_token)
        token_response = self._issue_token_pair(user)
        self.db.commit()
        return token_response

    def logout(self, raw_refresh_token: str | None) -> None:
        # Cabut refresh token saat user melakukan logout
        if not raw_refresh_token:
            return

        stored_token = self.token_repo.get_by_hash(hash_token(raw_refresh_token))
        if stored_token and stored_token.revoked_at is None:
            self.token_repo.revoke(stored_token)
            self.db.commit()

    def change_password(self, user: User, payload: ChangePasswordRequest) -> None:
        # Ganti password user dan cabut seluruh refresh token aktif secara atomik
        if not verify_password(payload.current_password, user.password_hash):
            raise AppException(
                code="INVALID_PASSWORD",
                message="Password saat ini tidak sesuai",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        if payload.current_password == payload.new_password:
            raise AppException(
                code="SAME_PASSWORD",
                message="Password baru harus berbeda dari password saat ini",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        self.user_repo.update_password(user, hash_password(payload.new_password))
        self.token_repo.revoke_all_for_user(user.user_id)
        self.db.commit()
        logger.info("Password changed and active sessions revoked for user_id=%s", user.user_id)