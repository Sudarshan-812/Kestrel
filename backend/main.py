from __future__ import annotations

from contextlib import asynccontextmanager

from backend.api.routes import evaluations, evidence, investigations, overview
from backend.config import get_settings
from backend.db.database import AsyncSessionLocal, init_db
from backend.db.seed import seed_flagship_cases
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware


@asynccontextmanager
async def lifespan(_: FastAPI):
    await init_db()
    async with AsyncSessionLocal() as session:
        await seed_flagship_cases(session)
    yield


settings = get_settings()

app = FastAPI(
    title=settings.APP_NAME,
    version="0.1.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get(f"{settings.API_V1_PREFIX}/health", tags=["health"])
async def health_check() -> dict[str, str]:
    return {"status": "ok", "service": "kestrel-forensics"}


app.include_router(overview.router, prefix=settings.API_V1_PREFIX)
app.include_router(investigations.router, prefix=settings.API_V1_PREFIX)
app.include_router(evidence.router, prefix=settings.API_V1_PREFIX)
app.include_router(evaluations.router, prefix=settings.API_V1_PREFIX)
