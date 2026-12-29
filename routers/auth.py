import time
from collections import defaultdict

from fastapi import APIRouter, Response

from core.config import settings
from core.errors import ApiError
from models import User
from routers.deps import SESSION_COOKIE, CurrentUser, Db, NetworkKey, SessionToken, set_cookie
from schemas.auth import Login, SessionRead, Signup, UserRead
from services import auth_service

router = APIRouter(prefix="/api", tags=["accounts"])

# Failed logins per network, kept in memory: a restart clears them.
MAX_FAILURES, FAILURE_WINDOW = 10, 15 * 60
_failures: dict[str, list[float]] = defaultdict(list)


def _session(user: User | None) -> SessionRead:
    return SessionRead(user=UserRead.model_validate(user) if user else None, demo=settings.fake_bots)


def _sign_in(db: Db, response: Response, user: User) -> SessionRead:
    token = auth_service.start_session(db, user)
    set_cookie(response, SESSION_COOKIE, token, auth_service.SESSION_DAYS * 86_400)
    return _session(user)


@router.get("/session")
def read_session(user: CurrentUser) -> SessionRead:
    return _session(user)


@router.post("/auth/signup", status_code=201)
def sign_up(data: Signup, db: Db, network_key: NetworkKey, response: Response) -> SessionRead:
    return _sign_in(db, response, auth_service.sign_up(db, data, network_key))


@router.post("/auth/login")
def log_in(data: Login, db: Db, network_key: NetworkKey, response: Response) -> SessionRead:
    now = time.monotonic()
    recent = [at for at in _failures[network_key] if now - at < FAILURE_WINDOW]
    _failures[network_key] = recent
    if len(recent) >= MAX_FAILURES:
        raise ApiError(429, "Too many wrong passwords. Try again in 15 minutes.")
    try:
        user = auth_service.log_in(db, data)
    except ApiError:
        recent.append(now)
        raise
    _failures.pop(network_key, None)
    return _sign_in(db, response, user)


@router.post("/auth/logout")
def log_out(db: Db, response: Response, token: SessionToken = None) -> SessionRead:
    auth_service.end_session(db, token)
    set_cookie(response, SESSION_COOKIE, "", 0)
    return _session(None)
