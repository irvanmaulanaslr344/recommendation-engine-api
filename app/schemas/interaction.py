from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.models.interaction import InteractionType


class InteractionCreateRequest(BaseModel):
    item_id: int = Field(gt=0)
    interaction_type: InteractionType
    rating: float | None = Field(default=None, ge=1.0, le=5.0)

    @model_validator(mode="after")
    def validate_rating_by_type(self) -> "InteractionCreateRequest":
        # Pastikan RATING wajib membawa nilai 1-5 dan VIEW tidak membawa rating
        if self.interaction_type == InteractionType.RATING and self.rating is None:
            raise ValueError("Rating wajib diisi (skala 1-5) untuk interaksi RATING")
        if self.interaction_type == InteractionType.VIEW and self.rating is not None:
            raise ValueError("Rating harus kosong untuk interaksi VIEW")
        return self


class InteractionUpdateRequest(BaseModel):
    rating: float = Field(ge=1.0, le=5.0)


class InteractionItemSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: int
    title: str
    genre: str
    release_year: int | None = None


class InteractionUserSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    user_id: int
    username: str


class InteractionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    interaction_id: int
    user_id: int
    item_id: int
    interaction_type: InteractionType
    rating: float | None = None
    interacted_at: datetime
    item: InteractionItemSummary | None = None


class ItemInteractionResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    interaction_id: int
    user_id: int
    item_id: int
    interaction_type: InteractionType
    rating: float | None = None
    interacted_at: datetime
    user: InteractionUserSummary | None = None