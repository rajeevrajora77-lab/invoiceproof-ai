"""Transaction timeline endpoint (API-031)."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.schemas.timeline import TimelineOut
from app.services import timeline_service

router = APIRouter(prefix="/transactions/{transaction_id}/timeline", tags=["timeline"])


@router.get("", response_model=TimelineOut)
def get_timeline(transaction_id: str, db: Db, user: CurrentUser):
    return timeline_service.get_for_transaction(db, user["organisation_id"], transaction_id)
