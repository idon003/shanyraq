import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app.core.config import settings
from app.db.base import Base
from app import models  # noqa: F401

server_url, _, _ = settings.database_url.rpartition("/")
TEST_DB_URL = f"{server_url}/shanyraq_test"


@pytest.fixture(scope="session", autouse=True)
def create_test_database():
    async def create():
        engine = create_async_engine(
            f"{server_url}/postgres", isolation_level="AUTOCOMMIT"
        )
        async with engine.connect() as conn:
            exists = await conn.scalar(
                text("SELECT 1 FROM pg_database WHERE datname = 'shanyraq_test'")
            )
            if not exists:
                await conn.execute(text("CREATE DATABASE shanyraq_test"))
        await engine.dispose()

    asyncio.run(create())


@pytest.fixture
async def session():
    """A session on a fresh, empty set of tables for each test."""
    engine = create_async_engine(TEST_DB_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session
    await engine.dispose()
