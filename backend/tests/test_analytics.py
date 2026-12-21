from contextlib import contextmanager
from datetime import datetime, timedelta, timezone

from sqlalchemy import event, update

from app.models import Request
from tests.helpers import (
    assign,
    auth,
    create_department,
    create_request,
    register,
    set_status,
)


@contextmanager
def count_queries(engine):
    """Collects the SQL statements sent to the database inside the block."""
    statements = []

    def record(conn, cursor, statement, *args):
        statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        yield statements
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)


async def queries_for(client, company, url):
    with count_queries(client.engine) as statements:
        response = await client.get(url, headers=auth(company["people"]["admin"]))
    assert response.status_code == 200
    return len(statements)


async def finish(client, company, request_id):
    await assign(client, company, request_id)
    await set_status(client, company, request_id, "in_progress", by="it_agent")
    await set_status(client, company, request_id, "done", by="it_agent")


async def set_times(session, request_id, hours_to_finish):
    now = datetime.now(timezone.utc)
    await session.execute(
        update(Request)
        .where(Request.id == request_id)
        .values(created_at=now - timedelta(hours=hours_to_finish), completed_at=now)
    )
    await session.commit()


async def workload(client, tokens):
    response = await client.get("/analytics/workload", headers=auth(tokens))
    assert response.status_code == 200
    return {row["name"]: row for row in response.json()}


async def test_request_list_uses_the_same_number_of_queries_for_any_size(
    client, company
):
    await create_request(client, company)
    for_one = await queries_for(client, company, "/requests")

    for number in range(15):
        await create_request(client, company, title=f"Request {number}")
    for_many = await queries_for(client, company, "/requests")

    # load the user, count the requests, load the page
    assert for_one == for_many == 3


async def test_workload_uses_one_query_for_any_number_of_departments(client, company):
    before = await queries_for(client, company, "/analytics/workload")
    for name in ["Legal", "Finance", "Sales"]:
        await create_department(client, company["people"]["admin"], name)

    after = await queries_for(client, company, "/analytics/workload")

    # load the user, then one aggregate query
    assert before == after == 2


async def test_workload_counts_and_average(client, company, session):
    first = await create_request(client, company)
    second = await create_request(client, company)
    await finish(client, company, first)
    await finish(client, company, second)
    await set_times(session, first, hours_to_finish=2)
    await set_times(session, second, hours_to_finish=4)

    late = await create_request(client, company)
    await create_request(client, company)
    await session.execute(
        update(Request)
        .where(Request.id == late)
        .values(sla_due_at=datetime.now(timezone.utc) - timedelta(hours=1))
    )
    await session.commit()

    rows = await workload(client, company["people"]["admin"])

    it = rows["IT"]
    assert (it["open"], it["overdue"], it["done"]) == (2, 1, 2)
    assert round(it["avg_resolution_hours"], 2) == 3.0
    hr = rows["HR"]  # no requests, still listed
    assert (hr["open"], hr["overdue"], hr["done"]) == (0, 0, 0)
    assert hr["avg_resolution_hours"] is None


async def test_rejected_requests_are_not_open_or_done(client, company):
    request_id = await create_request(client, company)
    await set_status(client, company, request_id, "rejected", by="it_manager")

    it = (await workload(client, company["people"]["admin"]))["IT"]
    assert (it["open"], it["done"]) == (0, 0)


async def test_who_can_see_the_workload(client, company):
    await create_request(client, company)

    manager = await workload(client, company["people"]["it_manager"])
    assert list(manager) == ["IT"]

    response = await client.get(
        "/analytics/workload", headers=auth(company["people"]["alice"])
    )
    assert response.status_code == 403

    globex = await register(client, slug="globex", email="admin@globex.com")
    assert await workload(client, globex) == {}
