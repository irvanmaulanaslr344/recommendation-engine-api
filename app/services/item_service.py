import math

from fastapi import status
from sqlalchemy.orm import Session

from app.cache.redis_client import redis_client
from app.core.exceptions import AppException
from app.repositories.item_repository import ItemRepository
from app.schemas.common import PaginatedResponse
from app.schemas.item import (
    ItemCreateRequest,
    ItemResponse,
    ItemSortField,
    ItemUpdateRequest,
    SortOrder,
)

ITEM_CACHE_TTL = 600


class ItemService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.item_repo = ItemRepository(db)
        self.last_cache_status: str = "MISS"

    def list_items(
        self,
        page: int,
        size: int,
        search: str | None = None,
        genre: str | None = None,
        release_year: int | None = None,
        sort_by: ItemSortField = "item_id",
        order: SortOrder = "asc",
    ) -> PaginatedResponse[ItemResponse]:
        # Ambil daftar film berhalaman sesuai kriteria pencarian dan filter
        items, total = self.item_repo.list_paginated(
            page=page,
            size=size,
            search=search,
            genre=genre,
            release_year=release_year,
            sort_by=sort_by,
            order=order,
        )
        return PaginatedResponse(
            items=[ItemResponse.model_validate(item) for item in items],
            page=page,
            size=size,
            total=total,
            total_pages=math.ceil(total / size) if total > 0 else 0,
        )

    def get_item(self, item_id: int) -> ItemResponse:
        # Ambil detail satu film dari Redis terlebih dahulu dengan fallback ke MySQL
        cache_key = f"item:{item_id}"
        cached = redis_client.get_json(cache_key)
        if cached is not None:
            self.last_cache_status = "HIT"
            return ItemResponse.model_validate(cached)

        item = self.item_repo.get_by_id(item_id)
        if not item:
            raise AppException(
                code="ITEM_NOT_FOUND",
                message="Item tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        self.last_cache_status = "MISS"
        response = ItemResponse.model_validate(item)
        redis_client.set_json(cache_key, response.model_dump(mode="json"), ttl=ITEM_CACHE_TTL)
        return response

    def create_item(self, payload: ItemCreateRequest) -> ItemResponse:
        # Simpan film baru ke database dan bersihkan cache daftar populer
        item = self.item_repo.create(
            title=payload.title,
            genre=payload.genre,
            description=payload.description,
            release_year=payload.release_year,
        )
        self.db.commit()
        self.db.refresh(item)
        redis_client.delete_pattern("popular:*")
        return ItemResponse.model_validate(item)

    def update_item(self, item_id: int, payload: ItemUpdateRequest) -> ItemResponse:
        # Perbarui metadata film dan invalidasi cache terkait item tersebut
        item = self.item_repo.get_by_id(item_id)
        if not item:
            raise AppException(
                code="ITEM_NOT_FOUND",
                message="Item tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        updates = payload.model_dump(exclude_unset=True)
        for non_nullable in ("title", "genre"):
            if non_nullable in updates and updates[non_nullable] is None:
                raise AppException(
                    code="INVALID_FIELD_VALUE",
                    message=f"Field '{non_nullable}' tidak boleh kosong",
                    status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                )

        if updates:
            self.item_repo.update(item, updates)
            self.db.commit()
            self.db.refresh(item)
            redis_client.delete(f"item:{item_id}")
            redis_client.delete_pattern("popular:*")
            redis_client.delete_pattern("similar:*")
            redis_client.delete_pattern("recommendations:*")

        return ItemResponse.model_validate(item)

    def delete_item(self, item_id: int) -> None:
        # Hapus film beserta relasi cascade dan bersihkan seluruh cache terkait
        item = self.item_repo.get_by_id(item_id)
        if not item:
            raise AppException(
                code="ITEM_NOT_FOUND",
                message="Item tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        self.item_repo.delete(item)
        self.db.commit()
        redis_client.delete(f"item:{item_id}")
        redis_client.delete_pattern("popular:*")
        redis_client.delete_pattern("similar:*")
        redis_client.delete_pattern("recommendations:*")