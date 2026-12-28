"""Confirm and correct one extracted field (API-023 and API-024)."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.schemas.extraction import ConfirmFieldRequest, CorrectFieldRequest, ExtractedFieldOut
from app.services import review_service

router = APIRouter(prefix="/extracted-fields/{field_id}", tags=["review"])


@router.post("/confirm", response_model=ExtractedFieldOut)
def confirm_field(
    field_id: str, db: Db, user: CurrentUser, payload: ConfirmFieldRequest | None = None
):
    return review_service.confirm(db, user, field_id, payload or ConfirmFieldRequest())


@router.patch("/correct", response_model=ExtractedFieldOut)
def correct_field(field_id: str, payload: CorrectFieldRequest, db: Db, user: CurrentUser):
    return review_service.correct(db, user, field_id, payload)
