"""Communication Copilot endpoint (API-032)."""

from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, Provider
from app.schemas.copilot import CopilotDraftOut, CopilotDraftRequest
from app.services import copilot_service

router = APIRouter(prefix="/transactions/{transaction_id}/copilot", tags=["copilot"])


@router.post("/draft", response_model=CopilotDraftOut)
def draft_message(
    transaction_id: str,
    payload: CopilotDraftRequest,
    db: Db,
    provider: Provider,
    user: CurrentUser,
):
    return copilot_service.generate_draft(db, provider, user, transaction_id, payload)
