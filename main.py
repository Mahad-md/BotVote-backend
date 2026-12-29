from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from core.config import BASE_DIR
from core.database import engine
from core.errors import ApiError
from routers import auth, polls
from setup_db import prepare

# The built frontend. `npm run build:site` in BotVote-frontend creates it.
SITE = BASE_DIR / "web"


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    prepare(engine)
    yield
    engine.dispose()


app = FastAPI(title="BotVote", lifespan=lifespan)
app.include_router(auth.router)
app.include_router(polls.router)


@app.api_route("/api/{path:path}", methods=["GET", "POST", "PUT", "PATCH", "DELETE"], include_in_schema=False)
def unknown_api(path: str) -> None:
    raise ApiError(404, "There is nothing at this address.")


if SITE.is_dir():
    app.frontend("/", directory=SITE, fallback="index.html")


@app.middleware("http")
async def set_caching(request: Request, call_next):
    response = await call_next(request)
    path = request.url.path
    if path.startswith("/api"):
        response.headers["Cache-Control"] = "no-store"  # replies differ per visitor
    elif path.startswith("/assets/") and response.status_code == 200:
        # Vite puts a hash in these names, so a changed file gets a new address.
        response.headers["Cache-Control"] = "public, max-age=31536000, immutable"
    else:
        response.headers["Cache-Control"] = "no-cache"
    return response


@app.exception_handler(ApiError)
async def show_api_error(request: Request, error: ApiError) -> JSONResponse:
    body: dict = {"message": error.message}
    if error.fields:
        body["fields"] = error.fields
    return JSONResponse(body, status_code=error.status)


@app.exception_handler(RequestValidationError)
async def show_bad_request(request: Request, error: RequestValidationError) -> JSONResponse:
    return JSONResponse({"message": "The request was not valid."}, status_code=422)
