"""Four trusted-local endpoints over the existing durable distributed store."""

import asyncio
from contextlib import asynccontextmanager
from typing import Annotated

from fastapi import FastAPI, HTTPException, Query
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from agentprobe.distributed.errors import BatchConflict, BatchNotFound
from agentprobe.distributed.models import make_tasks
from agentprobe.operational import configure_json_logging, correlation, event

from .middleware import RequestGuard
from .models import AcceptedBatch, APIError, BatchId, BatchProgress, BatchSubmission, Health, ResultPage


def create_app(*, store=None, queue=None):
    @asynccontextmanager
    async def lifespan(app):
        from agentprobe.distributed.settings import store_from_env, queue_from_env
        configure_json_logging()
        app.state.store = store if store is not None else store_from_env()
        app.state.queue = queue if queue is not None else queue_from_env()
        try:
            yield
        finally:
            await app.state.queue.close()

    app = FastAPI(title="AgentProbe local execution API", version="0.1.0",
                  description="Trusted local offline execution. Completed runs are not correctness grades.",
                  lifespan=lifespan, redoc_url=None)
    app.add_middleware(RequestGuard)
    errors = {code: {"model": APIError} for code in (404, 409, 413, 422, 500, 503)}

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request, exc):
        # FastAPI's default validation errors include private input values and exception context.
        return JSONResponse(APIError(code="invalid_request", message="Invalid request").model_dump(), status_code=422)

    @app.exception_handler(StarletteHTTPException)
    async def http_error(request, exc):
        names = {404: ("not_found", "Batch or route not found"), 409: ("batch_conflict", "Batch ID conflicts with an existing submission"),
                 422: ("invalid_request", "Invalid offline batch"), 503: ("dependency_unavailable", "Required dependency unavailable")}
        code, message = names.get(exc.status_code, ("request_failed", "Request failed"))
        return JSONResponse(APIError(code=code, message=message).model_dump(), status_code=exc.status_code)

    @app.exception_handler(BatchNotFound)
    async def missing_batch(request, exc):
        return await http_error(request, HTTPException(404))

    @app.exception_handler(BatchConflict)
    async def conflicting_batch(request, exc):
        return await http_error(request, HTTPException(409))

    # Errors are imported here, so the standalone CLI does not import optional drivers.
    from agentprobe.distributed.worker import SERVICE_ERRORS
    async def dependency_error(request, exc):
        return await http_error(request, HTTPException(503))

    for error_type in SERVICE_ERRORS:
        app.add_exception_handler(error_type, dependency_error)

    async def ready_store():
        await app.state.store.initialize()
        return app.state.store

    @app.post("/batches", response_model=AcceptedBatch, status_code=202, responses=errors)
    async def submit(body: BatchSubmission):
        correlation.set({**correlation.get(), "batch_id": body.batch_id})
        try:
            tasks = make_tasks(body.batch_id, body.cases, body.config, body.repetitions)
        except (ValueError, KeyError, TypeError, IndexError):
            raise HTTPException(422) from None
        target = await ready_store()
        await target.submit(tasks, app.state.queue.namespace)
        pending, published = False, None
        try:
            async with asyncio.timeout(10):
                await app.state.queue.initialize()
                published = await target.publish_pending(app.state.queue, batch_id=body.batch_id, limit=200)
        except (*SERVICE_ERRORS, TimeoutError):
            # Submission is already durable. Existing workers reconcile this outbox.
            pending = True
            event("task_publication_deferred", batch_id=body.batch_id, publication_pending=True,
                  error_classification="dependency_unavailable")
        return AcceptedBatch(batch_id=body.batch_id, total_logical_tasks=len(tasks),
                             publication_pending=pending, published_messages=published)

    @app.get("/batches/{batch_id}", response_model=BatchProgress, responses=errors)
    async def progress(batch_id: BatchId):
        correlation.set({**correlation.get(), "batch_id": batch_id})
        target = await ready_store()
        return BatchProgress.from_store(await target.status(batch_id, namespace=app.state.queue.namespace))

    @app.get("/batches/{batch_id}/results", response_model=ResultPage, responses=errors)
    async def results(batch_id: BatchId, limit: Annotated[int, Query(ge=1, le=20)] = 10,
                      cursor: Annotated[str | None, Query(pattern=r"^[a-f0-9]{64}$")] = None):
        correlation.set({**correlation.get(), "batch_id": batch_id})
        target = await ready_store()
        status = await target.status(batch_id, namespace=app.state.queue.namespace)
        items, next_cursor = await target.results_page(batch_id, app.state.queue.namespace, limit=limit, after=cursor)
        return ResultPage(batch_id=batch_id, items=items, next_cursor=next_cursor, batch_complete=status["finished"])

    @app.get("/health", response_model=Health, responses={503: {"model": Health}})
    async def health():
        async def postgres_ready():
            try:
                async with asyncio.timeout(5):
                    await app.state.store.initialize()
                return True
            except Exception:
                return False

        async def redis_ready():
            try:
                async with asyncio.timeout(5):
                    return bool(await app.state.queue.client.ping())
            except Exception:
                return False
        postgres, redis = await asyncio.gather(postgres_ready(), redis_ready())
        ready = postgres and redis
        body = Health(ready=ready, postgres=postgres, redis=redis)
        return JSONResponse(body.model_dump(), status_code=200 if ready else 503)

    return app
