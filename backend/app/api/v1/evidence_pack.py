"""Generate and download the Evidence Pack PDF (API-033 and API-034)."""

from fastapi import APIRouter, Response

from app.api.deps import CurrentUser, Db, Session, Storage
from app.schemas.evidence_pack import EvidencePackOut
from app.services import evidence_pack_service

router = APIRouter(prefix="/transactions/{transaction_id}/evidence-pack", tags=["evidence pack"])


@router.post("", response_model=EvidencePackOut)
def generate_evidence_pack(transaction_id: str, db: Db, storage: Storage, session: Session):
    user, organisation = session
    return evidence_pack_service.generate(db, storage, user, organisation, transaction_id)


@router.get("/download", response_class=Response)
def download_evidence_pack(transaction_id: str, db: Db, storage: Storage, user: CurrentUser):
    pack, content = evidence_pack_service.open_latest(db, storage, user, transaction_id)
    return Response(
        content,
        media_type="application/pdf",
        headers={
            # The service builds the name from plain ASCII characters only.
            "Content-Disposition": f'attachment; filename="{pack["filename"]}"',
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )
