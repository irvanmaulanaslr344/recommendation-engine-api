from datetime import datetime
from typing import TYPE_CHECKING

from sqlalchemy import BigInteger, CheckConstraint, DateTime, Float, Index, Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database.base import Base

if TYPE_CHECKING:
    from app.models.interaction import Interaction


class Item(Base):
    __tablename__ = "items"
    __table_args__ = (
        CheckConstraint(
            "release_year IS NULL OR (release_year >= 1888 AND release_year <= 2100)",
            name="release_year_range",
        ),
        CheckConstraint("avg_rating >= 0.0 AND avg_rating <= 5.0", name="avg_rating_range"),
        CheckConstraint("rating_count >= 0", name="rating_count_non_negative"),
        CheckConstraint("interaction_count >= 0", name="interaction_count_non_negative"),
        Index("ix_items_genre_title", "genre", "title"),
        Index("ix_items_title", "title"),
    )

    item_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    title: Mapped[str] = mapped_column(String(255), nullable=False)
    genre: Mapped[str] = mapped_column(String(150), nullable=False)
    description: Mapped[str | None] = mapped_column(Text, nullable=True)
    release_year: Mapped[int | None] = mapped_column(Integer, nullable=True)
    avg_rating: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    rating_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    interaction_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )

    interactions: Mapped[list["Interaction"]] = relationship(
        back_populates="item", cascade="all, delete-orphan"
    )