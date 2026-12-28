"""Dependencies shared by the routes."""

from typing import Annotated

from fastapi import Depends, Query, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pymongo.database import Database

from app.ai.provider import AIProvider
from app.core.config import Settings
from app.core.errors import AuthenticationError
from app.core.security import read_access_token
from app.services import auth_service
from app.storage.local import LocalStorage

_bearer = HTTPBearer(auto_error=False)


def get_db(request: Request) -> Database:
    return request.app.state.db


def get_app_settings(request: Request) -> Settings:
    return request.app.state.settings


def get_storage(request: Request) -> LocalStorage:
    return request.app.state.storage


def get_provider(request: Request) -> AIProvider | None:
    return request.app.state.ai_provider


Db = Annotated[Database, Depends(get_db)]
Storage = Annotated[LocalStorage, Depends(get_storage)]
Provider = Annotated[AIProvider | None, Depends(get_provider)]
AppSettings = Annotated[Settings, Depends(get_app_settings)]


def get_session(
    request: Request,
    db: Db,
    settings: AppSettings,
    credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> tuple[dict, dict]:
    """Return (user, organisation) for the token, read fresh from the database."""
    ids = read_access_token(settings, credentials.credentials) if credentials else None
    session = auth_service.load_session(db, *ids) if ids else None
    if session is None:
        raise AuthenticationError(
            "TOKEN_INVALID_OR_EXPIRED", "Your session is invalid or has expired. Sign in again."
        )
    request.state.organisation_id = str(session[0]["organisation_id"])
    return session


Session = Annotated[tuple[dict, dict], Depends(get_session)]


def get_current_user(session: Session) -> dict:
    return session[0]


CurrentUser = Annotated[dict, Depends(get_current_user)]
Page = Annotated[int, Query(ge=1, le=100_000)]
Limit = Annotated[int, Query(ge=1, le=100)]
Search = Annotated[str | None, Query(max_length=100)]
