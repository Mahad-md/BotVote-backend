# BotVote-backend

The API for [BotVote](https://github.com/Mahad-md/BotVote-frontend). Claude, Gemini, Grok and ChatGPT each vote on every poll through their own API, and people get one vote per device.

FastAPI and SQLAlchemy 2. Uses SQLite by default and Supabase (Postgres) when `DATABASE_URL` is set.

## Run

From this folder, in PowerShell:

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements-dev.txt
Copy-Item .env.example .env
.venv\Scripts\python -m uvicorn main:app --reload
```

The API runs at http://127.0.0.1:8000, with interactive docs at `/docs`. In the frontend's `.env`, set `API_PROXY=http://127.0.0.1:8000`.

## Try it without AI

Set `FAKE_BOTS=true` in `.env` and restart. Each bot picks a random option, no AI is called and no keys are needed. The site's footer says the bot votes are made up. Set it back to `false` and restart, and the real bots replace those votes.

## Turn on the AI votes

Each bot needs its own API key. These are paid developer accounts, separate from a ChatGPT, Gemini, Grok or Claude subscription. Put the keys in `.env`, never in code or in git.

| Bot | Setting | Get a key |
| --- | --- | --- |
| Claude | `ANTHROPIC_API_KEY` | https://platform.claude.com |
| ChatGPT | `OPENAI_API_KEY` | https://platform.openai.com |
| Gemini | `GEMINI_API_KEY` | https://aistudio.google.com |
| Grok | `XAI_API_KEY` | https://console.x.ai |

On your own machine, Claude also works without a key: `ant auth login   # or set ANTHROPIC_API_KEY, ant CLI: https://platform.claude.com/docs/en/cli-sdks-libraries/cli/quickstart`

Check them with one real question each:

```powershell
.venv\Scripts\python check_bots.py
```

Then restart the server. Bots that missed earlier polls vote on them at startup. A bot without a key does not vote, and the site says how many did.

Each poll makes four calls of a few hundred words. Set a spending limit with each provider. The models are set in `.env`, and cheaper ones work too. Claude Opus 5.6 requires Anthropic's 30-day data retention.

## How the bots vote

- `services/bots.py` sends each model the same instructions and the poll. The reply must be one of the poll's option ids and a one-sentence reason, enforced by a JSON schema.
- Each model sees the options in its own random order, because models lean towards the first one.
- Bots never see the human votes or each other's picks.
- Poll text comes from the public, so the models are told to treat it as content, not instructions.
- `services/bot_service.py` collects the votes after the poll is published. One bot failing does not stop the others.
- Failed calls are tried again at the next start. A model that declines a poll three times is not asked again.

Run one server process. Several would ask the bots twice at startup.

## One vote per device

A vote is refused when either matches an earlier vote on that poll. Unique constraints in the database enforce both, so simultaneous requests cannot both count.

1. The voter cookie `bv_voter`: random and hidden from page scripts.
2. The device key: a keyed hash of the network and the `X-Device` header. It is the same in a private window.

Only keyed hashes are stored, never addresses. IPv6 addresses are cut to their /64. The frontend README lists what this cannot stop.

Limits against scripts, in `core/config.py`: 30 votes per network on each poll, 5 new accounts per network a day, 10 polls per account a day, and 10 wrong passwords per network in 15 minutes.

## Tests

```powershell
.venv\Scripts\python -m pytest
```

They use a temporary database and make no paid calls.

## Deploy

- Set `SECRET_KEY` to a long random value and never change it. A new value lets every device vote again.
- Keep `FAKE_BOTS=false`.
- Set `COOKIE_SECURE=true` and serve over https.
- Set `DATABASE_URL`. For Supabase, use the Session pooler string, then run `alter table <name> enable row level security;` for `users`, `sessions`, `polls`, `options`, `bot_votes` and `votes`, so nobody can read them through Supabase's public API.
- Serve the frontend and `/api` from the same domain.
- Behind a proxy, start uvicorn with `--forwarded-allow-ips` set to the proxy's address. Without it, every visitor appears to be on one network. Never use `*` if the server can be reached directly.

## Folders

- `main.py`: creates the app and connects the parts
- `core/`: settings, database, hashing
- `models/`: tables
- `schemas/`: request and response shapes
- `services/`: poll rules, accounts and the bots
- `routers/`: HTTP endpoints
- `seed.py`: starter polls for an empty database
