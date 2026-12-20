"""Datekeeper: the FastAPI app. The routes live in the modules it includes below."""

import asyncio
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import auth, calendar, events, feeds, food, members, news, recognize, scanning, settings, shopping
from app.feeds import sync_loop
from app.scanning import _warm_recogniser
from app.store import init_db
from app.util import STATIC


@asynccontextmanager
async def lifespan(app: FastAPI):
    init_db()
    task = asyncio.create_task(sync_loop())
    if recognize.available() and os.environ.get("RECOGNIZE_WARM", "1") == "1":
        # load the food-photo model now (a few seconds, ~3 GB RAM) so the first photo isn't slow
        asyncio.get_running_loop().run_in_executor(None, _warm_recogniser)
    yield
    task.cancel()


app = FastAPI(lifespan=lifespan)
app.middleware("http")(auth.require_sign_in)
# Order matters: FastAPI takes the first route that matches, and /api/food/read-date (scanning) must come before
# /api/food/{food_id} (food).
for module in (auth, feeds, members, settings, events, calendar, news, shopping, scanning, food):
    app.include_router(module.router)


@app.get("/")
def index():
    # no-cache: browsers re-check the page every time, so a stale copy can't hide an update
    return FileResponse(os.path.join(STATIC, "index.html"), headers={"Cache-Control": "no-cache"})


@app.get("/scan")
def scan_page():
    """The phone page: scan a barcode, check what it is, add it to Food."""
    return FileResponse(os.path.join(STATIC, "scan.html"), headers={"Cache-Control": "no-cache"})


class NoCacheStatic(StaticFiles):
    """Scripts and styles are always re-checked, so an update is never hidden by a stale browser copy."""

    async def get_response(self, path, scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


app.mount("/static", NoCacheStatic(directory=STATIC), name="static")
