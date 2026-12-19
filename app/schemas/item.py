from datetime import datetime
from typing import Literal
from pydantic import BaseModel, ConfigDict, Field

ItemSortField = Literal[
    "item_id",
    "title",
    "release_year",
    "avg_rating",
    "interaction_count",
    "created_at",
]
SortOrder = Literal["asc", "desc"]


class ItemCreateRequest(BaseModel):
    title: str = Field(min_length=1, max_length=255)
    genre: str = Field(min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    release_year: int | None = Field(default=None, ge=1888, le=2100)


class ItemUpdateRequest(BaseModel):
    title: str | None = Field(default=None, min_length=1, max_length=255)
    genre: str | None = Field(default=None, min_length=1, max_length=150)
    description: str | None = Field(default=None, max_length=2000)
    release_year: int | None = Field(default=None, ge=1888, le=2100)


class ItemResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    item_id: int
    title: str
    genre: str
    description: str | None = None
    release_year: int | None = None
    avg_rating: float
    rating_count: int
    interaction_count: int
    created_at: datetime
    updated_at: datetime