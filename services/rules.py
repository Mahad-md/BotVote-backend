"""Rules for polls and accounts. Keep in step with the frontend's shared/rules.ts."""

import re

from schemas.auth import Signup
from schemas.poll import PollDraft

CATEGORIES = ("Cars", "Tech", "Food", "Sport", "Entertainment", "Life")
MIN_OPTIONS, MAX_OPTIONS = 2, 4
MAX_QUESTION, MAX_LABEL = 120, 40
MIN_DESCRIPTION, MAX_DESCRIPTION = 20, 240
MIN_CONTEXT, MAX_CONTEXT = 30, 600
MIN_PASSWORD = 8

# Words that point at something only the author knows about.
# Not "I" or "us": "Which phone should I buy?" and "US or UK?" are general.
_PERSONAL = re.compile(r"\b(my|mine|our|ours)\b", re.IGNORECASE)


def looks_specific(draft: PollDraft) -> bool:
    texts = [draft.question, *(option.label for option in draft.options)]
    return any(_PERSONAL.search(text) for text in texts)


def clean_draft(draft: PollDraft) -> PollDraft:
    clean = draft.model_copy(deep=True)
    clean.question = draft.question.strip()
    clean.context = draft.context.strip()
    for option in clean.options:
        option.label = option.label.strip()
        option.description = option.description.strip()
    return clean


def check_draft(draft: PollDraft) -> dict[str, str]:
    """Expects a draft from clean_draft."""
    errors: dict[str, str] = {}

    if len(draft.question) < 8:
        errors["question"] = "Write a question of at least 8 characters."
    elif len(draft.question) > MAX_QUESTION:
        errors["question"] = f"Keep the question under {MAX_QUESTION} characters."
    if draft.category not in CATEGORIES:
        errors["category"] = "Choose a category."
    if draft.kind not in ("general", "specific"):
        errors["kind"] = "Choose a poll type."
    if not MIN_OPTIONS <= len(draft.options) <= MAX_OPTIONS:
        errors["options"] = f"Add {MIN_OPTIONS} to {MAX_OPTIONS} options."

    seen: set[str] = set()
    for i, option in enumerate(draft.options):
        key = option.label.lower()
        if not option.label:
            errors[f"option-{i}"] = "Name this option."
        elif len(option.label) > MAX_LABEL:
            errors[f"option-{i}"] = f"Keep the name under {MAX_LABEL} characters."
        elif key in seen:
            errors[f"option-{i}"] = "This option is already in the poll."
        seen.add(key)

        if draft.kind == "specific":
            if len(option.description) < MIN_DESCRIPTION:
                errors[f"description-{i}"] = f"Describe this option in at least {MIN_DESCRIPTION} characters."
            elif len(option.description) > MAX_DESCRIPTION:
                errors[f"description-{i}"] = f"Keep this under {MAX_DESCRIPTION} characters."

    if draft.kind == "specific":
        if len(draft.context) < MIN_CONTEXT:
            errors["context"] = f"Explain the situation in at least {MIN_CONTEXT} characters."
        elif len(draft.context) > MAX_CONTEXT:
            errors["context"] = f"Keep this under {MAX_CONTEXT} characters."
    elif "question" not in errors and "kind" not in errors and looks_specific(draft):
        errors["kind"] = (
            "This reads like something personal. The bots only know well-known things, "
            "so switch to a specific poll and describe it."
        )
    return errors


def check_signup(data: Signup) -> dict[str, str]:
    errors: dict[str, str] = {}
    if not re.fullmatch(r"[A-Za-z0-9_]{3,20}", data.username):
        errors["username"] = "Use 3 to 20 letters, numbers or underscores."
    if len(data.email) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", data.email):
        errors["email"] = "Enter a valid email address."
    if len(data.password) < MIN_PASSWORD:
        errors["password"] = f"Use at least {MIN_PASSWORD} characters."
    return errors
