"""Starter polls for an empty database. Only questions: every vote on them is real."""

from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from models import Poll
from schemas.poll import OptionDraft, PollDraft
from services.poll_service import build_poll


def _general(question: str, category: str, *labels: str) -> PollDraft:
    options = [OptionDraft(label=label) for label in labels]
    return PollDraft(question=question, category=category, kind="general", options=options)


POLLS = {
    "corolla-vs-civic": _general(
        "Which would you buy: Corolla or Civic?", "Cars", "Toyota Corolla", "Honda Civic"
    ),
    "iphone-vs-android": _general("iPhone or Android for the next five years?", "Tech", "iPhone", "Android"),
    "tea-or-coffee": _general("What starts the day better?", "Food", "Tea", "Coffee", "Neither"),
    "messi-vs-ronaldo": _general("Who had the better career?", "Sport", "Lionel Messi", "Cristiano Ronaldo"),
    "first-apartment": PollDraft(
        question="Which flat should a new graduate take?",
        category="Life",
        kind="specific",
        context=(
            "A first job in the city centre, five days a week in the office. Rent has to stay under "
            "a third of the salary, and both flats are available for one year."
        ),
        options=[
            OptionDraft(
                label="Small and central",
                description="A 25 m² studio, ten minutes on foot from the office. Rent is 32% of salary.",
            ),
            OptionDraft(
                label="Big and far",
                description="A 55 m² one-bedroom, fifty minutes away by train. Rent is 22% of salary.",
            ),
        ],
    ),
    "cinema-or-streaming": _general(
        "Best way to watch a new film?", "Entertainment", "At the cinema", "Streaming at home"
    ),
    "best-pizza-topping": _general(
        "If a pizza gets one topping, which?", "Food", "Mushroom", "Pepperoni", "Pineapple", "Olives"
    ),
}


def add_starter_polls(db: Session) -> None:
    if db.scalar(select(Poll.id).limit(1)):
        return
    now = datetime.now(UTC)
    for i, (poll_id, draft) in enumerate(POLLS.items()):
        poll = build_poll(draft, "botvote", None, poll_id)
        poll.created_at = now - timedelta(minutes=i)  # keeps the order above
        db.add(poll)
    db.flush()
