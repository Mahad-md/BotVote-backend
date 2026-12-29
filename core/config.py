import secrets
from pathlib import Path

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Values come from environment variables or the .env file."""

    model_config = SettingsConfigDict(env_file=BASE_DIR / ".env", env_ignore_empty=True, extra="ignore")

    anthropic_api_key: SecretStr | None = None
    openai_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    xai_api_key: SecretStr | None = None

    # Made-up bot votes for trying the site without keys. Nothing is sent to any AI.
    fake_bots: bool = False

    claude_model: str = "claude-opus-5-6"
    chatgpt_model: str = "gpt-6.3-astra"
    gemini_model: str = "gemini-helium"
    grok_model: str = "grok-4.7"

    database_url: str = f"sqlite:///{(BASE_DIR / 'botvote.db').as_posix()}"
    secret_key: SecretStr | None = None
    cookie_secure: bool = False
    seed_polls: bool = True
    vercel: bool = False  # Vercel sets VERCEL=1

    # Limits against scripts. A network can be a whole school or office, so the
    # vote limit is generous.
    votes_per_network: int = 30
    signups_per_network_per_day: int = 5
    polls_per_user_per_day: int = 10


settings = Settings()

if settings.vercel:
    # Nothing written to disk survives there, so neither value can fall back to a file.
    missing = [name.upper() for name in ("database_url", "secret_key") if name not in settings.model_fields_set]
    if missing:
        raise RuntimeError(f"Set {' and '.join(missing)} in the Vercel project's environment variables.")
    settings.cookie_secure = True


def _load_secret_key() -> bytes:
    if settings.secret_key:
        return settings.secret_key.get_secret_value().encode()
    path = BASE_DIR / ".secret_key"
    if not path.exists():
        path.write_text(secrets.token_hex(32))
    return path.read_text().strip().encode()


SECRET_KEY = _load_secret_key()
