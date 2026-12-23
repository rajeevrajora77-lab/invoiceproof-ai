from typing import Annotated
from urllib.parse import quote

from fastapi import APIRouter, Form, Response, UploadFile

from app.api.deps import AppSettings, CurrentUser, Db, Storage
from app.schemas.document import (
    ClassificationUpdate,
    Disposition,
    DocumentCategory,
    DocumentOut,
)
from app.services import document_service

router = APIRouter(tags=["documents"])


@router.post(
    "/transactions/{transaction_id}/documents", status_code=201, response_model=DocumentOut
)
def upload_document(
    transaction_id: str,
    file: UploadFile,
    db: Db,
    storage: Storage,
    settings: AppSettings,
    user: CurrentUser,
    category: Annotated[DocumentCategory, Form()] = DocumentCategory.OTHER,
):
    return document_service.upload(
        db,
        storage,
        user,
        transaction_id,
        file.filename or "",
        file.file,
        category,
        settings.max_upload_bytes,
    )


@router.get("/transactions/{transaction_id}/documents", response_model=list[DocumentOut])
def list_documents(transaction_id: str, db: Db, user: CurrentUser):
    return document_service.list_documents(db, user["organisation_id"], transaction_id)


@router.get("/documents/{document_id}", response_model=DocumentOut)
def get_document(document_id: str, db: Db, user: CurrentUser):
    return document_service.get(db, user["organisation_id"], document_id)


@router.get("/documents/{document_id}/download", response_class=Response)
def download_document(
    document_id: str,
    db: Db,
    storage: Storage,
    user: CurrentUser,
    disposition: Disposition = Disposition.ATTACHMENT,
):
    document, content = document_service.open_file(db, storage, user, document_id, disposition)
    name = quote(document["original_filename"], safe="")
    return Response(
        content,
        media_type=document["mime_type"],
        headers={
            "Content-Disposition": f"{disposition.value}; filename*=UTF-8''{name}",
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


@router.patch("/documents/{document_id}/classification", response_model=DocumentOut)
def update_classification(
    document_id: str, payload: ClassificationUpdate, db: Db, user: CurrentUser
):
    return document_service.update_category(db, user, document_id, payload.category)
