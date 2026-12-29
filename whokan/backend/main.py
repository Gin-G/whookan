from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import asyncio
import logging
import os
from sqlalchemy.exc import OperationalError

from app.core.config import settings
from app.db.database import engine

logging.basicConfig(level=settings.LOG_LEVEL.upper(), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("whokan")

# Import api_router last, after database setup
app = FastAPI(
    title=settings.PROJECT_NAME,
    openapi_url=f"{settings.API_V1_STR}/openapi.json"
)

# Set all CORS enabled origins
if settings.BACKEND_CORS_ORIGINS:
    app.add_middleware(
        CORSMiddleware,
        allow_origins=[str(origin) for origin in settings.BACKEND_CORS_ORIGINS],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

async def wait_for_db():
    """Wait for database to be ready"""
    max_retries = 30
    retry_count = 0
    
    while retry_count < max_retries:
        try:
            # Try to connect to database
            connection = engine.connect()
            connection.close()
            log.info("Database connection successful!")
            return True
        except OperationalError:
            retry_count += 1
            log.warning("Database not ready, retrying (%s/%s)", retry_count, max_retries)
            await asyncio.sleep(2)
    
    raise Exception("Could not connect to database after maximum retries")

@app.on_event("startup")
async def startup_event():
    # Wait for database to be ready
    await wait_for_db()

    # Import models here to ensure they're loaded
    from app.db.models import Base

    if os.environ.get("ENVIRONMENT") == "test":
        # Fast path for tests: create tables directly
        Base.metadata.create_all(bind=engine)
        log.info("Database tables created (test mode)!")
    else:
        # Production: run alembic migrations
        from sqlalchemy import inspect as sa_inspect
        from alembic import command
        from alembic.config import Config as AlembicConfig

        tables = sa_inspect(engine).get_table_names()

        cfg = AlembicConfig("alembic.ini")
        if tables and "alembic_version" not in tables:
            # Made by create_all before Alembic was in use: already at 0001.
            command.stamp(cfg, "0001")
        command.upgrade(cfg, "head")
        log.info("Alembic migrations applied!")

    # Example accounts have a published password, so never in production.
    if settings.ENVIRONMENT != "production":
        from app.db.session import add_example_data
        add_example_data()

# Import and include router after startup event is defined
from app.api.api import api_router
app.include_router(api_router, prefix=settings.API_V1_STR)

@app.get("/health")
async def health_check():
    try:
        # Try to connect to database
        connection = engine.connect()
        connection.close()
        return {"status": "healthy", "database": "connected", "version": os.environ.get("APP_VERSION", "")}
    except Exception:
        return JSONResponse(status_code=503, content={"status": "unhealthy", "database": "disconnected"})
