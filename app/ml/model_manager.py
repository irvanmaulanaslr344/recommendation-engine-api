from dataclasses import dataclass
import time

from fastapi import status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.cache.redis_client import redis_client
from app.core.exceptions import AppException
from app.core.logging import get_logger
from app.ml.evaluator import evaluate_top_k_metrics
from app.ml.matrix_builder import build_user_item_matrix
from app.ml.similarity import compute_top_k_similarities
from app.models.interaction import Interaction, InteractionType
from app.models.model_training import ModelTrainingRun
from app.repositories.similarity_repository import SimilarityRepository
from app.repositories.training_repository import TrainingRepository

logger = get_logger(__name__)


@dataclass(frozen=True)
class TrainingResult:
    model_version: str
    interaction_count: int
    item_count: int
    similarity_pairs: int
    duration_seconds: float
    metrics: dict[str, float | int]


class ModelManager:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.training_repo = TrainingRepository(db)
        self.similarity_repo = SimilarityRepository(db)

    def get_active_run(self) -> ModelTrainingRun | None:
        # Ambil metadata model rekomendasi yang sedang aktif di database
        return self.training_repo.get_active_run()

    def _load_rating_records(self) -> list[tuple[int, int, float, int]]:
        # Ambil seluruh rating aktif beserta timestamp UNIX untuk training dan evaluasi kronologis
        stmt = select(
            Interaction.user_id,
            Interaction.item_id,
            Interaction.rating,
            Interaction.interacted_at,
        ).where(
            Interaction.interaction_type == InteractionType.RATING,
            Interaction.rating.is_not(None),
        )
        rows = self.db.execute(stmt).all()
        return [
            (
                int(row[0]),
                int(row[1]),
                float(row[2]),
                int(row[3].timestamp()) if row[3] is not None else 0,
            )
            for row in rows
        ]

    def train_and_activate(
        self,
        triggered_by: int | None = None,
        top_k: int = 50,
    ) -> TrainingResult:
        # Latih ulang model, evaluasi metrik Top-K, dan aktifkan hanya jika seluruh tahap sukses
        start_time = time.perf_counter()
        model_version = self.training_repo.get_next_model_version()
        run = self.training_repo.create_run(model_version=model_version, triggered_by=triggered_by)
        self.db.commit()

        logger.info("Starting model training: version=%s", model_version)

        try:
            records_with_ts = self._load_rating_records()
            if not records_with_ts:
                raise ValueError("Data rating kosong. Import dataset atau tambah rating terlebih dahulu")

            train_records = [(u, i, r) for u, i, r, _ in records_with_ts]
            user_item = build_user_item_matrix(train_records)
            similarity_pairs = compute_top_k_similarities(user_item, top_k=top_k)
            if not similarity_pairs:
                raise ValueError("Similarity matrix tidak menghasilkan pasangan item yang valid")

            eval_metrics = evaluate_top_k_metrics(records_with_ts, k=10, top_k_sim=top_k)
            inserted_pairs = self.similarity_repo.bulk_insert(model_version, similarity_pairs)
            duration_seconds = round(time.perf_counter() - start_time, 3)

            metrics: dict[str, float | int] = {
                "top_k": top_k,
                "user_count": len(user_item.user_ids),
                "similarity_pairs": inserted_pairs,
                "training_duration_seconds": duration_seconds,
                **eval_metrics,
            }
            self.training_repo.activate_run(
                run=run,
                interaction_count=user_item.interaction_count,
                item_count=len(user_item.item_ids),
                metrics=metrics,
            )
            self.db.commit()
        except Exception as exc:
            self.db.rollback()
            failed_run = self.db.get(ModelTrainingRun, run.training_id)
            if failed_run is not None:
                self.similarity_repo.delete_by_version(model_version)
                self.training_repo.fail_run(failed_run, str(exc))
                self.db.commit()

            logger.error("Model training failed for version=%s: %s", model_version, exc)
            raise AppException(
                code="MODEL_TRAINING_FAILED",
                message=f"Proses training gagal: {exc}",
                status_code=status.HTTP_400_BAD_REQUEST,
            ) from exc

        redis_client.delete_pattern("recommendations:*")
        redis_client.delete_pattern("similar:*")
        logger.info(
            "Model %s activated (%d interactions, %d items, %.3fs, P@10=%.4f, NDCG@10=%.4f)",
            model_version,
            user_item.interaction_count,
            len(user_item.item_ids),
            duration_seconds,
            eval_metrics["precision_at_k"],
            eval_metrics["ndcg_at_k"],
        )

        return TrainingResult(
            model_version=model_version,
            interaction_count=user_item.interaction_count,
            item_count=len(user_item.item_ids),
            similarity_pairs=inserted_pairs,
            duration_seconds=duration_seconds,
            metrics=metrics,
        )