import math

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cache.redis_client import redis_client
from app.core.exceptions import AppException
from app.models.user import User
from app.models.user_profile import UserProfile
from app.repositories.user_repository import UserRepository
from app.schemas.common import PaginatedResponse
from app.schemas.user import UpdateProfileRequest, UserDetailResponse


class UserService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.user_repo = UserRepository(db)

    def get_profile(self, user: User) -> UserDetailResponse:
        # Kembalikan detail akun dan profil milik pengguna yang sedang login
        return UserDetailResponse.model_validate(user)

    def update_profile(self, user: User, payload: UpdateProfileRequest) -> UserDetailResponse:
        # Perbarui username dan preferensi profil user secara atomik lalu invalidasi cache jika perlu
        updates = payload.model_dump(exclude_unset=True)
        if not updates:
            return UserDetailResponse.model_validate(user)

        if "username" in updates:
            new_username = updates["username"]
            if new_username is None:
                raise AppException(
                    code="INVALID_USERNAME",
                    message="Username tidak boleh kosong",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )
            existing = self.user_repo.get_by_username(new_username)
            if existing and existing.user_id != user.user_id:
                raise AppException(
                    code="USERNAME_ALREADY_EXISTS",
                    message="Username sudah digunakan pengguna lain",
                    status_code=status.HTTP_409_CONFLICT,
                )
            user.username = new_username

        if "preferred_genre" in updates or "bio" in updates:
            if user.profile is None:
                user.profile = UserProfile(user_id=user.user_id)
            if "preferred_genre" in updates:
                user.profile.preferred_genre = updates["preferred_genre"]
            if "bio" in updates:
                user.profile.bio = updates["bio"]

        try:
            self.db.commit()
            self.db.refresh(user)
        except IntegrityError as exc:
            self.db.rollback()
            raise AppException(
                code="USER_CONFLICT",
                message="Gagal memperbarui profil karena konflik data",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc

        if "preferred_genre" in updates:
            redis_client.delete_pattern(f"recommendations:{user.user_id}:*")

        return UserDetailResponse.model_validate(user)

    def list_users(self, page: int, size: int) -> PaginatedResponse[UserDetailResponse]:
        # Ambil daftar seluruh pengguna dengan format pagination standar
        users, total = self.user_repo.list_paginated(page=page, size=size)
        return PaginatedResponse(
            items=[UserDetailResponse.model_validate(u) for u in users],
            page=page,
            size=size,
            total=total,
            total_pages=math.ceil(total / size) if total > 0 else 0,
        )

    def get_user_by_id(self, user_id: int) -> UserDetailResponse:
        # Ambil detail pengguna tertentu berdasarkan ID untuk admin
        user = self.user_repo.get_by_id(user_id)
        if not user:
            raise AppException(
                code="USER_NOT_FOUND",
                message="Pengguna tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )
        return UserDetailResponse.model_validate(user)

    def delete_user(self, target_user_id: int, actor: User) -> None:
        # Hapus akun pengguna lain oleh admin dengan pencegahan hapus akun sendiri
        if target_user_id == actor.user_id:
            raise AppException(
                code="CANNOT_DELETE_SELF",
                message="Admin tidak dapat menghapus akunnya sendiri",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        user = self.user_repo.get_by_id(target_user_id)
        if not user:
            raise AppException(
                code="USER_NOT_FOUND",
                message="Pengguna tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        self.user_repo.delete(user)
        self.db.commit()
        redis_client.delete_pattern(f"recommendations:{target_user_id}:*")