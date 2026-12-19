from datetime import datetime, timezone
import math

from fastapi import status
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.cache.redis_client import redis_client
from app.core.exceptions import AppException
from app.models.interaction import InteractionType
from app.models.item import Item
from app.models.user import User, UserRole
from app.repositories.interaction_repository import InteractionRepository
from app.repositories.item_repository import ItemRepository
from app.schemas.common import PaginatedResponse
from app.schemas.interaction import (
    InteractionCreateRequest,
    InteractionResponse,
    InteractionUpdateRequest,
    ItemInteractionResponse,
)


class InteractionService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.item_repo = ItemRepository(db)
        self.interaction_repo = InteractionRepository(db)

    def _sync_item_stats(self, item: Item) -> None:
        # Perbarui statistik agregat film di dalam transaksi aktif yang sudah mengunci baris item
        avg_rating, rating_count, interaction_count = self.interaction_repo.calculate_item_stats(
            item.item_id
        )
        item.avg_rating = avg_rating
        item.rating_count = rating_count
        item.interaction_count = interaction_count
        self.db.flush()

    def _invalidate_caches(self, user_id: int, item_id: int) -> None:
        # Bersihkan cache rekomendasi user, detail item, dan daftar populer setelah perubahan interaksi
        redis_client.delete(f"item:{item_id}")
        redis_client.delete_pattern(f"recommendations:{user_id}:*")
        redis_client.delete_pattern("popular:*")

    def create_interaction(
        self,
        user: User,
        payload: InteractionCreateRequest,
    ) -> InteractionResponse:
        # Simpan interaksi baru dan sinkronkan statistik film secara atomik
        item = self.item_repo.get_by_id(payload.item_id, for_update=True)
        if not item:
            raise AppException(
                code="ITEM_NOT_FOUND",
                message="Item tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if payload.interaction_type == InteractionType.RATING:
            existing_rating = self.interaction_repo.get_user_rating(user.user_id, payload.item_id)
            if existing_rating:
                raise AppException(
                    code="RATING_ALREADY_EXISTS",
                    message="Anda sudah memberikan rating untuk film ini. Gunakan PATCH untuk mengubahnya",
                    status_code=status.HTTP_409_CONFLICT,
                )

        try:
            interaction = self.interaction_repo.create(
                user_id=user.user_id,
                item_id=payload.item_id,
                interaction_type=payload.interaction_type,
                rating=payload.rating,
            )
            self._sync_item_stats(item)
            self.db.commit()
            self.db.refresh(interaction)
            interaction.item = item
        except IntegrityError as exc:
            self.db.rollback()
            raise AppException(
                code="RATING_ALREADY_EXISTS",
                message="Anda sudah memberikan rating untuk film ini",
                status_code=status.HTTP_409_CONFLICT,
            ) from exc
        except Exception:
            self.db.rollback()
            raise

        self._invalidate_caches(user_id=user.user_id, item_id=payload.item_id)
        return InteractionResponse.model_validate(interaction)

    def list_my_interactions(
        self,
        user: User,
        page: int,
        size: int,
        interaction_type: InteractionType | None = None,
    ) -> PaginatedResponse[InteractionResponse]:
        # Ambil riwayat interaksi milik pengguna yang sedang login
        interactions, total = self.interaction_repo.list_by_user(
            user_id=user.user_id,
            page=page,
            size=size,
            interaction_type=interaction_type,
        )
        return PaginatedResponse(
            items=[InteractionResponse.model_validate(i) for i in interactions],
            page=page,
            size=size,
            total=total,
            total_pages=math.ceil(total / size) if total > 0 else 0,
        )

    def list_item_interactions(
        self,
        item_id: int,
        page: int,
        size: int,
        interaction_type: InteractionType | None = None,
    ) -> PaginatedResponse[ItemInteractionResponse]:
        # Ambil daftar interaksi pada sebuah film setelah memverifikasi keberadaan film
        item = self.item_repo.get_by_id(item_id)
        if not item:
            raise AppException(
                code="ITEM_NOT_FOUND",
                message="Item tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        interactions, total = self.interaction_repo.list_by_item(
            item_id=item_id,
            page=page,
            size=size,
            interaction_type=interaction_type,
        )
        return PaginatedResponse(
            items=[ItemInteractionResponse.model_validate(i) for i in interactions],
            page=page,
            size=size,
            total=total,
            total_pages=math.ceil(total / size) if total > 0 else 0,
        )

    def update_interaction(
        self,
        interaction_id: int,
        user: User,
        payload: InteractionUpdateRequest,
    ) -> InteractionResponse:
        # Perbarui nilai rating milik user sendiri dan hitung ulang statistik film secara atomik
        interaction = self.interaction_repo.get_by_id(interaction_id)
        if not interaction:
            raise AppException(
                code="INTERACTION_NOT_FOUND",
                message="Interaksi tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if interaction.user_id != user.user_id:
            raise AppException(
                code="FORBIDDEN",
                message="Anda tidak memiliki izin untuk mengubah interaksi ini",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        if interaction.interaction_type != InteractionType.RATING:
            raise AppException(
                code="INVALID_INTERACTION_UPDATE",
                message="Hanya interaksi bertipe RATING yang dapat diubah nilainya",
                status_code=status.HTTP_400_BAD_REQUEST,
            )

        item = self.item_repo.get_by_id(interaction.item_id, for_update=True)
        if not item:
            raise AppException(
                code="ITEM_NOT_FOUND",
                message="Item tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        try:
            interaction.rating = payload.rating
            interaction.interacted_at = datetime.now(timezone.utc)
            self.db.flush()
            self._sync_item_stats(item)
            self.db.commit()
            self.db.refresh(interaction)
            interaction.item = item
        except Exception:
            self.db.rollback()
            raise

        self._invalidate_caches(user_id=user.user_id, item_id=interaction.item_id)
        return InteractionResponse.model_validate(interaction)

    def delete_interaction(self, interaction_id: int, user: User) -> None:
        # Hapus interaksi (milik sendiri atau oleh ADMIN) dan sinkronkan ulang statistik film
        interaction = self.interaction_repo.get_by_id(interaction_id)
        if not interaction:
            raise AppException(
                code="INTERACTION_NOT_FOUND",
                message="Interaksi tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        if interaction.user_id != user.user_id and user.role != UserRole.ADMIN:
            raise AppException(
                code="FORBIDDEN",
                message="Anda tidak memiliki izin untuk menghapus interaksi ini",
                status_code=status.HTTP_403_FORBIDDEN,
            )

        target_user_id = interaction.user_id
        target_item_id = interaction.item_id
        item = self.item_repo.get_by_id(target_item_id, for_update=True)

        try:
            self.interaction_repo.delete(interaction)
            if item:
                self._sync_item_stats(item)
            self.db.commit()
        except Exception:
            self.db.rollback()
            raise

        self._invalidate_caches(user_id=target_user_id, item_id=target_item_id)