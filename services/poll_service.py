"""Poll rules and database queries. Nothing here knows about HTTP."""

import re
import secrets
from collections import defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from core.config import settings
from core.errors import ApiError
from models import BotVote, Option, Poll, User, Vote
from schemas.poll import BotVoteRead, OptionRead, PollDraft, PollRead, Results, Voted
from services.bot_service import is_pending
from services.bots import BOTS
from services.rules import check_draft, clean_draft

LIST_LIMIT = 200


@dataclass(frozen=True)
class Visitor:
    voter_key: str
    device_key: str | None  # None when the browser sent no X-Device header
    network_key: str


def _utc(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)  # SQLite drops the time zone


def _to_read(db: Session, polls: Sequence[Poll], visitor: Visitor) -> list[PollRead]:
    ids = [poll.id for poll in polls]
    counts: dict[str, dict[str, int]] = defaultdict(dict)
    rows = db.execute(
        select(Vote.poll_id, Vote.option_id, func.count())
        .where(Vote.poll_id.in_(ids))
        .group_by(Vote.poll_id, Vote.option_id)
    )
    for poll_id, option_id, count in rows:
        counts[poll_id][option_id] = count

    same_visitor = [Vote.voter_key == visitor.voter_key]
    if visitor.device_key:
        same_visitor.append(Vote.device_key == visitor.device_key)
    voted: dict[str, Voted] = {}
    for vote in db.scalars(select(Vote).where(Vote.poll_id.in_(ids), or_(*same_visitor))):
        if vote.voter_key == visitor.voter_key:
            voted[vote.poll_id] = Voted(via="browser", option_id=vote.option_id)
        else:
            # Do not say what was picked: on a shared network this could be someone else.
            voted.setdefault(vote.poll_id, Voted(via="device", option_id=None))

    result = []
    for poll in polls:
        human = {option.id: counts[poll.id].get(option.id, 0) for option in poll.options}
        by_bot = {vote.bot: vote for vote in poll.bot_votes}
        done = [by_bot[bot] for bot in BOTS if bot in by_bot and by_bot[bot].status == "done"]
        results = None
        if poll.id in voted:
            results = Results(human=human, bots=[BotVoteRead.model_validate(vote) for vote in done])
        result.append(
            PollRead(
                id=poll.id,
                question=poll.question,
                category=poll.category,
                kind=poll.kind,
                context=poll.context,
                options=[OptionRead.model_validate(option) for option in poll.options],
                author=poll.author,
                created_at=_utc(poll.created_at),
                human_votes=sum(human.values()),
                bots_voted=[vote.bot for vote in done],
                bots_pending=[bot for bot in BOTS if bot in by_bot and is_pending(by_bot[bot])],
                voted=voted.get(poll.id),
                results=results,
            )
        )
    return result


def list_polls(db: Session, visitor: Visitor) -> list[PollRead]:
    query = (
        select(Poll)
        .options(selectinload(Poll.options), selectinload(Poll.bot_votes))
        .order_by(Poll.created_at.desc())
        .limit(LIST_LIMIT)
    )
    return _to_read(db, db.scalars(query).all(), visitor)


def _find(db: Session, poll_id: str) -> Poll:
    poll = db.get(Poll, poll_id)
    if poll is None:
        raise ApiError(404, "This poll does not exist.")
    return poll


def get_poll(db: Session, poll_id: str, visitor: Visitor) -> PollRead:
    return _to_read(db, [_find(db, poll_id)], visitor)[0]


def build_poll(draft: PollDraft, author: str, author_id: int | None, poll_id: str) -> Poll:
    specific = draft.kind == "specific"
    return Poll(
        id=poll_id,
        question=draft.question,
        category=draft.category,
        kind=draft.kind,
        context=draft.context if specific else None,
        author=author,
        author_id=author_id,
        options=[
            Option(id=f"o{i}", label=option.label, description=option.description if specific else None)
            for i, option in enumerate(draft.options)
        ],
        bot_votes=[BotVote(bot=bot) for bot in BOTS],
    )


def create_poll(db: Session, draft: PollDraft, user: User) -> Poll:
    draft = clean_draft(draft)
    errors = check_draft(draft)
    if errors:
        raise ApiError(422, "Check the marked fields.", errors)

    # Every poll costs four model calls, so one account cannot create endless polls.
    day_ago = datetime.now(UTC) - timedelta(days=1)
    recent = select(func.count()).where(Poll.author_id == user.id, Poll.created_at > day_ago)
    if db.scalar(recent) >= settings.polls_per_user_per_day:
        raise ApiError(429, f"You can create {settings.polls_per_user_per_day} polls a day. Try again tomorrow.")

    slug = re.sub(r"[^a-z0-9]+", "-", draft.question.lower())[:40].strip("-") or "poll"
    poll = build_poll(draft, user.username, user.id, f"{slug}-{secrets.token_hex(4)}")
    db.add(poll)
    db.commit()
    return poll


def cast_vote(db: Session, poll_id: str, option_id: str, visitor: Visitor) -> None:
    poll = _find(db, poll_id)
    if not visitor.device_key:
        raise ApiError(400, "Your browser did not send what is needed to count one vote per device.")
    if option_id not in {option.id for option in poll.options}:
        raise ApiError(422, "Choose one of the options.")

    in_network = select(func.count()).where(Vote.poll_id == poll_id, Vote.network_key == visitor.network_key)
    network_full = db.scalar(in_network) >= settings.votes_per_network

    if get_poll(db, poll_id, visitor).voted:
        raise ApiError(409, "This device has already voted on this poll.")
    if network_full:
        raise ApiError(429, "This poll has reached the vote limit for your network.")

    db.add(
        Vote(
            poll_id=poll_id,
            option_id=option_id,
            voter_key=visitor.voter_key,
            device_key=visitor.device_key,
            network_key=visitor.network_key,
        )
    )
    try:
        db.commit()
    except IntegrityError:  # two requests at once: the database lets one through
        db.rollback()
        raise ApiError(409, "This device has already voted on this poll.")
