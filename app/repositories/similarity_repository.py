from collections.abc import Sequence

from sqlalchemy import delete, insert, select
from sqlalchemy.orm import Session

from app.models.item import Item
from app.models.item_similarity import ItemSimilarity


class SimilarityRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def bulk_insert(
        self,
        model_version: str,
        records: Sequence[tuple[int, int, float]],
        chunk_size: int = 5000,
    ) -> int:
        # Simpan pasangan similarity Top-K secara batch agar insert puluhan ribu baris tetap cepat
        if not records:
            return 0

        total_inserted = 0
        for start in range(0, len(records), chunk_size):
            batch = [
                {
                    "model_version": model_version,
                    "item_id_a": item_a,
                    "item_id_b": item_b,
                    "similarity_score": score,
                }
                for item_a, item_b, score in records[start : start + chunk_size]
            ]
            self.db.execute(insert(ItemSimilarity), batch)
            total_inserted += len(batch)

        self.db.flush()
        return total_inserted

    def get_similar_items(
        self,
        model_version: str,
        item_id: int,
        limit: int = 10,
    ) -> list[tuple[Item, float]]:
        # Ambil film paling mirip beserta skornya dalam satu JOIN query (bebas N+1)
        stmt = (
            select(Item, ItemSimilarity.similarity_score)
            .join(ItemSimilarity, Item.item_id == ItemSimilarity.item_id_b)
            .where(
                ItemSimilarity.model_version == model_version,
                ItemSimilarity.item_id_a == item_id,
            )
            .order_by(ItemSimilarity.similarity_score.desc(), Item.item_id.asc())
            .limit(limit)
        )
        rows = self.db.execute(stmt).all()
        return [(row[0], float(row[1])) for row in rows]

    def get_candidates_for_items(
        self,
        model_version: str,
        source_item_ids: Sequence[int],
        exclude_item_ids: Sequence[int],
    ) -> list[tuple[int, int, float]]:
        # Ambil seluruh tetangga kandidat untuk item yang pernah diinteraksi user
        if not source_item_ids:
            return []

        stmt = select(
            ItemSimilarity.item_id_a,
            ItemSimilarity.item_id_b,
            ItemSimilarity.similarity_score,
        ).where(
            ItemSimilarity.model_version == model_version,
            ItemSimilarity.item_id_a.in_(source_item_ids),
        )
        if exclude_item_ids:
            stmt = stmt.where(ItemSimilarity.item_id_b.notin_(exclude_item_ids))

        rows = self.db.execute(stmt).all()
        return [(int(row[0]), int(row[1]), float(row[2])) for row in rows]

    def delete_by_version(self, model_version: str) -> None:
        # Hapus data similarity milik versi model tertentu
        stmt = delete(ItemSimilarity).where(ItemSimilarity.model_version == model_version)
        self.db.execute(stmt)
        self.db.flush()