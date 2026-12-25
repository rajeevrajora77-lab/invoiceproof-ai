from fastapi import APIRouter, BackgroundTasks

from app.api.deps import AppSettings, CurrentUser, Db, Provider, Storage
from app.schemas.extraction import (
    ExtractedFieldsOut,
    ExtractionRequest,
    ExtractionStarted,
    ExtractionStatusOut,
)
from app.services import extraction_service

router = APIRouter(prefix="/documents/{document_id}", tags=["extraction"])


@router.post("/extract", status_code=202, response_model=ExtractionStarted)
def start_extraction(
    document_id: str,
    tasks: BackgroundTasks,
    db: Db,
    storage: Storage,
    settings: AppSettings,
    provider: Provider,
    user: CurrentUser,
    payload: ExtractionRequest | None = None,
):
    force = payload is not None and payload.force_reextract
    run = extraction_service.start(db, provider, user, document_id, force)
    tasks.add_task(extraction_service.run, db, storage, provider, settings, user, run)
    return {
        "document_id": run["document_id"],
        "processing_status": run["status"],
        "message": "Document extraction started.",
    }


@router.get("/extraction-status", response_model=ExtractionStatusOut)
def get_extraction_status(document_id: str, db: Db, user: CurrentUser):
    return extraction_service.get_status(db, user["organisation_id"], document_id)


@router.get("/extracted-fields", response_model=ExtractedFieldsOut)
def list_extracted_fields(document_id: str, db: Db, user: CurrentUser):
    return extraction_service.list_fields(db, user["organisation_id"], document_id)
