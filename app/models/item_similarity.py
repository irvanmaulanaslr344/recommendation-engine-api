from sqlalchemy import BigInteger, CheckConstraint, Float, ForeignKey, Index, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from app.database.base import Base


class ItemSimilarity(Base):
    __tablename__ = "item_similarities"
    __table_args__ = (
        CheckConstraint("item_id_a <> item_id_b", name="no_self_similarity"),
        CheckConstraint(
            "similarity_score >= -1.0 AND similarity_score <= 1.0",
            name="similarity_score_range",
        ),
        UniqueConstraint(
            "model_version",
            "item_id_a",
            "item_id_b",
            name="uq_item_similarities_version_pair",
        ),
        Index(
            "ix_item_similarities_version_item_score",
            "model_version",
            "item_id_a",
            "similarity_score",
        ),
    )

    similarity_id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    model_version: Mapped[str] = mapped_column(String(50), nullable=False)
    item_id_a: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("items.item_id", ondelete="CASCADE"), nullable=False
    )
    item_id_b: Mapped[int] = mapped_column(
        BigInteger, ForeignKey("items.item_id", ondelete="CASCADE"), nullable=False
    )
    similarity_score: Mapped[float] = mapped_column(Float, nullable=False)