from fastapi import APIRouter

from app.api.deps import CurrentUser, Db, Limit, Page, Search
from app.schemas.buyer import BuyerCreate, BuyerOut, BuyerPage, BuyerUpdate
from app.services import buyer_service

router = APIRouter(prefix="/buyers", tags=["buyers"])


@router.post("", status_code=201, response_model=BuyerOut)
def create_buyer(payload: BuyerCreate, db: Db, user: CurrentUser):
    return buyer_service.create(db, user, payload)


@router.get("", response_model=BuyerPage)
def list_buyers(
    db: Db, user: CurrentUser, search: Search = None, page: Page = 1, limit: Limit = 20
):
    items, total = buyer_service.list_buyers(db, user["organisation_id"], search, page, limit)
    return {"items": items, "page": page, "limit": limit, "total": total}


@router.get("/{buyer_id}", response_model=BuyerOut)
def get_buyer(buyer_id: str, db: Db, user: CurrentUser):
    return buyer_service.get(db, user["organisation_id"], buyer_id)


@router.patch("/{buyer_id}", response_model=BuyerOut)
def update_buyer(buyer_id: str, payload: BuyerUpdate, db: Db, user: CurrentUser):
    return buyer_service.update(db, user, buyer_id, payload)
