import asyncio
from contextlib import asynccontextmanager
from fastapi import FastAPI
from app.api.health import router as health_router
from app.api.github import router as github_router
from app.api.issues import router as issues_router
from app.api.executions import recover_pending_executions, router as executions_router
from app.api.auth import router as auth_router
from app.services.polling import issue_poll_loop


@asynccontextmanager
async def lifespan(app: FastAPI):
    poller = asyncio.create_task(issue_poll_loop(), name="github-issue-poller")
    recovery = asyncio.create_task(asyncio.to_thread(recover_pending_executions), name="execution-recovery")
    try:
        yield
    finally:
        poller.cancel()
        recovery.cancel()
        try:
            await asyncio.gather(poller, recovery, return_exceptions=True)
        except asyncio.CancelledError:
            pass

app = FastAPI(title="Autonomous GitHub Developer Agent", version="0.2.0", lifespan=lifespan)
app.include_router(health_router, prefix="/api/v1")
app.include_router(auth_router, prefix="/api/v1")
app.include_router(github_router, prefix="/api/v1")
app.include_router(issues_router, prefix="/api/v1")
app.include_router(executions_router, prefix="/api/v1")
