from pydantic import Field

from schemas import ApiModel


class Signup(ApiModel):
    username: str = Field(default="", max_length=100)
    email: str = Field(default="", max_length=300)
    password: str = Field(default="", max_length=200)


class Login(ApiModel):
    email: str = Field(default="", max_length=300)
    password: str = Field(default="", max_length=200)


class UserRead(ApiModel):
    username: str
    email: str


class SessionRead(ApiModel):
    user: UserRead | None
    demo: bool  # true: the site says the bot votes are made up
