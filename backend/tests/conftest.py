import asyncio

import pytest
from httpx import ASGITransport, AsyncClient
from redis.asyncio import Redis
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.pool import NullPool

from app import cache
from app.core.config import settings
from app import models  # noqa: F401
from app.db.base import Base
from app.db.session import get_session
from app.main import app
from tests.helpers import create_department, create_user, register, user_id

server_url, _, _ = settings.database_url.rpartition("/")
TEST_DB_URL = f"{server_url}/shanyraq_test"
# Redis database 15 is only for tests: it is emptied before every test.
TEST_REDIS_URL = f"{settings.redis_url.rpartition('/')[0]}/15"


@pytest.fixture(autouse=True)
async def redis(monkeypatch):
    """Ids restart in every test, so the cache has to start empty too."""
    client = Redis.from_url(TEST_REDIS_URL, decode_responses=True)
    await client.flushdb()
    monkeypatch.setattr(cache, "redis", client)
    yield client
    await client.aclose()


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
async def engine():
    """An engine for the test database, with fresh empty tables for each test."""
    engine = create_async_engine(TEST_DB_URL, poolclass=NullPool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)
        await conn.run_sync(Base.metadata.create_all)
    yield engine
    await engine.dispose()


@pytest.fixture
async def session(engine):
    async with AsyncSession(engine, expire_on_commit=False) as session:
        yield session


@pytest.fixture
async def client(engine):
    """An HTTP client for the app. Like in production, each request gets its own
    session and database connection, so requests can run in parallel."""

    async def new_session():
        async with AsyncSession(engine, expire_on_commit=False) as session:
            yield session

    app.dependency_overrides[get_session] = new_session
    async with AsyncClient(
        transport=ASGITransport(app=app), base_url="http://test"
    ) as client:
        client.engine = engine  # lets helpers read emails from the test database
        yield client
    app.dependency_overrides.clear()


@pytest.fixture
async def company(client):
    """Acme with an admin, two departments (IT and HR) and a few users."""
    admin = await register(client)
    it = await create_department(client, admin, "IT")
    hr = await create_department(client, admin, "HR")

    people = {
        "admin": admin,
        "it_manager": await create_user(client, admin, "itm@acme.com", "manager", it),
        "it_agent": await create_user(client, admin, "agent@acme.com", "employee", it),
        "hr_manager": await create_user(client, admin, "hrm@acme.com", "manager", hr),
        "alice": await create_user(client, admin, "alice@acme.com"),
        "bob": await create_user(client, admin, "bob@acme.com"),
    }
    ids = {name: await user_id(client, tokens) for name, tokens in people.items()}
    return {"people": people, "ids": ids, "it": it, "hr": hr}
