from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.orm import Session

from app.cache.http_cache import build_cached_response
from app.core.dependencies import require_admin
from app.database.session import get_db
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.item import (
    ItemCreateRequest,
    ItemResponse,
    ItemSortField,
    ItemUpdateRequest,
    SortOrder,
)
from app.services.item_service import ItemService

router = APIRouter(prefix="/items", tags=["Items"])


@router.get("", response_model=PaginatedResponse[ItemResponse], status_code=status.HTTP_200_OK)
def list_items(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    search: str | None = Query(default=None, max_length=150),
    genre: str | None = Query(default=None, max_length=100),
    release_year: int | None = Query(default=None, ge=1888, le=2100),
    sort_by: ItemSortField = Query(default="item_id"),
    order: SortOrder = Query(default="asc"),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ItemResponse]:
    # Tampilkan daftar film dengan pencarian judul, filter genre/tahun, sorting, dan pagination
    return ItemService(db).list_items(
        page=page,
        size=size,
        search=search,
        genre=genre,
        release_year=release_year,
        sort_by=sort_by,
        order=order,
    )


@router.get("/{item_id}", response_model=ItemResponse, status_code=status.HTTP_200_OK)
def get_item(item_id: int, request: Request, db: Session = Depends(get_db)) -> Response:
    # Ambil detail satu film dengan Redis cache, ETag, dan Last-Modified
    service = ItemService(db)
    item = service.get_item(item_id)
    return build_cached_response(
        request=request,
        payload=item,
        cache_control="public, max-age=60",
        cache_status=service.last_cache_status,
        last_modified=item.updated_at,
    )


@router.post("", response_model=ItemResponse, status_code=status.HTTP_201_CREATED)
def create_item(
    payload: ItemCreateRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ItemResponse:
    # Tambah data film baru (khusus ADMIN)
    return ItemService(db).create_item(payload)


@router.patch("/{item_id}", response_model=ItemResponse, status_code=status.HTTP_200_OK)
def update_item(
    item_id: int,
    payload: ItemUpdateRequest,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> ItemResponse:
    # Perbarui metadata film (khusus ADMIN)
    return ItemService(db).update_item(item_id, payload)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(
    item_id: int,
    _: User = Depends(require_admin),
    db: Session = Depends(get_db),
) -> Response:
    # Hapus data film berdasarkan ID (khusus ADMIN)
    ItemService(db).delete_item(item_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)