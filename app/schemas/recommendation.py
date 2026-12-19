from pydantic import BaseModel


class RecommendedItemResponse(BaseModel):
    item_id: int
    title: str
    genre: str
    release_year: int | None = None
    score: float
    reason: str


class RecommendationListResponse(BaseModel):
    user_id: int
    model_version: str | None = None
    strategy: str
    recommendations: list[RecommendedItemResponse]
    total: int


class SimilarItemResponse(BaseModel):
    item_id: int
    title: str
    genre: str
    release_year: int | None = None
    similarity_score: float


class SimilarItemsResponse(BaseModel):
    item_id: int
    title: str
    model_version: str | None = None
    similar_items: list[SimilarItemResponse]
    total: int


class PopularItemResponse(BaseModel):
    item_id: int
    title: str
    genre: str
    release_year: int | None = None
    avg_rating: float
    rating_count: int
    interaction_count: int
    popularity_score: float


class PopularItemsResponse(BaseModel):
    genre: str | None = None
    items: list[PopularItemResponse]
    total: int