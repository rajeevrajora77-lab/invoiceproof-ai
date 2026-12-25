"""Run the checks and read their results (API-025, API-026, API-027 and API-030)."""

from fastapi import APIRouter

from app.api.deps import AppSettings, CurrentUser, Db
from app.schemas.matching import (
    ChecklistOut,
    DiscrepancyList,
    DiscrepancyStatus,
    MatchOut,
    Severity,
    ValidationSummaryOut,
)
from app.services import (
    checklist_service,
    discrepancy_service,
    matching_service,
    transaction_service,
)

router = APIRouter(prefix="/transactions/{transaction_id}", tags=["matching"])


@router.post("/match", response_model=MatchOut)
def run_checks(transaction_id: str, db: Db, settings: AppSettings, user: CurrentUser):
    return matching_service.run(db, user, transaction_id, settings.rounding_tolerance_inr)


@router.get("/validation-summary", response_model=ValidationSummaryOut)
def get_validation_summary(transaction_id: str, db: Db, user: CurrentUser):
    return matching_service.get_summary(db, user["organisation_id"], transaction_id)


@router.get("/discrepancies", response_model=DiscrepancyList)
def list_discrepancies(
    transaction_id: str,
    db: Db,
    user: CurrentUser,
    status: DiscrepancyStatus | None = None,
    severity: Severity | None = None,
):
    return discrepancy_service.list_for_transaction(
        db, user["organisation_id"], transaction_id, status, severity
    )


@router.get("/checklist", response_model=ChecklistOut)
def get_checklist(transaction_id: str, db: Db, user: CurrentUser):
    organisation_id = user["organisation_id"]
    transaction = transaction_service.get(db, organisation_id, transaction_id)
    return checklist_service.get(db, organisation_id, transaction)
