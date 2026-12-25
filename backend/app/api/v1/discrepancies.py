"""Read one discrepancy and decide about it (API-028 and API-029)."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db
from app.schemas.matching import DiscrepancyOut, DiscrepancyUpdate
from app.services import discrepancy_service

router = APIRouter(prefix="/discrepancies/{discrepancy_id}", tags=["matching"])


@router.get("", response_model=DiscrepancyOut)
def get_discrepancy(discrepancy_id: str, db: Db, user: CurrentUser):
    return discrepancy_service.get(db, user["organisation_id"], discrepancy_id)


@router.patch("", response_model=DiscrepancyOut)
def update_discrepancy(discrepancy_id: str, payload: DiscrepancyUpdate, db: Db, user: CurrentUser):
    return discrepancy_service.update(db, user, discrepancy_id, payload)
