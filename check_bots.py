"""Asks every bot one real question, to check the keys and model names in .env.

Run: python check_bots.py   (four small paid calls)
"""

import asyncio

from services import bots
from services.bots import Choice, NotConfigured, Question

QUESTION = Question("What starts the day better?", None, (Choice("o0", "Tea", None), Choice("o1", "Coffee", None)))
HINTS = {
    400: "the request or key was refused",
    401: "the key is wrong",
    402: "the account has no credit",
    403: "the key may not use this model",
    404: "the model name does not exist for this account",
    429: "out of credit, or too many requests",
}


async def check(bot: str) -> str:
    try:
        pick = await bots.ASK[bot](QUESTION)
    except NotConfigured as error:
        return f"no vote: {error}"
    except Exception as error:
        status = getattr(error, "status_code", None) or getattr(error, "code", None)
        return f"no vote: {type(error).__name__}, {HINTS.get(status, f'status {status}')}"
    label = next(choice.label for choice in QUESTION.choices if choice.id == pick.option_id)
    return f"{label}. {pick.reason}"


async def main() -> None:
    print(QUESTION.text)
    for bot, result in zip(bots.BOTS, await asyncio.gather(*map(check, bots.BOTS))):
        print(f"  {bot} ({bots.model_name(bot)}): {result}")


asyncio.run(main())
