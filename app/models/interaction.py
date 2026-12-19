from datetime import datetime
from enum import StrEnum
from typing import TYPE_CHECKING

from sqlalchemy import (
    BigInteger,
    CheckConstraint,
    Computed,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Index,
    SmallInteger,
    UniqueConstraint,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.item import Item
    from app.models.user import User


class InteractionType(StrEnum):
    RATING = "RATING"
    VIEW = "VIEW"


class Interaction(Base):
    __tablename__ = "interactions"
    __table_args__ = (
        CheckConstraint(
            "(interaction_type = 'RATING' AND rating >= 1.0 AND rating <= 5.0) "
            "OR (interaction_type = 'VIEW' AND rating IS NULL)",
            name="rating_rules",
        ),
        UniqueConstraint(
            "user_id",
            "item_id",
            "active_rating_flag",
            name="uq_interactions_one_active_rating",
        ),
        Index("ix_interactions_user_item", "user_id", "item_id"),
        Index("ix_interactions_item_interacted_at", "item_id", "interacted_at"),
    )

    interaction_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    user_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("users.user_id", ondelete="CASCADE"), nullable=False
    )
    item_id: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("items.item_id", ondelete="CASCADE"), nullable=False
    )
    interaction_type: Mapped[InteractionType] = mapped_column(
        SAEnum(InteractionType, native_enum=False, length=20, name="interaction_type"),
        nullable=False,
    )
    rating: Mapped[float | None] = mapped_column(Float, nullable=True)
    interacted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    # Bernilai 1 khusus untuk RATING agar constraint UNIQUE membatasi 1 rating aktif per user-item
    active_rating_flag: Mapped[int | None] = mapped_column(
        SmallInteger,
        Computed(
            "CASE WHEN interaction_type = 'RATING' THEN 1 ELSE NULL END",
            persisted=True,
        ),
        nullable=True,
    )

    user: Mapped["User"] = relationship(back_populates="interactions")
    item: Mapped["Item"] = relationship(back_populates="interactions")