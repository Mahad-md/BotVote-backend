from datetime import datetime

from pydantic import Field

from schemas import ApiModel

# The limits here only stop oversized requests. The rules with messages for the
# visitor are in services/rules.py.


class OptionDraft(ApiModel):
    label: str = Field(default="", max_length=500)
    description: str = Field(default="", max_length=2000)


class PollDraft(ApiModel):
    question: str = Field(default="", max_length=1000)
    category: str = Field(default="", max_length=50)
    kind: str = Field(default="", max_length=20)
    context: str = Field(default="", max_length=5000)
    options: list[OptionDraft] = Field(default=[], max_length=20)


class VoteCreate(ApiModel):
    option_id: str = Field(max_length=10)


class OptionRead(ApiModel):
    id: str
    label: str
    description: str | None


class BotVoteRead(ApiModel):
    bot: str
    option_id: str
    reason: str


class Voted(ApiModel):
    via: str  # browser or device
    option_id: str | None


class Results(ApiModel):
    human: dict[str, int]
    bots: list[BotVoteRead]


class PollRead(ApiModel):
    id: str
    question: str
    category: str
    kind: str
    context: str | None
    options: list[OptionRead]
    author: str
    created_at: datetime
    human_votes: int
    bots_voted: list[str]
    bots_pending: list[str]
    voted: Voted | None
    results: Results | None  # None until this visitor has voted
