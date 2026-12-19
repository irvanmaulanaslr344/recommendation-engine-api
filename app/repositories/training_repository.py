from datetime import datetime, timezone
from typing import Any

from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from app.models.model_training import ModelTrainingRun, TrainingStatus


class TrainingRepository:
    def __init__(self, db: Session) -> None:
        self.db = db

    def get_next_model_version(self) -> str:
        # Hasilkan nama versi model berurutan seperti model_v1, model_v2, dst.
        last_id = int(self.db.scalar(select(func.max(ModelTrainingRun.training_id))) or 0)
        return f"model_v{last_id + 1}"

    def create_run(self, model_version: str, triggered_by: int | None = None) -> ModelTrainingRun:
        # Catat dimulainya proses training baru dengan status RUNNING
        run = ModelTrainingRun(
            model_version=model_version,
            triggered_by=triggered_by,
            status=TrainingStatus.RUNNING,
            is_active=False,
        )
        self.db.add(run)
        self.db.flush()
        return run

    def get_active_run(self) -> ModelTrainingRun | None:
        # Ambil versi model yang sedang aktif melayani inference rekomendasi
        stmt = (
            select(ModelTrainingRun)
            .where(
                ModelTrainingRun.is_active.is_(True),
                ModelTrainingRun.status == TrainingStatus.SUCCESS,
            )
            .order_by(ModelTrainingRun.training_id.desc())
            .limit(1)
        )
        return self.db.scalar(stmt)

    def get_latest_run(self) -> ModelTrainingRun | None:
        # Ambil catatan training paling baru terlepas dari status akhirnya
        stmt = select(ModelTrainingRun).order_by(ModelTrainingRun.training_id.desc()).limit(1)
        return self.db.scalar(stmt)

    def activate_run(
        self,
        run: ModelTrainingRun,
        interaction_count: int,
        item_count: int,
        metrics: dict[str, Any] | None = None,
    ) -> ModelTrainingRun:
        # Nonaktifkan model lama dan aktifkan model baru dalam transaksi yang sama
        self.db.execute(
            update(ModelTrainingRun)
            .where(ModelTrainingRun.is_active.is_(True))
            .values(is_active=False)
        )
        run.status = TrainingStatus.SUCCESS
        run.is_active = True
        run.interaction_count = interaction_count
        run.item_count = item_count
        run.metrics = metrics
        run.error_message = None
        run.completed_at = datetime.now(timezone.utc)
        self.db.flush()
        return run

    def fail_run(self, run: ModelTrainingRun, error_message: str) -> ModelTrainingRun:
        # Tandai training gagal tanpa menyentuh model aktif sebelumnya
        run.status = TrainingStatus.FAILED
        run.is_active = False
        run.error_message = error_message[:2000]
        run.completed_at = datetime.now(timezone.utc)
        self.db.flush()
        return run