"""Collects the bots' votes and saves them."""

import asyncio
import logging
from datetime import UTC, datetime, timedelta

from pydantic import ValidationError
from sqlalchemy import and_, or_, update
from sqlalchemy.orm import Session

from core.config import settings
from core.database import SessionLocal
from models import BotVote, Poll
from services import bots
from services.bots import BadAnswer, Choice, NotConfigured, Pick, Question

log = logging.getLogger("uvicorn.error")

# A model that keeps declining a poll is not asked again after this many replies.
MAX_BAD_ANSWERS = 3
# A failed vote, for example after an outage or with a missing key, is tried again after this.
RETRY_AFTER = timedelta(minutes=10)
# Longer than a call with its retries can take. After this, whoever asked must have stopped.
GIVE_UP_AFTER = timedelta(minutes=5)


def is_pending(vote: BotVote) -> bool:
    """True when the bot is deciding, or can be asked now."""
    if vote.status != "failed":
        return vote.status == "pending"
    if vote.bad_answers >= MAX_BAD_ANSWERS:
        return False
    asked_at = vote.asked_at
    if asked_at and not asked_at.tzinfo:
        asked_at = asked_at.replace(tzinfo=UTC)  # SQLite drops the time zone
    return asked_at is None or asked_at < datetime.now(UTC) - RETRY_AFTER


def _claim(db: Session, poll_id: str) -> list[str]:
    """Marks the bots to ask. One statement, so two requests never pay for the same vote."""
    now = datetime.now(UTC)
    free = and_(
        BotVote.status == "pending", or_(BotVote.asked_at.is_(None), BotVote.asked_at < now - GIVE_UP_AFTER)
    )
    retry = and_(
        BotVote.status == "failed",
        BotVote.bad_answers < MAX_BAD_ANSWERS,
        or_(BotVote.asked_at.is_(None), BotVote.asked_at < now - RETRY_AFTER),
    )
    claimed = db.scalars(
        update(BotVote)
        .where(BotVote.poll_id == poll_id, or_(free, retry))
        .values(status="pending", asked_at=now)
        .returning(BotVote.bot)
        .execution_options(synchronize_session=False)
    ).all()
    db.commit()
    return list(claimed)


def _load(poll_id: str) -> tuple[Question, list[str]] | None:
    with SessionLocal() as db:
        poll = db.get(Poll, poll_id)
        if poll is None:
            return None
        choices = tuple(Choice(o.id, o.label, o.description) for o in poll.options)
        question = Question(poll.question, poll.context, choices)
        return question, _claim(db, poll_id)


def _save(poll_id: str, bot: str, pick: Pick | None, bad_answer: bool) -> None:
    with SessionLocal() as db:
        vote = db.get(BotVote, (poll_id, bot))
        if vote is None or vote.status == "done":
            return
        vote.model = bots.model_name(bot)
        if pick:
            vote.status = "done"
            vote.option_id = pick.option_id
            reason = " ".join(pick.reason.split())
            vote.reason = reason if len(reason) <= bots.MAX_REASON else reason[: bots.MAX_REASON - 1].rstrip() + "…"
        else:
            vote.status = "failed"
            vote.bad_answers += bad_answer
        db.commit()


async def _collect_one(poll_id: str, bot: str, question: Question) -> None:
    pick, bad_answer = None, False
    try:
        ask = bots.fake_vote if settings.fake_bots else bots.ASK[bot]
        pick = await ask(question)
    except NotConfigured as error:
        log.warning("%s did not vote on %s: %s", bot, poll_id, error)
    except (BadAnswer, ValidationError) as error:
        bad_answer = True
        log.warning("%s gave no usable vote on %s (%s)", bot, poll_id, type(error).__name__)
    except Exception as error:  # one bot failing must not stop the others
        # Not the message: a provider's error text can repeat part of the key.
        status = getattr(error, "status_code", None) or getattr(error, "code", None)
        log.error("%s failed on %s: %s, status %s", bot, poll_id, type(error).__name__, status)
    await asyncio.to_thread(_save, poll_id, bot, pick, bad_answer)


async def collect_votes(poll_id: str) -> None:
    loaded = await asyncio.to_thread(_load, poll_id)
    if loaded:
        question, waiting = loaded
        await asyncio.gather(*(_collect_one(poll_id, bot, question) for bot in waiting))


def replace_fake_votes(db: Session) -> None:
    """After test mode is switched off, the real bots vote again on those polls."""
    if not settings.fake_bots:
        db.execute(
            update(BotVote)
            .where(BotVote.status == "done", BotVote.model == bots.FAKE_MODEL)
            .values(status="pending", option_id=None, reason=None, asked_at=None)
        )
