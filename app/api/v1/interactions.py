from fastapi import APIRouter, Depends, Query, Response, status
from sqlalchemy.orm import Session

from app.core.dependencies import get_current_user
from app.database.session import get_db
from app.models.interaction import InteractionType
from app.models.user import User
from app.schemas.common import PaginatedResponse
from app.schemas.interaction import (
    InteractionCreateRequest,
    InteractionResponse,
    InteractionUpdateRequest,
    ItemInteractionResponse,
)
from app.services.interaction_service import InteractionService

router = APIRouter(tags=["Interactions"])


@router.post(
    "/interactions",
    response_model=InteractionResponse,
    status_code=status.HTTP_201_CREATED,
)
def create_interaction(
    payload: InteractionCreateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InteractionResponse:
    # Catat interaksi baru (RATING atau VIEW) untuk pengguna yang sedang login
    return InteractionService(db).create_interaction(current_user, payload)


@router.get(
    "/interactions/me",
    response_model=PaginatedResponse[InteractionResponse],
    status_code=status.HTTP_200_OK,
)
def list_my_interactions(
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    interaction_type: InteractionType | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> PaginatedResponse[InteractionResponse]:
    # Tampilkan riwayat interaksi pengguna aktif dengan filter tipe opsional
    return InteractionService(db).list_my_interactions(
        user=current_user,
        page=page,
        size=size,
        interaction_type=interaction_type,
    )


@router.patch(
    "/interactions/{interaction_id}",
    response_model=InteractionResponse,
    status_code=status.HTTP_200_OK,
)
def update_interaction(
    interaction_id: int,
    payload: InteractionUpdateRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> InteractionResponse:
    # Ubah nilai rating pada interaksi milik pengguna aktif
    return InteractionService(db).update_interaction(interaction_id, current_user, payload)


@router.delete(
    "/interactions/{interaction_id}",
    status_code=status.HTTP_204_NO_CONTENT,
)
def delete_interaction(
    interaction_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
) -> Response:
    # Hapus interaksi berdasarkan ID (pemilik interaksi atau ADMIN)
    InteractionService(db).delete_interaction(interaction_id, current_user)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.get(
    "/items/{item_id}/interactions",
    response_model=PaginatedResponse[ItemInteractionResponse],
    status_code=status.HTTP_200_OK,
)
def list_item_interactions(
    item_id: int,
    page: int = Query(default=1, ge=1),
    size: int = Query(default=20, ge=1, le=100),
    interaction_type: InteractionType | None = Query(default=None),
    db: Session = Depends(get_db),
) -> PaginatedResponse[ItemInteractionResponse]:
    # Tampilkan riwayat interaksi pada suatu film dengan pagination
    return InteractionService(db).list_item_interactions(
        item_id=item_id,
        page=page,
        size=size,
        interaction_type=interaction_type,
    )