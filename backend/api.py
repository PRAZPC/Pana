import asyncio
from concurrent.futures import CancelledError
from contextlib import asynccontextmanager
from pathlib import Path
from time import perf_counter

import httpx
from fastapi import FastAPI, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from . import schema as t
from . import store
from .answers import Changed, answer, response
from .db import CASE, connection, epoch
from .evidence import display, followup, sources
from .ingest import normalize, sha
from .model import URL, Model, ModelError
from .semantic import VectorIndex

ROOT = Path(__file__).resolve().parents[1]


class RequestSelector:
    """Keep database work off the event loop and cancel only this generation on disconnect."""

    def __init__(self, model, request, client):
        self.model = model
        self.loop = asyncio.get_running_loop()
        self.request = request
        self.client = client

    async def post(self, payload):
        # The request body was consumed by FastAPI. The next message is a
        # disconnect. Cancelling HTTPX closes this request's loopback stream.
        generation = asyncio.create_task(
            self.client.post(
                "/v1/chat/completions",
                json=payload,
                headers={"Authorization": "Bearer " + self.model.key},
            )
        )
        disconnect = asyncio.create_task(self.request.receive())
        try:
            done, _ = await asyncio.wait(
                (generation, disconnect), return_when=asyncio.FIRST_COMPLETED
            )
            if generation in done:
                return generation.result()
            raise ModelError("cancelled")
        finally:
            for task in (generation, disconnect):
                if not task.done():
                    task.cancel()
            await asyncio.gather(generation, disconnect, return_exceptions=True)

    def completion(self, payload, timeout=100):
        try:
            future = asyncio.run_coroutine_threadsafe(self.post(payload), self.loop)
            return future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()
            raise ModelError("timeout") from None
        except CancelledError:
            raise ModelError("cancelled") from None

    def select(self, q, items):
        return self.model.select(q, items, completion=self.completion)


def create_app(path=None, model=None, demo=False, port=8000):
    model = model or Model()

    @asynccontextmanager
    async def lifespan(app):
        async with httpx.AsyncClient(
            base_url=URL, timeout=630, trust_env=False, follow_redirects=False
        ) as client:
            app.state.client = client
            app.state.vectors = VectorIndex()
            try:
                yield
            finally:
                await asyncio.to_thread(app.state.vectors.close)

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    host = f"127.0.0.1:{port}"

    @app.middleware("http")
    async def guard(request: Request, call_next):
        start = perf_counter()
        headers = request.headers
        if (
            headers.getlist("host") != [host]
            or len(headers.getlist("origin")) > 1
            or headers.get("origin") not in (None, "http://" + host)
            or headers.get("sec-fetch-site") == "cross-site"
        ):
            return Response(status_code=403)
        if (
            request.method != "GET"
            and headers.get("content-type", "").split(";")[0].strip().lower()
            != "application/json"
        ):
            return Response(status_code=415)
        length = headers.get("content-length", "0")
        if (
            headers.get("transfer-encoding")
            or len(headers.getlist("content-length")) > 1
            or len(length) > 9
            or not length.isascii()
            or not length.isdecimal()
        ):
            return Response(status_code=400)
        if request.method != "GET" and "content-length" not in headers:
            return Response(status_code=411)
        if int(length) > 16384:
            return Response(status_code=413)
        result = await call_next(request)
        if request.url.path == "/api/ask":
            elapsed = (perf_counter() - start) * 1000
            result.headers["Server-Timing"] = (
                f"api;dur={elapsed:.2f}, pipeline;dur={getattr(request.state, 'pipeline_ms', 0):.2f}"
            )
        result.headers.update(
            {
                "Cache-Control": "no-store",
                "X-Content-Type-Options": "nosniff",
                "Referrer-Policy": "no-referrer",
                "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; object-src 'none'; base-uri 'none'; form-action 'self'; frame-ancestors 'none'; connect-src 'self'",
            }
        )
        return result

    @app.exception_handler(RequestValidationError)
    async def invalid(request, exc):
        return JSONResponse({"detail": "Check your text, date and category."}, 422)

    @app.get("/api/status")
    def status() -> t.Status:
        state = model.status()
        with connection(path) as db:
            apt = followup(sources(db))
            return t.Status(
                model=state,
                case=CASE,
                demo=demo,
                appointment=t.Appointment(date=apt[0], source=apt[1]) if apt else None,
                version=epoch(db),
            )

    @app.get("/api/documents")
    def documents() -> list[t.Document]:
        with connection(path) as db:
            return [
                dict(r)
                for r in db.execute(
                    "SELECT id,title,date,kind,count(*) pages FROM documents JOIN pages ON doc=id GROUP BY id ORDER BY date,id"
                )
            ]

    @app.get("/api/documents/{uid}")
    def document(uid: str) -> t.Document:
        return store.required(next((d for d in documents() if d["id"] == uid), None))

    @app.get("/api/documents/{uid}/pages/{n}")
    def page(uid: str, n: int) -> t.Page:
        with connection(path) as db:
            row = store.required(
                db.execute(
                    "SELECT normalized,raw,digest FROM pages WHERE doc=? AND page=?",
                    (uid, n),
                ).fetchone()
            )
            if (
                sha(row["normalized"].encode()) != row["digest"]
                or normalize(row["raw"]) != row["normalized"]
            ):
                raise HTTPException(409, "This page could not be verified.")
            return t.Page(text=display(row["normalized"]), lines=display(row["raw"]))

    @app.get("/api/documents/{uid}/original")
    def original(uid: str):
        with connection(path) as db:
            row = store.required(
                db.execute(
                    "SELECT pdf,digest FROM documents WHERE id=?", (uid,)
                ).fetchone()
            )
            if sha(row["pdf"]) != row["digest"]:
                raise HTTPException(409, "This document could not be verified.")
            return Response(
                row["pdf"],
                media_type="application/pdf",
                headers={"Content-Disposition": f'attachment; filename="{uid}.pdf"'},
            )

    @app.get("/api/history")
    def history() -> list[t.SavedNote]:
        with connection(path) as db:
            return store.notes(db)

    @app.post("/api/history", status_code=201)
    def add(data: t.Note) -> t.SavedNote:
        with connection(path, True) as db:
            return store.note(db, data)

    @app.patch("/api/history/{uid}")
    def update(uid: int, data: t.UpdateNote) -> t.SavedNote:
        with connection(path, True) as db:
            return store.note(db, data, uid)

    @app.delete("/api/history/{uid}", status_code=204)
    def remove(uid: int, data: t.Edit):
        with connection(path, True) as db:
            store.note(db, data, uid, True)

    @app.get("/api/questions")
    def questions() -> list[t.SavedQuestion]:
        with connection(path) as db:
            return store.questions(db)

    @app.post("/api/questions", status_code=201)
    def save(data: t.Question) -> t.SavedQuestion:
        with connection(path, True) as db:
            return store.question(db, data)

    @app.patch("/api/questions/{uid}")
    def edit(uid: int, data: t.UpdateQuestion) -> t.SavedQuestion:
        with connection(path, True) as db:
            return store.question(db, data, uid)

    @app.delete("/api/questions/{uid}", status_code=204)
    def discard(uid: int, data: t.Edit):
        with connection(path, True) as db:
            store.check_revision(
                db.execute(
                    "DELETE FROM questions WHERE id=? AND revision=?",
                    (uid, data.revision),
                )
            )

    @app.get("/api/reader")
    def reader():
        from .assistant import BUILD

        return {"build": BUILD}

    @app.post("/api/ask")
    async def ask(data: t.Ask, request: Request) -> t.Answer:
        start = perf_counter()
        try:
            if isinstance(model, Model) and model.status() != "ready":
                return response(
                    "unavailable",
                    "Local AI is unavailable",
                    "Check that the local model has started, then try again.",
                    error="unavailable",
                )
            selector = model
            if isinstance(model, Model) and hasattr(app.state, "client"):
                selector = RequestSelector(model, request, app.state.client)
                selector.vectors = app.state.vectors
            if data.assistant:
                from .assistant import respond

                result = await asyncio.to_thread(respond, data, selector, path)
            else:
                result = await asyncio.to_thread(answer, data.question, selector, path)
            request.state.pipeline_ms = (perf_counter() - start) * 1000
            return result
        except ModelError as exc:
            if str(exc) == "cancelled":
                raise HTTPException(499, "Request cancelled.") from None
            raise HTTPException(503, "The local model could not respond.") from None
        except Changed:
            raise HTTPException(
                409, "Your history changed. Check your records again."
            ) from None

    dist = ROOT / "frontend/dist"
    if dist.is_dir():
        app.mount("/", StaticFiles(directory=dist, html=True))
    return app
