from fastapi import APIRouter, Depends, Query, status
from sqlalchemy.orm import Session

from app.core.dependencies import require_admin
from app.database.session import get_db
from app.models.user import User
from app.schemas.admin import (
    GenreStatResponse,
    ModelMetricsResponse,
    ModelRunResponse,
    ModelStatusResponse,
    RetrainRequest,
    SystemStatisticsResponse,
)
from app.services.statistics_service import StatisticsService
from app.services.training_service import TrainingService

router = APIRouter(prefix="/admin", tags=["Admin - Model & Statistics"])


@router.post("/model/retrain", response_model=ModelRunResponse, status_code=status.HTTP_200_OK)
def retrain_model(
    payload: RetrainRequest | None = None,
    admin_user: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ModelRunResponse:
    # Picu pelatihan ulang dan evaluasi model rekomendasi (khusus ADMIN)
    top_k = payload.top_k if payload else 50
    return TrainingService(db).trigger_retrain(triggered_by=admin_user.user_id, top_k=top_k)


@router.get("/model/status", response_model=ModelStatusResponse, status_code=status.HTTP_200_OK)
def get_model_status(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ModelStatusResponse:
    # Periksa model aktif dan riwayat training terakhir (khusus ADMIN)
    return TrainingService(db).get_model_status()


@router.get("/model/metrics", response_model=ModelMetricsResponse, status_code=status.HTTP_200_OK)
def get_model_metrics(
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ModelMetricsResponse:
    # Lihat metrik evaluasi Precision@K, Recall@K, dan NDCG@K model aktif (khusus ADMIN)
    return TrainingService(db).get_model_metrics()


@router.get("/statistics", response_model=SystemStatisticsResponse, status_code=status.HTTP_200_OK)
def get_statistics(
    top_n: int = Query(default=5, ge=1, le=20),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> SystemStatisticsResponse:
    # Tampilkan ringkasan statistik sistem untuk dashboard admin
    return StatisticsService(db).get_system_statistics(top_n_popular=top_n)


@router.get(
    "/statistics/popular-genres",
    response_model=list[GenreStatResponse],
    status_code=status.HTTP_200_OK,
)
def get_popular_genres(
    limit: int = Query(default=10, ge=1, le=30),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> list[GenreStatResponse]:
    # Tampilkan genre paling populer berdasarkan total interaksi (khusus ADMIN)
    return StatisticsService(db).get_popular_genres(limit=limit)