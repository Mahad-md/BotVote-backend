import secrets
from datetime import UTC, datetime, timedelta

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from core.config import settings
from core.errors import ApiError
from core.security import check_password, hash_password, token_hash
from models import LoginSession, User
from schemas.auth import Login, Signup
from services.rules import check_signup

SESSION_DAYS = 30
RESERVED_NAMES = {"botvote", "admin", "claude", "gemini", "grok", "chatgpt"}


def sign_up(db: Session, data: Signup, network_key: str) -> User:
    data = Signup(username=data.username.strip(), email=data.email.strip().lower(), password=data.password)
    username_key = data.username.lower()
    errors = check_signup(data)
    if username_key in RESERVED_NAMES or db.scalar(select(User.id).where(User.username_key == username_key)):
        errors.setdefault("username", "That username is taken.")
    if db.scalar(select(User.id).where(User.email == data.email)):
        errors.setdefault("email", "This email already has an account. Log in instead.")
    if errors:
        raise ApiError(422, "Check the marked fields.", errors)

    day_ago = datetime.now(UTC) - timedelta(days=1)
    recent = select(func.count()).where(User.network_key == network_key, User.created_at > day_ago)
    if db.scalar(recent) >= settings.signups_per_network_per_day:
        raise ApiError(429, "Too many new accounts from your network today. Try again tomorrow.")

    user = User(
        username=data.username,
        username_key=username_key,
        email=data.email,
        password_hash=hash_password(data.password),
        network_key=network_key,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:  # someone took the name or email a moment ago
        db.rollback()
        raise ApiError(409, "That username or email was just taken. Try another.")
    return user


def log_in(db: Session, data: Login) -> User:
    user = db.scalar(select(User).where(User.email == data.email.strip().lower()))
    if not check_password(data.password, user.password_hash if user else None):
        raise ApiError(401, "That email and password do not match.")
    return user


def start_session(db: Session, user: User) -> str:
    now = datetime.now(UTC)
    token = secrets.token_urlsafe(32)
    db.execute(delete(LoginSession).where(LoginSession.expires_at < now))
    expires_at = now + timedelta(days=SESSION_DAYS)
    db.add(LoginSession(token_hash=token_hash(token), user_id=user.id, expires_at=expires_at))
    db.commit()
    return token


def user_for(db: Session, token: str | None) -> User | None:
    if not token:
        return None
    query = (
        select(User)
        .join(LoginSession, LoginSession.user_id == User.id)
        .where(LoginSession.token_hash == token_hash(token), LoginSession.expires_at > datetime.now(UTC))
    )
    return db.scalar(query)


def end_session(db: Session, token: str | None) -> None:
    if token:
        db.execute(delete(LoginSession).where(LoginSession.token_hash == token_hash(token)))
        db.commit()
