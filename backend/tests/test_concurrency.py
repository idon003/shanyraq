import asyncio

from tests.helpers import (
    assign,
    auth,
    create_request,
    create_user,
    set_status,
    user_id,
)


async def test_parallel_assigns_only_one_wins(client, company):
    admin = company["people"]["admin"]
    second_agent = await create_user(
        client, admin, "agent2@acme.com", "employee", company["it"]
    )
    assignees = [company["ids"]["it_agent"], await user_id(client, second_agent)]
    request_id = await create_request(client, company)

    # Ten managers' clicks arrive at the same moment, each wanting a different assignee.
    responses = await asyncio.gather(
        *[
            client.post(
                f"/requests/{request_id}/assign",
                headers=auth(company["people"]["it_manager"]),
                json={"assignee_id": assignee},
            )
            for assignee in assignees * 5
        ]
    )

    assert sorted(r.status_code for r in responses) == [200] + [409] * 9

    winner = next(r for r in responses if r.status_code == 200).json()
    saved = await client.get(f"/requests/{request_id}", headers=auth(admin))
    assert saved.json()["assignee_id"] == winner["assignee_id"]
    assert saved.json()["status"] == "assigned"


async def test_cancel_and_start_work_at_the_same_time(client, company):
    request_ids = [
        await create_request(client, company, title=f"Request {n}") for n in range(5)
    ]
    for request_id in request_ids:
        await assign(client, company, request_id)

    # For each request the creator cancels while the assignee starts work.
    # Both moves are allowed from "assigned", but only one can happen.
    calls = []
    for request_id in request_ids:
        calls.append(set_status(client, company, request_id, "cancelled", by="alice"))
        calls.append(set_status(client, company, request_id, "in_progress", by="it_agent"))
    responses = await asyncio.gather(*calls)

    for number, request_id in enumerate(request_ids):
        cancel, start = responses[2 * number], responses[2 * number + 1]
        assert sorted([cancel.status_code, start.status_code]) == [200, 409]

        winner = cancel if cancel.status_code == 200 else start
        saved = await client.get(
            f"/requests/{request_id}", headers=auth(company["people"]["admin"])
        )
        assert saved.json()["status"] == winner.json()["status"]
