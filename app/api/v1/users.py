from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user, require_admin
from app.database.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.user import UpdateProfileRequest, UserDetailResponse
from app.services.user_service import UserService

router = APIRouter()


@router.get(
    "/users/me",
    response_model=UserDetailResponse,
    status_code=status.HTTP_200_OK,
    tags=["Users"],
)
def get_my_profile(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    # Ambil profil lengkap pengguna yang sedang login
    return UserService(db).get_profile(current_user)


@router.patch(
    "/users/me",
    response_model=UserDetailResponse,
    status_code=status.HTTP_200_OK,
    tags=["Users"],
)
def update_my_profile(
    payload: UpdateProfileRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    # Perbarui informasi profil dan preferensi genre pengguna aktif
    return UserService(db).update_profile(current_user, payload)


@router.get(
    "/admin/users",
    response_model=PaginatedResponse[UserDetailResponse],
    status_code=status.HTTP_200_OK,
    tags=["Admin - Users"],
)
def list_users(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> PaginatedResponse[UserDetailResponse]:
    # Ambil daftar seluruh pengguna dengan pagination (khusus ADMIN)
    return UserService(db).list_users(page=page, size=size)


@router.get(
    "/admin/users/{user_id}",
    response_model=UserDetailResponse,
    status_code=status.HTTP_200_OK,
    tags=["Admin - Users"],
)
def get_user_detail(
    user_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> UserDetailResponse:
    # Ambil detail pengguna berdasarkan ID (khusus ADMIN)
    return UserService(db).get_user_by_id(user_id)


@router.delete(
    "/admin/users/{user_id}",
    status_code=status.HTTP_204_NO_CONTENT,
    tags=["Admin - Users"],
)
def delete_user(
    user_id: int,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    # Hapus akun pengguna berdasarkan ID (khusus ADMIN)
    UserService(db).delete_user(target_user_id=user_id, actor=admin_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)