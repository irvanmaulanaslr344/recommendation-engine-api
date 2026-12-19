from fastapi import APIRouter, Depends, Request, Response, status
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.user import User
from app.schemas.auth import (
    AuthUserResponse,
    ChangePasswordRequest,
    LoginRequest,
    MessageResponse,
    RefreshTokenRequest,
    RegisterRequest,
    TokenResponse,
)
from app.services.auth_service import AuthService

router = APIRouter(prefix="/auth", tags=["Authentication"])


def _set_auth_cookies(response: Response, token_data: TokenResponse) -> None:
    # Pasang access_token dan refresh_token ke HttpOnly cookie untuk klien browser
    response.set_cookie(
        key="access_token",
        value=token_data.access_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.access_token_expire_minutes * 60,
        path="/",
    )
    response.set_cookie(
        key="refresh_token",
        value=token_data.refresh_token,
        httponly=True,
        secure=settings.cookie_secure,
        samesite="lax",
        max_age=settings.refresh_token_expire_days * 24 * 60 * 60,
        path=f"{settings.api_v1_prefix}/auth",
    )


def _clear_auth_cookies(response: Response) -> None:
    # Hapus cookie autentikasi saat logout atau penggantian password
    response.delete_cookie(key="access_token", path="/")
    response.delete_cookie(key="refresh_token", path=f"{settings.api_v1_prefix}/auth")


@router.post("/register", response_model=AuthUserResponse, status_code=status.HTTP_201_CREATED)
def register(payload: RegisterRequest, db: Session = Depends(get_db)) -> AuthUserResponse:
    # Daftarkan akun pengguna baru
    return AuthService(db).register(payload)


@router.post("/login", response_model=TokenResponse, status_code=status.HTTP_200_OK)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
) -> TokenResponse:
    # Login menggunakan email dan password serta kembalikan token via JSON dan cookie
    client_ip = request.client.host if request.client else "unknown"
    token_data = AuthService(db).login(payload, client_ip=client_ip)
    _set_auth_cookies(response, token_data)
    return token_data


@router.post("/refresh", response_model=TokenResponse, status_code=status.HTTP_200_OK)
def refresh_token(
    request: Request,
    response: Response,
    payload: RefreshTokenRequest | None = None,
    db: Session = Depends(get_db),
) -> TokenResponse:
    # Perbarui access token dan rotasi refresh token dari body JSON atau cookie
    raw_token = (
        payload.refresh_token if payload and payload.refresh_token else request.cookies.get("refresh_token")
    )
    token_data = AuthService(db).refresh(raw_token)
    _set_auth_cookies(response, token_data)
    return token_data


@router.post("/logout", response_model=MessageResponse, status_code=status.HTTP_200_OK)
def logout(
    request: Request,
    response: Response,
    payload: RefreshTokenRequest | None = None,
    db: Session = Depends(get_db),
) -> MessageResponse:
    # Akhiri sesi pengguna dengan mencabut refresh token dan menghapus cookie
    raw_token = (
        payload.refresh_token if payload and payload.refresh_token else request.cookies.get("refresh_token")
    )
    AuthService(db).logout(raw_token)
    _clear_auth_cookies(response)
    return MessageResponse(message="Logout berhasil")


@router.get("/me", response_model=AuthUserResponse, status_code=status.HTTP_200_OK)
def get_me(current_user: User = Depends(get_current_user)) -> AuthUserResponse:
    # Kembalikan informasi dasar pengguna yang sedang login
    return AuthUserResponse.model_validate(current_user)


@router.patch("/change-password", response_model=MessageResponse, status_code=status.HTTP_200_OK)
def change_password(
    payload: ChangePasswordRequest,
    response: Response,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> MessageResponse:
    # Ganti password akun aktif dan cabut seluruh sesi lama
    AuthService(db).change_password(current_user, payload)
    _clear_auth_cookies(response)
    return MessageResponse(message="Password berhasil diubah. Silakan login kembali")