import re
import secrets
from typing import Annotated

from fastapi import Cookie, Depends, Header, Request, Response
from sqlalchemy.orm import Session

from core.config import settings
from core.database import get_db
from core.security import keyed_hash, network_of
from models import User
from services import auth_service
from services.poll_service import Visitor

VOTER_COOKIE = "bv_voter"
SESSION_COOKIE = "bv_session"
YEAR = 31_536_000

Db = Annotated[Session, Depends(get_db)]
SessionToken = Annotated[str | None, Cookie(alias=SESSION_COOKIE)]


def set_cookie(response: Response, name: str, value: str, max_age: int) -> None:
    response.set_cookie(name, value, max_age=max_age, httponly=True, samesite="lax", secure=settings.cookie_secure)


def get_network_key(request: Request) -> str:
    if settings.vercel:
        # Vercel overwrites this header, so a visitor cannot forge it.
        address = request.headers.get("x-forwarded-for", "").split(",")[0].strip()
    else:
        # uvicorn fills in the visitor's address when a trusted proxy forwards the request.
        address = request.client.host if request.client else ""
    return keyed_hash("network", network_of(address))


NetworkKey = Annotated[str, Depends(get_network_key)]


def get_visitor(
    response: Response,
    network_key: NetworkKey,
    voter_id: Annotated[str | None, Cookie(alias=VOTER_COOKIE)] = None,
    x_device: Annotated[str | None, Header()] = None,
) -> Visitor:
    if not voter_id or not re.fullmatch(r"[a-f0-9]{32}", voter_id):
        voter_id = secrets.token_hex(16)
        set_cookie(response, VOTER_COOKIE, voter_id, YEAR)
    return Visitor(
        voter_key=keyed_hash("voter", voter_id),
        device_key=keyed_hash("device", f"{network_key}|{x_device[:100]}") if x_device else None,
        network_key=network_key,
    )


def get_user(db: Db, token: SessionToken = None) -> User | None:
    return auth_service.user_for(db, token)


CurrentVisitor = Annotated[Visitor, Depends(get_visitor)]
CurrentUser = Annotated[User | None, Depends(get_user)]
