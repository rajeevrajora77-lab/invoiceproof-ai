"""Request and response models for Communication Copilot drafts (API-032)."""

from typing import Annotated, Literal

from pydantic import BaseModel, Field, StringConstraints

from app.schemas.common import RequestModel

DraftType = Literal["payment_follow_up", "clarification"]
DraftTone = Literal["polite", "firm", "neutral"]


class CopilotDraftRequest(RequestModel):
    draft_type: DraftType
    tone: DraftTone = "polite"
    focus_note: Annotated[str, StringConstraints(strip_whitespace=True, max_length=500)] | None = (
        None
    )


class _DraftPayload(BaseModel):
    subject: str = Field(min_length=1, max_length=200)
    body: str = Field(min_length=1, max_length=5000)


class CopilotDraftOut(BaseModel):
    draft_type: DraftType
    subject: str
    body: str
    requires_human_approval: bool = True
    auto_sent: bool = False
    notice: str = "Draft only. Review carefully before copying and sending externally."
