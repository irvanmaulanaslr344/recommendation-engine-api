from collections import defaultdict

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.interaction import Interaction, InteractionType
from app.models.item import Item
from app.models.user import User
from app.repositories.item_repository import ItemRepository
from app.repositories.training_repository import TrainingRepository
from app.schemas.admin import (
    GenreStatResponse,
    ModelRunResponse,
    SystemStatisticsResponse,
)
from app.schemas.recommendation import PopularItemResponse


class StatisticsService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.item_repo = ItemRepository(db)
        self.training_repo = TrainingRepository(db)

    def get_system_statistics(self, top_n_popular: int = 5) -> SystemStatisticsResponse:
        # Hitung ringkasan statistik sistem dan film paling populer untuk dashboard admin
        total_users = int(self.db.scalar(select(func.count()).select_from(User)) or 0)
        total_items = int(self.db.scalar(select(func.count()).select_from(Item)) or 0)
        total_interactions = int(
            self.db.scalar(select(func.count()).select_from(Interaction)) or 0
        )
        total_ratings = int(
            self.db.scalar(
                select(func.count())
                .select_from(Interaction)
                .where(Interaction.interaction_type == InteractionType.RATING)
            )
            or 0
        )

        popular_rows = self.item_repo.get_popular_items(limit=top_n_popular)
        top_popular = [
            PopularItemResponse(
                item_id=item.item_id,
                title=item.title,
                genre=item.genre,
                release_year=item.release_year,
                avg_rating=item.avg_rating,
                rating_count=item.rating_count,
                interaction_count=item.interaction_count,
                popularity_score=pop_score,
            )
            for item, pop_score in popular_rows
        ]

        latest_training = self.training_repo.get_latest_run()
        return SystemStatisticsResponse(
            total_users=total_users,
            total_items=total_items,
            total_interactions=total_interactions,
            total_ratings=total_ratings,
            top_popular_items=top_popular,
            latest_training=(
                ModelRunResponse.model_validate(latest_training) if latest_training else None
            ),
        )

    def get_popular_genres(self, limit: int = 10) -> list[GenreStatResponse]:
        # Agregasi jumlah film dan interaksi per genre tunggal (memecah format "Action|Sci-Fi")
        rows = self.db.execute(select(Item.genre, Item.interaction_count)).all()
        item_counts: dict[str, int] = defaultdict(int)
        interaction_counts: dict[str, int] = defaultdict(int)

        for raw_genre, count in rows:
            if not raw_genre:
                continue
            for token in str(raw_genre).split("|"):
                genre_name = token.strip()
                if not genre_name:
                    continue
                item_counts[genre_name] += 1
                interaction_counts[genre_name] += int(count or 0)

        stats = [
            GenreStatResponse(
                genre=genre_name,
                item_count=item_counts[genre_name],
                interaction_count=interaction_counts[genre_name],
            )
            for genre_name in item_counts
        ]
        stats.sort(key=lambda s: (-s.interaction_count, -s.item_count, s.genre))
        return stats[:limit]