"""FastAPI app: job submission, SSE progress stream, JSON result, Excel download.

In-memory only. One process = one job store. No persistence, no auth — demo tier.
Pipeline runs as an asyncio.Task; StageStats stream through a per-job asyncio.Queue
and are served via text/event-stream to the browser.

Abuse protection (in-process, resets on restart):
- asyncio.Semaphore caps concurrent pipelines      → settings.WEB_MAX_CONCURRENT_JOBS
- Backlog cap rejects new jobs with 429            → settings.WEB_MAX_BACKLOG
- Per-process cost ceiling rejects with 503        → settings.WEB_COST_CAP_USD
- TTL cleanup evicts finished jobs                 → settings.WEB_JOB_TTL_SECONDS
"""
from __future__ import annotations

import asyncio
import json
import logging
import re
import time
import uuid
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass, field
from io import BytesIO
from pathlib import Path
from typing import Literal
from urllib.parse import quote

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel, Field

from src import settings
from src.models import Company, PipelineContext, StageStats
from src.pipeline import Pipeline
from src.report import ReportGenerator

logger = logging.getLogger(__name__)

_STAGE_LABELS = {
    "query_parser": "Разбор запроса",
    "search":       "Поиск в Яндексе",
    "scraper":      "Загрузка сайтов",
    "classifier":   "Отбор поставщиков",
    "merge":        "Объединение дубликатов",
}

JobStatus = Literal["pending", "running", "done", "error"]


@dataclass
class JobState:
    """In-memory job record. Holds completed result + live event queue."""
    job_id: str
    query: str
    status: JobStatus = "pending"
    companies: list[Company] = field(default_factory=list)
    ctx: PipelineContext | None = None
    error: str | None = None
    queue: asyncio.Queue[dict] = field(default_factory=asyncio.Queue)
    created_at: float = field(default_factory=time.monotonic)
    finished_at: float | None = None


class SearchRequest(BaseModel):
    query: str = Field(min_length=2, max_length=500)


def _event(kind: str, **data: object) -> dict:
    return {"event": kind, **data}


def _serialize_stage(s: StageStats) -> dict:
    return {
        "stage": s.stage,
        "label": _STAGE_LABELS.get(s.stage, s.stage),
        "in": s.in_count,
        "out": s.out_count,
        "duration_ms": s.duration_ms,
        "cost_usd": round(s.cost_usd, 4),
    }


def create_app() -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        task = asyncio.create_task(_cleanup_loop(app))
        try:
            yield
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    app = FastAPI(
        title="Roshim — Chemical Supplier Search",
        docs_url=None, redoc_url=None,
        lifespan=lifespan,
    )
    app.state.jobs = {}
    app.state.sem = asyncio.Semaphore(settings.WEB_MAX_CONCURRENT_JOBS)
    app.state.cost_used_usd = 0.0
    app.state.pipeline = Pipeline()

    # Security headers. CSP allowlists the two CDNs we actually use
    # (Tailwind Play, jsdelivr Alpine) + Google Fonts.
    # 'unsafe-inline' — for inline <script>/<style> blocks in index.html.
    # 'unsafe-eval'   — required by Alpine.js: it compiles directives
    #   (x-show, x-for, x-text) via `new Function(expr)`. Without it, every
    #   Alpine directive silently fails — elements ignore x-show/x-cloak,
    #   templates don't render, and the UI looks broken.
    #   An Alpine CSP build (@alpinejs/csp) avoids this but needs a
    #   different syntax; out of scope for this demo.
    _CSP = "; ".join([
        "default-src 'self'",
        "script-src 'self' 'unsafe-inline' 'unsafe-eval' https://cdn.tailwindcss.com https://cdn.jsdelivr.net",
        "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com",
        "font-src 'self' https://fonts.gstatic.com",
        "img-src 'self' data:",
        "connect-src 'self'",
        "frame-ancestors 'none'",
        "base-uri 'self'",
        "form-action 'self'",
    ])

    @app.middleware("http")
    async def _security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers.setdefault("X-Content-Type-Options", "nosniff")
        response.headers.setdefault("X-Frame-Options", "DENY")
        response.headers.setdefault("Referrer-Policy", "no-referrer")
        response.headers.setdefault("Permissions-Policy",
                                    "camera=(), microphone=(), geolocation=()")
        response.headers.setdefault("Content-Security-Policy", _CSP)
        return response

    base_dir = Path(__file__).parent
    templates = Jinja2Templates(directory=str(base_dir / "templates"))
    app.mount("/static", StaticFiles(directory=str(base_dir / "static")), name="static")

    # ── Pages ────────────────────────────────────────────────────────

    @app.get("/", response_class=HTMLResponse)
    async def index(request: Request) -> HTMLResponse:
        return templates.TemplateResponse("index.html", {"request": request})

    # ── API ──────────────────────────────────────────────────────────

    @app.post("/api/search")
    async def start_search(req: SearchRequest) -> JSONResponse:
        # 503 on cost ceiling — hard stop until operator restarts the process
        if app.state.cost_used_usd >= settings.WEB_COST_CAP_USD:
            raise HTTPException(
                status_code=503,
                detail=(f"process-wide cost cap ${settings.WEB_COST_CAP_USD:.2f} reached; "
                        f"restart the server to reset"),
            )
        # 429 on backlog cap — active + still-pending unfinished jobs
        unfinished = sum(1 for j in app.state.jobs.values() if j.finished_at is None)
        if unfinished >= settings.WEB_MAX_BACKLOG:
            raise HTTPException(
                status_code=429,
                detail=f"backlog full ({unfinished}/{settings.WEB_MAX_BACKLOG}); try again later",
                headers={"Retry-After": "10"},
            )

        job_id = uuid.uuid4().hex  # 128-bit, 32 chars
        job = JobState(job_id=job_id, query=req.query)
        app.state.jobs[job_id] = job
        asyncio.create_task(_run_job(app, job))
        return JSONResponse({"job_id": job_id})

    @app.get("/api/jobs/{job_id}/stream")
    async def stream(job_id: str, request: Request) -> StreamingResponse:
        job = app.state.jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")

        async def gen():
            # Snapshot first — client reconnecting to a finished job still sees status.
            yield _sse({"event": "snapshot", "status": job.status, "query": job.query})
            while True:
                if await request.is_disconnected():
                    break
                try:
                    ev = await asyncio.wait_for(job.queue.get(), timeout=15.0)
                except asyncio.TimeoutError:
                    # SSE keep-alive (comment line)
                    yield ": keepalive\n\n"
                    continue
                yield _sse(ev)
                if ev.get("event") in ("done", "error"):
                    break

        return StreamingResponse(
            gen(),
            media_type="text/event-stream",
            headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
        )

    @app.get("/api/jobs/{job_id}/result")
    async def result(job_id: str) -> JSONResponse:
        job = app.state.jobs.get(job_id)
        if not job:
            raise HTTPException(status_code=404, detail="job not found")
        if job.status == "error":
            # Server-side log has full exception; client gets sanitized error class only.
            raise HTTPException(status_code=500, detail=job.error or "pipeline failed")
        if job.status != "done":
            raise HTTPException(status_code=425, detail="job not finished")
        return JSONResponse({
            "job_id": job.job_id,
            "query": job.query,
            "companies": [c.model_dump(mode="json") for c in job.companies],
            "stages": [_serialize_stage(s) for s in (job.ctx.stages if job.ctx else [])],
            "trace_id": job.ctx.trace_id if job.ctx else None,
            "rejected_count": len(job.ctx.rejected) if job.ctx else 0,
        })

    @app.get("/api/jobs/{job_id}/excel")
    async def excel(job_id: str) -> Response:
        job = app.state.jobs.get(job_id)
        if not job or job.status != "done" or job.ctx is None:
            raise HTTPException(status_code=404, detail="job not ready")
        buf = BytesIO()
        ReportGenerator().write_to(job.companies, buf)
        # RFC 5987: filename (ASCII fallback) + filename* (UTF-8 encoded).
        utf_name = f"roshim_{_slug(job.query)}.xlsx"
        ascii_name = f"roshim_{job.job_id[:12]}.xlsx"
        disposition = (
            f'attachment; filename="{ascii_name}"; '
            f"filename*=UTF-8''{quote(utf_name, safe='')}"
        )
        return Response(
            content=buf.getvalue(),
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": disposition},
        )

    @app.get("/api/health")
    async def health() -> JSONResponse:
        """Operator-visible limits + usage snapshot."""
        jobs = app.state.jobs
        return JSONResponse({
            "jobs_in_memory": len(jobs),
            "unfinished": sum(1 for j in jobs.values() if j.finished_at is None),
            "cost_used_usd": round(app.state.cost_used_usd, 4),
            "limits": {
                "max_concurrent": settings.WEB_MAX_CONCURRENT_JOBS,
                "max_backlog":    settings.WEB_MAX_BACKLOG,
                "cost_cap_usd":   settings.WEB_COST_CAP_USD,
                "ttl_seconds":    settings.WEB_JOB_TTL_SECONDS,
            },
        })

    return app


# ── Internals ────────────────────────────────────────────────────────

async def _run_job(app: FastAPI, job: JobState) -> None:
    """Background task: wait for a slot, run pipeline, pump events, account cost."""
    sem: asyncio.Semaphore = app.state.sem
    pipeline: Pipeline = app.state.pipeline

    async with sem:
        job.status = "running"
        await job.queue.put(_event("started", query=job.query))

        async def on_stage(s: StageStats) -> None:
            app.state.cost_used_usd += s.cost_usd
            await job.queue.put(_event("stage", **_serialize_stage(s)))

        try:
            companies, ctx = await pipeline.run(job.query, on_stage=on_stage)
            job.companies = companies
            job.ctx = ctx
            job.status = "done"
            await job.queue.put(_event(
                "done",
                count=len(companies),
                trace_id=ctx.trace_id,
                rejected=len(ctx.rejected),
            ))
        except Exception as exc:
            logger.exception("pipeline failed for job %s", job.job_id)
            job.status = "error"
            # Client sees exception class only; full text is in server logs.
            job.error = type(exc).__name__
            await job.queue.put(_event("error", message=job.error))
        finally:
            job.finished_at = time.monotonic()


async def _cleanup_loop(app: FastAPI) -> None:
    """Periodically evict finished jobs older than TTL. Runs for app lifetime."""
    ttl = settings.WEB_JOB_TTL_SECONDS
    sweep = settings.WEB_JOB_SWEEP_SECONDS
    while True:
        await asyncio.sleep(sweep)
        now = time.monotonic()
        jobs: dict[str, JobState] = app.state.jobs
        stale = [jid for jid, j in jobs.items()
                 if j.finished_at is not None and (now - j.finished_at) > ttl]
        for jid in stale:
            jobs.pop(jid, None)
        if stale:
            logger.info("cleanup: evicted %d finished jobs (ttl=%ds)", len(stale), ttl)


def _sse(payload: dict) -> str:
    """Format a dict as one SSE message."""
    return f"data: {json.dumps(payload, ensure_ascii=False)}\n\n"


def _slug(s: str, limit: int = 30) -> str:
    s = re.sub(r"[^\w\s-]", "", s.lower(), flags=re.UNICODE)
    s = re.sub(r"\s+", "_", s).strip("_")
    return s[:limit] or "query"


__all__ = ["create_app", "JobState", "SearchRequest"]
