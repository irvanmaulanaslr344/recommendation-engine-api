import time

from fastapi import status
from sqlalchemy.orm import Session

from app.cache.redis_client import redis_client
from app.core.exceptions import AppException
from app.core.logging import get_logger
from app.ml.recommender import generate_item_based_recommendations
from app.models.interaction import InteractionType
from app.repositories.interaction_repository import InteractionRepository
from app.repositories.item_repository import ItemRepository
from app.repositories.similarity_repository import SimilarityRepository
from app.repositories.training_repository import TrainingRepository
from app.repositories.user_repository import UserRepository
from app.schemas.recommendation import (
    PopularItemResponse,
    PopularItemsResponse,
    RecommendationListResponse,
    RecommendedItemResponse,
    SimilarItemResponse,
    SimilarItemsResponse,
)

logger = get_logger(__name__)

IMPLICIT_VIEW_WEIGHT = 3.0
RECOMMENDATIONS_CACHE_TTL = 180
SIMILAR_ITEMS_CACHE_TTL = 600
POPULAR_ITEMS_CACHE_TTL = 300


class RecommendationService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.user_repo = UserRepository(db)
        self.item_repo = ItemRepository(db)
        self.interaction_repo = InteractionRepository(db)
        self.similarity_repo = SimilarityRepository(db)
        self.training_repo = TrainingRepository(db)
        self.last_cache_status: str = "MISS"

    def _build_user_signals(
        self,
        user_id: int,
    ) -> tuple[dict[int, float], set[int], dict[int, str]]:
        # Ubah histori interaksi user menjadi bobot preferensi, set item terkonsumsi, dan peta judul
        raw_signals = self.interaction_repo.get_user_interaction_signals(user_id)
        user_preferences: dict[int, float] = {}
        consumed_item_ids: set[int] = set()
        source_titles: dict[int, str] = {}

        for item_id, interaction_type, rating, title in raw_signals:
            consumed_item_ids.add(item_id)
            source_titles[item_id] = title

            if interaction_type == InteractionType.RATING and rating is not None:
                user_preferences[item_id] = rating
            elif interaction_type == InteractionType.VIEW and item_id not in user_preferences:
                user_preferences[item_id] = IMPLICIT_VIEW_WEIGHT

        return user_preferences, consumed_item_ids, source_titles

    def _cold_start_recommendations(
        self,
        user_id: int,
        top_n: int,
        exclude_item_ids: set[int],
    ) -> tuple[list[RecommendedItemResponse], str]:
        # Fallback Cold Start: utamakan preferensi genre user, lalu lengkapi dengan item populer
        user = self.user_repo.get_by_id(user_id)
        preferred_genre = (
            user.profile.preferred_genre.strip()
            if user and user.profile and user.profile.preferred_genre
            else None
        )

        recommendations: list[RecommendedItemResponse] = []
        used_ids = set(exclude_item_ids)
        strategy = "cold_start_popular"

        if preferred_genre:
            genre_items = self.item_repo.get_popular_items(
                limit=top_n,
                genre=preferred_genre,
                exclude_item_ids=list(used_ids),
            )
            if genre_items:
                strategy = "cold_start_genre"
                for item, pop_score in genre_items:
                    used_ids.add(item.item_id)
                    recommendations.append(
                        RecommendedItemResponse(
                            item_id=item.item_id,
                            title=item.title,
                            genre=item.genre,
                            release_year=item.release_year,
                            score=round(min(pop_score / 5.0, 1.0), 4),
                            reason=f"Popular in your preferred genre ({preferred_genre})",
                        )
                    )

        remaining = top_n - len(recommendations)
        if remaining > 0:
            popular_items = self.item_repo.get_popular_items(
                limit=remaining,
                exclude_item_ids=list(used_ids),
            )
            for item, pop_score in popular_items:
                recommendations.append(
                    RecommendedItemResponse(
                        item_id=item.item_id,
                        title=item.title,
                        genre=item.genre,
                        release_year=item.release_year,
                        score=round(min(pop_score / 5.0, 1.0), 4),
                        reason="Popular among all users",
                    )
                )

        return recommendations, strategy

    def get_recommendations(
        self,
        user_id: int,
        top_n: int = 10,
        verify_user_exists: bool = False,
    ) -> RecommendationListResponse:
        # Hasilkan Top-N rekomendasi personal dengan Redis caching dan fallback Cold Start
        start_time = time.perf_counter()

        if verify_user_exists and self.user_repo.get_by_id(user_id) is None:
            raise AppException(
                code="USER_NOT_FOUND",
                message="Pengguna tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        cache_key = f"recommendations:{user_id}:{top_n}"
        cached = redis_client.get_json(cache_key)
        if cached is not None:
            self.last_cache_status = "HIT"
            duration_ms = (time.perf_counter() - start_time) * 1000
            logger.info(
                "Recommendation cache HIT user_id=%s top_n=%d duration=%.2fms",
                user_id,
                top_n,
                duration_ms,
            )
            return RecommendationListResponse.model_validate(cached)

        self.last_cache_status = "MISS"
        active_run = self.training_repo.get_active_run()
        model_version = active_run.model_version if active_run else None
        user_preferences, consumed_item_ids, source_titles = self._build_user_signals(user_id)

        recommendations: list[RecommendedItemResponse] = []
        strategy = "collaborative_filtering"

        if active_run is not None and user_preferences:
            candidates = self.similarity_repo.get_candidates_for_items(
                model_version=active_run.model_version,
                source_item_ids=list(user_preferences.keys()),
                exclude_item_ids=list(consumed_item_ids),
            )
            scored = generate_item_based_recommendations(
                user_preferences=user_preferences,
                consumed_item_ids=consumed_item_ids,
                candidate_similarities=candidates,
                top_n=top_n,
                source_titles=source_titles,
            )
            item_map = self.item_repo.get_by_ids([rec.item_id for rec in scored])
            for rec in scored:
                item = item_map.get(rec.item_id)
                if item is None:
                    continue
                recommendations.append(
                    RecommendedItemResponse(
                        item_id=item.item_id,
                        title=item.title,
                        genre=item.genre,
                        release_year=item.release_year,
                        score=rec.score,
                        reason=rec.reason,
                    )
                )

        if not recommendations:
            recommendations, strategy = self._cold_start_recommendations(
                user_id=user_id,
                top_n=top_n,
                exclude_item_ids=consumed_item_ids,
            )

        response = RecommendationListResponse(
            user_id=user_id,
            model_version=model_version,
            strategy=strategy,
            recommendations=recommendations,
            total=len(recommendations),
        )
        redis_client.set_json(
            cache_key,
            response.model_dump(mode="json"),
            ttl=RECOMMENDATIONS_CACHE_TTL,
        )

        duration_ms = (time.perf_counter() - start_time) * 1000
        logger.info(
            "Recommendation inference user_id=%s strategy=%s model=%s count=%d duration=%.2fms",
            user_id,
            strategy,
            model_version or "none",
            len(recommendations),
            duration_ms,
        )
        return response

    def get_similar_items(self, item_id: int, top_n: int = 10) -> SimilarItemsResponse:
        # Cari film serupa dari Redis terlebih dahulu dengan fallback ke database
        cache_key = f"similar:{item_id}:{top_n}"
        cached = redis_client.get_json(cache_key)
        if cached is not None:
            self.last_cache_status = "HIT"
            return SimilarItemsResponse.model_validate(cached)

        self.last_cache_status = "MISS"
        source_item = self.item_repo.get_by_id(item_id)
        if source_item is None:
            raise AppException(
                code="ITEM_NOT_FOUND",
                message="Item tidak ditemukan",
                status_code=status.HTTP_404_NOT_FOUND,
            )

        active_run = self.training_repo.get_active_run()
        model_version = active_run.model_version if active_run else None
        similar_items: list[SimilarItemResponse] = []

        if active_run is not None:
            rows = self.similarity_repo.get_similar_items(
                model_version=active_run.model_version,
                item_id=item_id,
                limit=top_n,
            )
            similar_items = [
                SimilarItemResponse(
                    item_id=item.item_id,
                    title=item.title,
                    genre=item.genre,
                    release_year=item.release_year,
                    similarity_score=round(score, 4),
                )
                for item, score in rows
                if item.item_id != item_id
            ]

        response = SimilarItemsResponse(
            item_id=source_item.item_id,
            title=source_item.title,
            model_version=model_version,
            similar_items=similar_items,
            total=len(similar_items),
        )
        redis_client.set_json(
            cache_key,
            response.model_dump(mode="json"),
            ttl=SIMILAR_ITEMS_CACHE_TTL,
        )
        return response

    def get_popular_items(self, top_n: int = 10, genre: str | None = None) -> PopularItemsResponse:
        # Kembalikan film populer Bayesian Average dari Redis dengan fallback ke database
        genre_key = genre.strip().lower() if genre and genre.strip() else "all"
        cache_key = f"popular:{genre_key}:{top_n}"
        cached = redis_client.get_json(cache_key)
        if cached is not None:
            self.last_cache_status = "HIT"
            return PopularItemsResponse.model_validate(cached)

        self.last_cache_status = "MISS"
        rows = self.item_repo.get_popular_items(limit=top_n, genre=genre)
        items = [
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
            for item, pop_score in rows
        ]
        response = PopularItemsResponse(genre=genre, items=items, total=len(items))
        redis_client.set_json(
            cache_key,
            response.model_dump(mode="json"),
            ttl=POPULAR_ITEMS_CACHE_TTL,
        )
        return response