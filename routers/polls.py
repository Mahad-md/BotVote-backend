import asyncio

from fastapi import APIRouter

from core.database import SessionLocal
from core.errors import ApiError
from routers.deps import CurrentUser, CurrentVisitor, Db
from schemas.poll import PollDraft, PollRead, VoteCreate
from services import bot_service, poll_service
from services.poll_service import Visitor

router = APIRouter(prefix="/api/polls", tags=["polls"])


@router.get("")
def list_polls(db: Db, visitor: CurrentVisitor) -> list[PollRead]:
    return poll_service.list_polls(db, visitor)


@router.get("/{poll_id}")
def get_poll(poll_id: str, db: Db, visitor: CurrentVisitor) -> PollRead:
    return poll_service.get_poll(db, poll_id, visitor)


@router.post("", status_code=201)
def create_poll(draft: PollDraft, db: Db, visitor: CurrentVisitor, user: CurrentUser) -> PollRead:
    if user is None:
        raise ApiError(401, "Sign up to create a poll.")
    poll = poll_service.create_poll(db, draft, user)
    return poll_service.get_poll(db, poll.id, visitor)


@router.post("/{poll_id}/votes", status_code=201)
def vote(poll_id: str, body: VoteCreate, db: Db, visitor: CurrentVisitor) -> PollRead:
    poll_service.cast_vote(db, poll_id, body.option_id, visitor)
    return poll_service.get_poll(db, poll_id, visitor)


@router.post("/{poll_id}/bots")
async def ask_bots(poll_id: str, visitor: CurrentVisitor) -> PollRead:
    """Asks the bots that have not voted yet, and replies when they are done.

    The site calls this when it shows a poll with bots pending. It is a normal request
    because hosts like Vercel may stop the app as soon as it has replied.
    """
    await bot_service.collect_votes(poll_id)
    return await asyncio.to_thread(_read_poll, poll_id, visitor)


def _read_poll(poll_id: str, visitor: Visitor) -> PollRead:
    with SessionLocal() as db:
        return poll_service.get_poll(db, poll_id, visitor)
