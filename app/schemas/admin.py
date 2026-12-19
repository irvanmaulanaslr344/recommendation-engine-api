from datetime import datetime
from typing import Any
from pydantic import BaseModel, ConfigDict, Field

from app.models.model_training import TrainingStatus
from app.schemas.recommendation import PopularItemResponse


class RetrainRequest(BaseModel):
    top_k: int = Field(default=50, ge=5, le=200)


class ModelRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    training_id: int
    model_version: str
    status: TrainingStatus
    is_active: bool
    interaction_count: int
    item_count: int
    metrics: dict[str, Any] | None = None
    error_message: str | None = None
    started_at: datetime
    completed_at: datetime | None = None


class ModelStatusResponse(BaseModel):
    active_model: ModelRunResponse | None = None
    latest_run: ModelRunResponse | None = None


class ModelMetricsResponse(BaseModel):
    model_version: str | None = None
    metrics: dict[str, Any] = {}


class GenreStatResponse(BaseModel):
    genre: str
    item_count: int
    interaction_count: int


class SystemStatisticsResponse(BaseModel):
    total_users: int
    total_items: int
    total_interactions: int
    total_ratings: int
    top_popular_items: list[PopularItemResponse]
    latest_training: ModelRunResponse | None = None