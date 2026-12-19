from sqlalchemy.orm import Session

from app.ml.model_manager import ModelManager
from app.repositories.training_repository import TrainingRepository
from app.schemas.admin import (
    ModelMetricsResponse,
    ModelRunResponse,
    ModelStatusResponse,
)


class TrainingService:
    def __init__(self, db: Session) -> None:
        self.db = db
        self.model_manager = ModelManager(db)
        self.training_repo = TrainingRepository(db)

    def trigger_retrain(self, triggered_by: int | None, top_k: int = 50) -> ModelRunResponse:
        # Jalankan pelatihan ulang model rekomendasi dan kembalikan metadata versi baru
        result = self.model_manager.train_and_activate(triggered_by=triggered_by, top_k=top_k)
        active_run = self.training_repo.get_active_run()
        if active_run is not None and active_run.model_version == result.model_version:
            return ModelRunResponse.model_validate(active_run)

        latest = self.training_repo.get_latest_run()
        return ModelRunResponse.model_validate(latest)

    def get_model_status(self) -> ModelStatusResponse:
        # Kembalikan informasi model aktif dan eksekusi training terakhir
        active = self.training_repo.get_active_run()
        latest = self.training_repo.get_latest_run()
        return ModelStatusResponse(
            active_model=ModelRunResponse.model_validate(active) if active else None,
            latest_run=ModelRunResponse.model_validate(latest) if latest else None,
        )

    def get_model_metrics(self) -> ModelMetricsResponse:
        # Ambil hasil evaluasi metrik (Precision@K, Recall@K, NDCG@K) dari model aktif
        active = self.training_repo.get_active_run()
        if not active:
            return ModelMetricsResponse(model_version=None, metrics={})
        return ModelMetricsResponse(
            model_version=active.model_version,
            metrics=active.metrics or {},
        )