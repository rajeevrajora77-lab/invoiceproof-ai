from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, Limit, Page, Search
from app.schemas.common import ObjectIdInput
from app.schemas.transaction import (
    ArchiveOut,
    TransactionCreate,
    TransactionCreated,
    TransactionDetail,
    TransactionOut,
    TransactionPage,
    TransactionStatus,
    TransactionUpdate,
)
from app.services import transaction_service

router = APIRouter(prefix="/transactions", tags=["transactions"])


@router.post("", status_code=201, response_model=TransactionCreated)
def create_transaction(payload: TransactionCreate, db: Db, user: CurrentUser):
    return transaction_service.create(db, user, payload)


@router.get("", response_model=TransactionPage)
def list_transactions(
    db: Db,
    user: CurrentUser,
    status: TransactionStatus | None = None,
    buyer_id: ObjectIdInput | None = None,
    search: Search = None,
    page: Page = 1,
    limit: Limit = 20,
):
    items, total = transaction_service.list_transactions(
        db,
        user["organisation_id"],
        status=status,
        buyer_id=buyer_id,
        search=search,
        page=page,
        limit=limit,
    )
    return {"items": items, "page": page, "limit": limit, "total": total}


@router.get("/{transaction_id}", response_model=TransactionDetail)
def get_transaction(transaction_id: str, db: Db, user: CurrentUser):
    return transaction_service.get_detail(db, user["organisation_id"], transaction_id)


@router.patch("/{transaction_id}", response_model=TransactionOut)
def update_transaction(transaction_id: str, payload: TransactionUpdate, db: Db, user: CurrentUser):
    return transaction_service.update(db, user, transaction_id, payload)


@router.post("/{transaction_id}/archive", response_model=ArchiveOut)
def archive_transaction(transaction_id: str, db: Db, user: CurrentUser):
    return transaction_service.archive(db, user, transaction_id)
