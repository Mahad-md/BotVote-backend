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

Then restart the server. A bot without a key does not vote, and the site says how many did. Once its key is there, it catches up on each poll when someone opens it.

Each poll makes four calls of a few hundred words. Set a spending limit with each provider. The models are set in `.env`, and cheaper ones work too. Claude Opus 5.6 requires Anthropic's 30-day data retention.

## How the bots vote

- `services/bots.py` sends each model the same instructions and the poll. The reply must be one of the poll's option ids and a one-sentence reason, enforced by a JSON schema.
- Each model sees the options in its own random order, because models lean towards the first one.
- Bots never see the human votes or each other's picks.
- Poll text comes from the public, so the models are told to treat it as content, not instructions.
- The site asks for the bots' votes when it shows a poll that still needs them (`POST /api/polls/{id}/bots`). `services/bot_service.py` makes sure each bot is asked once, and one bot failing does not stop the others.
- A failed call is tried again after 10 minutes, when someone opens the poll. A model that declines a poll three times is not asked again.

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

They use a temporary database and make no paid calls. To run them on Postgres, set `TEST_DATABASE_URL` to an empty database: the tests delete everything in it.

## Go live on Vercel and Supabase

One Vercel project, made from this repository, serves both the site and the API. The built site is in `web/`. After changing the frontend, run this in `BotVote-frontend`, then commit `web/` here:

```powershell
npm run build:site
```

1. **Supabase:** create a project. Click **Connect**, choose **Transaction pooler** (port 6543) and copy the string. Replace `[YOUR-PASSWORD]` with the database password.
2. **Vercel:** import this repository. Vercel detects FastAPI, so leave the build settings alone.
3. Add these environment variables before the first deploy:

| Name | Value |
| --- | --- |
| `DATABASE_URL` | The Supabase string |
| `SECRET_KEY` | A long random value. Never change it: a new value lets every device vote again |
| `FAKE_BOTS` | `true` to try the site, `false` for real AI votes |
| `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `GEMINI_API_KEY`, `XAI_API_KEY` | Needed for real AI votes |

4. Deploy. The first visit creates the tables, turns on row level security and adds the starter polls.

A changed environment variable takes effect after the next deployment. Keep the Vercel function region close to the Supabase region. On Vercel, wrong-password counts are kept per running copy, so that limit is looser there.

On another host, set `COOKIE_SECURE=true` and start uvicorn with `--forwarded-allow-ips` set to the proxy's address, or every visitor appears to be on one network. Never use `*` if the server can be reached directly.

## Folders

- `main.py`: creates the app and connects the parts
- `core/`: settings, database, hashing
- `models/`: tables
- `schemas/`: request and response shapes
- `services/`: poll rules, accounts and the bots
- `routers/`: HTTP endpoints
- `seed.py`: starter polls for an empty database
- `setup_db.py`: creates what is missing in the database at startup
- `web/`: the built site, made by the frontend's `npm run build:site`
