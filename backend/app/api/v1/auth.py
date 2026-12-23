from fastapi import APIRouter

from app.api.deps import AppSettings, CurrentUser, Db, Session
from app.core.config import Settings
from app.core.security import create_access_token
from app.schemas.auth import LoginRequest, MessageOut, RegisterRequest, SessionOut, TokenOut
from app.services import auth_service

router = APIRouter(prefix="/auth", tags=["auth"])


def _token_response(settings: Settings, user: dict, organisation: dict) -> dict:
    token = create_access_token(settings, user)
    return {"access_token": token, "user": user, "organisation": organisation}


@router.post("/register", status_code=201, response_model=TokenOut)
def register(payload: RegisterRequest, db: Db, settings: AppSettings):
    return _token_response(settings, *auth_service.register_owner(db, payload))


@router.post("/login", response_model=TokenOut)
def login(payload: LoginRequest, db: Db, settings: AppSettings):
    return _token_response(settings, *auth_service.authenticate(db, payload))


@router.get("/me", response_model=SessionOut)
def me(session: Session):
    user, organisation = session
    return {"user": user, "organisation": organisation}


@router.post("/logout", response_model=MessageOut)
def logout(_: CurrentUser):
    return {"message": "Logged out. Discard access token on client."}
