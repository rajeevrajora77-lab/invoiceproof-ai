from fastapi import APIRouter

from app.api.deps import Db

router = APIRouter(tags=["health"])


@router.get("/health")
def health(db: Db) -> dict[str, str]:
    """Report that the API is up and can reach the database."""
    db.command("ping")
    return {"status": "ok", "database": "ok"}
