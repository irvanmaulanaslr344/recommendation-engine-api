from fastapi import Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.exceptions import AppException
from app.core.security import decode_access_token
from app.database.session import get_db
from app.models.user import User, UserRole
from app.repositories.user_repository import UserRepository

bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(
    request: Request,
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: Session = Depends(get_db),
) -> User:
    # Ambil dan validasi user aktif dari Bearer header atau HttpOnly cookie
    token = credentials.credentials if credentials else request.cookies.get("access_token")
    if not token:
        raise AppException(
            code="NOT_AUTHENTICATED",
            message="Autentikasi diperlukan untuk mengakses endpoint ini",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )

    payload = decode_access_token(token)
    try:
        user_id = int(payload["sub"])
    except (ValueError, KeyError) as exc:
        raise AppException(
            code="INVALID_TOKEN",
            message="Identitas token tidak valid",
            status_code=status.HTTP_401_UNAUTHORIZED,
        ) from exc

    user = UserRepository(db).get_by_id(user_id)
    if not user:
        raise AppException(
            code="USER_NOT_FOUND",
            message="Pengguna tidak ditemukan",
            status_code=status.HTTP_401_UNAUTHORIZED,
        )
    return user


def require_admin(current_user: User = Depends(get_current_user)) -> User:
    # Batasi akses endpoint khusus untuk pengguna dengan role ADMIN
    if current_user.role != UserRole.ADMIN:
        raise AppException(
            code="FORBIDDEN",
            message="Hanya ADMIN yang memiliki izin untuk mengakses resource ini",
            status_code=status.HTTP_403_FORBIDDEN,
        )
    return current_user