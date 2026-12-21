from redis.asyncio import Redis

from app import cache
from app.models import Department
from tests.helpers import auth, create_department, register


async def names(client, tokens):
    response = await client.get("/departments", headers=auth(tokens))
    assert response.status_code == 200
    return [d["name"] for d in response.json()]


async def add_behind_the_apis_back(session, name):
    """Insert straight into the database, so nothing invalidates the cache."""
    session.add(Department(tenant_id=1, name=name))
    await session.commit()


async def test_second_read_comes_from_the_cache(client, session):
    admin = await register(client)
    await create_department(client, admin, "IT")
    assert await names(client, admin) == ["IT"]

    await add_behind_the_apis_back(session, "Legal")

    assert await names(client, admin) == ["IT"]  # still the cached list


async def test_creating_and_updating_refresh_the_list(client):
    admin = await register(client)
    it = await create_department(client, admin, "IT")
    assert await names(client, admin) == ["IT"]

    await create_department(client, admin, "HR")
    assert await names(client, admin) == ["IT", "HR"]

    await client.patch(f"/departments/{it}", headers=auth(admin), json={"sla_hours": 5})
    response = await client.get("/departments", headers=auth(admin))
    assert response.json()[0]["sla_hours"] == 5


async def test_each_company_has_its_own_cache(client):
    acme = await register(client, slug="acme", email="admin@acme.com")
    globex = await register(client, slug="globex", email="admin@globex.com")
    await create_department(client, acme, "IT")

    assert await names(client, acme) == ["IT"]
    assert await names(client, globex) == []


async def test_change_during_a_load_is_not_lost():
    async def load_old():
        await cache.invalidate(1, "things")  # someone changes the data meanwhile
        return ["old"]

    async def load_new():
        return ["new"]

    assert await cache.cached(1, "things", load_old) == ["old"]
    assert await cache.cached(1, "things", load_new) == ["new"]


async def test_api_works_when_redis_is_down(client, monkeypatch):
    nothing_listens_here = Redis.from_url(
        "redis://localhost:1/0", socket_connect_timeout=0.2
    )
    monkeypatch.setattr(cache, "redis", nothing_listens_here)

    admin = await register(client)
    await create_department(client, admin, "IT")
    assert await names(client, admin) == ["IT"]
