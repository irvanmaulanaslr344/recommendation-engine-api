from sqlalchemy import case, func, select
from sqlalchemy.orm import Session, selectinload

from app.models.interaction import Interaction, InteractionType
from app.models.item import Item


class InteractionRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_by_id(self, interaction_id: int) -> Interaction | None:
        # Ambil satu interaksi berdasarkan ID beserta metadata item terkait
        stmt = (
            select(Interaction)
            .options(selectinload(Interaction.item))
            .where(Interaction.interaction_id == interaction_id)
        )
        return self.db.scalar(stmt)

    def get_user_rating(self, user_id: int, item_id: int) -> Interaction | None:
        # Periksa apakah user sudah memiliki rating aktif untuk film tertentu
        stmt = select(Interaction).where(
            Interaction.user_id == user_id,
            Interaction.item_id == item_id,
            Interaction.interaction_type == InteractionType.RATING,
        )
        return self.db.scalar(stmt)

    def get_user_interaction_signals(
        self,
        user_id: int,
    ) -> list[tuple[int, InteractionType, float | None, str]]:
        # Ambil seluruh histori interaksi user beserta judul filmnya dalam satu JOIN query
        stmt = (
            select(
                Interaction.item_id,
                Interaction.interaction_type,
                Interaction.rating,
                Item.title,
            )
            .join(Item, Item.item_id == Interaction.item_id)
            .where(Interaction.user_id == user_id)
        )
        rows = self.db.execute(stmt).all()
        return [
            (
                int(row[0]),
                row[1],
                float(row[2]) if row[2] is not None else None,
                str(row[3]),
            )
            for row in rows
        ]

    def list_by_user(
        self,
        user_id: int,
        page: int,
        size: int,
        interaction_type: InteractionType | None = None,
    ) -> tuple[list[Interaction], int]:
        # Ambil riwayat interaksi milik user dengan eager loading item (bebas N+1)
        filters = [Interaction.user_id == user_id]
        if interaction_type is not None:
            filters.append(Interaction.interaction_type == interaction_type)

        total = int(self.db.scalar(select(func.count()).select_from(Interaction).where(*filters)) or 0)
        stmt = (
            select(Interaction)
            .options(selectinload(Interaction.item))
            .where(*filters)
            .order_by(Interaction.interacted_at.desc(), Interaction.interaction_id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        return list(self.db.scalars(stmt).all()), total

    def list_by_item(
        self,
        item_id: int,
        page: int,
        size: int,
        interaction_type: InteractionType | None = None,
    ) -> tuple[list[Interaction], int]:
        # Ambil daftar interaksi pada film tertentu dengan eager loading user (bebas N+1)
        filters = [Interaction.item_id == item_id]
        if interaction_type is not None:
            filters.append(Interaction.interaction_type == interaction_type)

        total = int(self.db.scalar(select(func.count()).select_from(Interaction).where(*filters)) or 0)
        stmt = (
            select(Interaction)
            .options(selectinload(Interaction.user))
            .where(*filters)
            .order_by(Interaction.interacted_at.desc(), Interaction.interaction_id.desc())
            .offset((page - 1) * size)
            .limit(size)
        )
        return list(self.db.scalars(stmt).all()), total

    def create(
        self,
        user_id: int,
        item_id: int,
        interaction_type: InteractionType,
        rating: float | None = None,
    ) -> Interaction:
        # Tambahkan catatan interaksi baru ke sesi transaksi aktif
        interaction = Interaction(
            user_id=user_id,
            item_id=item_id,
            interaction_type=interaction_type,
            rating=rating,
        )
        self.db.add(interaction)
        self.db.flush()
        return interaction

    def delete(self, interaction: Interaction) -> None:
        # Hapus catatan interaksi pada sesi transaksi aktif
        self.db.delete(interaction)
        self.db.flush()

    def calculate_item_stats(self, item_id: int) -> tuple[float, int, int]:
        # Hitung ulang rata-rata rating, jumlah rating, dan total interaksi film dalam satu query
        rating_expr = case(
            (Interaction.interaction_type == InteractionType.RATING, Interaction.rating)
        )
        rating_flag_expr = case(
            (Interaction.interaction_type == InteractionType.RATING, 1),
            else_=0,
        )
        stmt = select(
            func.coalesce(func.avg(rating_expr), 0.0),
            func.coalesce(func.sum(rating_flag_expr), 0),
            func.count(Interaction.interaction_id),
        ).where(Interaction.item_id == item_id)

        avg_rating, rating_count, interaction_count = self.db.execute(stmt).one()
        return round(float(avg_rating), 4), int(rating_count), int(interaction_count)