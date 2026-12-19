from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.cache.http_cache import build_cached_response
from app.core.dependencies import get_current_user, require_admin
from app.database.session import get_db
from app.models.user import User
from app.schemas.recommendation import (
    PopularItemsResponse,
    RecommendationListResponse,
    SimilarItemsResponse,
)
from app.services.recommendation_service import RecommendationService

router = APIRouter(tags=["Recommendations"])


@router.get(
    "/recommendations/me",
    response_model=RecommendationListResponse,
    status_code=status.HTTP_200_OK,
)
def get_my_recommendations(
    request: Request,
    n: int = Query(default=10, ge=1, le=50),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    # Ambil Top-N rekomendasi personal dengan kebijakan private caching dan ETag
    service = RecommendationService(db)
    data = service.get_recommendations(
        user_id=current_user.user_id,
        top_n=n,
        verify_user_exists=False,
    )
    return build_cached_response(
        request=request,
        payload=data,
        cache_control="private, max-age=60",
        cache_status=service.last_cache_status,
        vary="Authorization, Cookie",
    )


@router.get(
    "/recommendations/{user_id}",
    response_model=RecommendationListResponse,
    status_code=status.HTTP_200_OK,
)
def get_user_recommendations(
    user_id: int,
    request: Request,
    n: int = Query(default=10, ge=1, le=50),
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    # Ambil Top-N rekomendasi untuk pengguna tertentu (khusus ADMIN) dengan private caching
    service = RecommendationService(db)
    data = service.get_recommendations(
        user_id=user_id,
        top_n=n,
        verify_user_exists=True,
    )
    return build_cached_response(
        request=request,
        payload=data,
        cache_control="private, max-age=60",
        cache_status=service.last_cache_status,
        vary="Authorization, Cookie",
    )


@router.get(
    "/similar/{item_id}",
    response_model=SimilarItemsResponse,
    status_code=status.HTTP_200_OK,
)
def get_similar_items(
    item_id: int,
    request: Request,
    n: int = Query(default=10, ge=1, le=50),
    db: Session = Depends(get_db),
) -> Response:
    # Ambil daftar film serupa dengan Redis cache dan public HTTP caching
    service = RecommendationService(db)
    data = service.get_similar_items(item_id=item_id, top_n=n)
    return build_cached_response(
        request=request,
        payload=data,
        cache_control="public, max-age=120",
        cache_status=service.last_cache_status,
    )


@router.get(
    "/popular",
    response_model=PopularItemsResponse,
    status_code=status.HTTP_200_OK,
)
def get_popular_items(
    request: Request,
    n: int = Query(default=10, ge=1, le=50),
    genre: str | None = Query(default=None, max_length=100),
    db: Session = Depends(get_db),
) -> Response:
    # Tampilkan film populer Bayesian Average dengan Redis cache dan public HTTP caching
    service = RecommendationService(db)
    data = service.get_popular_items(top_n=n, genre=genre)
    return build_cached_response(
        request=request,
        payload=data,
        cache_control="public, max-age=120",
        cache_status=service.last_cache_status,
    )