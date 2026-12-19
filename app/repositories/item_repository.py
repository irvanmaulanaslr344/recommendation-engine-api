from collections.abc import Sequence
from typing import Any

from sqlalchemy import asc, desc, func, select
from sqlalchemy.orm import Session

from app.models.item import Item
from app.schemas.item import ItemSortField, SortOrder

SORT_COLUMNS = {
    "item_id": Item.item_id,
    "title": Item.title,
    "release_year": Item.release_year,
    "avg_rating": Item.avg_rating,
    "interaction_count": Item.interaction_count,
    "created_at": Item.created_at,
}


class ItemRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, item_id: int, for_update: bool = False) -> Item | None:
        # Ambil item berdasarkan ID dengan opsi row lock untuk transaksi statistik
        stmt = select(Item).where(Item.item_id == item_id)
        if for_update:
            stmt = stmt.with_for_update()
        return self.db.scalar(stmt)

    def get_by_ids(self, item_ids: Sequence[int]) -> dict[int, Item]:
        # Ambil sekumpulan film sekaligus dalam satu query untuk mencegah N+1
        if not item_ids:
            return {}
        stmt = select(Item).where(Item.item_id.in_(item_ids))
        items = self.db.scalars(stmt).all()
        return {item.item_id: item for item in items}

    def list_paginated(
        self,
        page: int,
        size: int,
        search: str | None = None,
        genre: str | None = None,
        release_year: int | None = None,
        sort_by: ItemSortField = "item_id",
        order: SortOrder = "asc",
    ) -> tuple[list[Item], int]:
        # Ambil daftar film dengan filter judul, genre, tahun rilis, sorting, dan pagination
        filters = []
        if search:
            filters.append(Item.title.ilike(f"%{search.strip()}%"))
        if genre:
            filters.append(Item.genre.ilike(f"%{genre.strip()}%"))
        if release_year is not None:
            filters.append(Item.release_year == release_year)

        count_stmt = select(func.count()).select_from(Item)
        if filters:
            count_stmt = count_stmt.where(*filters)
        total = int(self.db.scalar(count_stmt) or 0)

        sort_column = SORT_COLUMNS[sort_by]
        order_expr = asc(sort_column) if order == "asc" else desc(sort_column)

        stmt = select(Item)
        if filters:
            stmt = stmt.where(*filters)
        stmt = stmt.order_by(order_expr, Item.item_id.asc()).offset((page - 1) * size).limit(size)
        items = list(self.db.scalars(stmt).all())
        return items, total

    def get_popular_items(
        self,
        limit: int = 10,
        genre: str | None = None,
        exclude_item_ids: Sequence[int] | None = None,
        min_votes: int = 10,
    ) -> list[tuple[Item, float]]:
        # Hitung popularitas film menggunakan Bayesian Average agar bebas bias rating sedikit
        global_mean_stmt = select(func.coalesce(func.avg(Item.avg_rating), 0.0)).where(
            Item.rating_count > 0
        )
        global_mean = float(self.db.scalar(global_mean_stmt) or 0.0)

        v = Item.rating_count
        m = float(min_votes)
        weighted_score = (
            ((v / (v + m)) * Item.avg_rating) + ((m / (v + m)) * global_mean)
        ).label("bayesian_score")

        stmt = select(Item, weighted_score)
        if genre:
            stmt = stmt.where(Item.genre.ilike(f"%{genre.strip()}%"))
        if exclude_item_ids:
            stmt = stmt.where(Item.item_id.notin_(exclude_item_ids))

        stmt = (
            stmt.order_by(weighted_score.desc(), Item.interaction_count.desc(), Item.item_id.asc())
            .limit(limit)
        )
        rows = self.db.execute(stmt).all()
        return [(row[0], round(float(row[1]), 4)) for row in rows]

    def create(
        self,
        title: str,
        genre: str,
        description: str | None = None,
        release_year: int | None = None,
    ) -> Item:
        # Tambahkan data film baru ke sesi transaksi aktif
        item = Item(
            title=title.strip(),
            genre=genre.strip(),
            description=description.strip() if description else None,
            release_year=release_year,
        )
        self.db.add(item)
        self.db.flush()
        return item

    def update(self, item: Item, updates: dict[str, Any]) -> Item:
        # Terapkan perubahan field yang dikirim pada entitas Item
        for field, value in updates.items():
            if isinstance(value, str):
                value = value.strip()
            setattr(item, field, value)
        self.db.flush()
        return item

    def delete(self, item: Item) -> None:
        # Hapus entitas film dari database pada sesi aktif
        self.db.delete(item)
        self.db.flush()