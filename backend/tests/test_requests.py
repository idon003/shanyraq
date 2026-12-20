import pytest

from tests.helpers import auth, create_department, create_user, register, user_id


@pytest.fixture
async def company(client):
    """Acme with an admin, two departments and a few users."""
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


async def create_request(client, company, who="alice", department="it", title="Laptop"):
    response = await client.post(
        "/requests",
        headers=auth(company["people"][who]),
        json={"title": title, "department_id": company[department]},
    )
    assert response.status_code == 201
    return response.json()["id"]


async def assign(client, company, request_id, to="it_agent", by="it_manager"):
    return await client.post(
        f"/requests/{request_id}/assign",
        headers=auth(company["people"][by]),
        json={"assignee_id": company["ids"][to]},
    )


async def set_status(client, company, request_id, status, by):
    return await client.post(
        f"/requests/{request_id}/status",
        headers=auth(company["people"][by]),
        json={"status": status},
    )


async def test_create_request(client, company):
    response = await client.post(
        "/requests",
        headers=auth(company["people"]["alice"]),
        json={"title": "Laptop", "description": "Need a new one", "department_id": company["it"]},
    )
    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "submitted"
    assert body["created_by_id"] == company["ids"]["alice"]
    assert body["assignee_id"] is None


async def test_cannot_create_request_for_another_companys_department(client, company):
    globex = await register(client, slug="globex", email="admin@globex.com")
    globex_dept = await create_department(client, globex, "IT")

    response = await client.post(
        "/requests",
        headers=auth(company["people"]["alice"]),
        json={"title": "Laptop", "department_id": globex_dept},
    )
    assert response.status_code == 404


async def test_who_can_see_a_request(client, company):
    request_id = await create_request(client, company, who="alice", department="it")

    can_see = ["alice", "it_manager", "admin"]
    cannot_see = ["bob", "hr_manager", "it_agent"]  # it_agent is not assigned yet
    for who in can_see:
        response = await client.get(f"/requests/{request_id}", headers=auth(company["people"][who]))
        assert response.status_code == 200, who
    for who in cannot_see:
        response = await client.get(f"/requests/{request_id}", headers=auth(company["people"][who]))
        assert response.status_code == 404, who


async def test_assignee_can_see_the_request_once_assigned(client, company):
    request_id = await create_request(client, company)
    await assign(client, company, request_id)

    response = await client.get(
        f"/requests/{request_id}", headers=auth(company["people"]["it_agent"])
    )
    assert response.status_code == 200


async def test_other_company_cannot_see_a_request(client, company):
    request_id = await create_request(client, company)
    globex = await register(client, slug="globex", email="admin@globex.com")

    response = await client.get(f"/requests/{request_id}", headers=auth(globex))
    assert response.status_code == 404
    assert (await client.get("/requests", headers=auth(globex))).json()["total"] == 0


async def test_list_only_shows_visible_requests(client, company):
    await create_request(client, company, who="alice", department="it")
    await create_request(client, company, who="bob", department="hr")

    async def titles_for(who):
        response = await client.get("/requests", headers=auth(company["people"][who]))
        return response.json()["total"]

    assert await titles_for("alice") == 1
    assert await titles_for("it_manager") == 1  # only the IT request
    assert await titles_for("hr_manager") == 1  # only the HR request
    assert await titles_for("admin") == 2


async def test_manager_assigns_a_request_in_their_department(client, company):
    request_id = await create_request(client, company)

    response = await assign(client, company, request_id)
    assert response.status_code == 200
    assert response.json()["status"] == "assigned"
    assert response.json()["assignee_id"] == company["ids"]["it_agent"]


async def test_assign_permissions(client, company):
    request_id = await create_request(client, company)

    # The creator can see the request but is not a manager: forbidden.
    assert (await assign(client, company, request_id, by="alice")).status_code == 403
    # A manager of another department cannot even see it.
    assert (await assign(client, company, request_id, by="hr_manager")).status_code == 404


async def test_assignee_must_be_in_the_requests_department(client, company):
    request_id = await create_request(client, company, department="it")

    response = await assign(client, company, request_id, to="hr_manager")
    assert response.status_code == 400


async def test_cannot_assign_twice(client, company):
    request_id = await create_request(client, company)
    assert (await assign(client, company, request_id)).status_code == 200
    assert (await assign(client, company, request_id)).status_code == 409


async def test_full_lifecycle(client, company):
    request_id = await create_request(client, company)
    await assign(client, company, request_id)

    started = await set_status(client, company, request_id, "in_progress", by="it_agent")
    assert started.json()["status"] == "in_progress"

    done = await set_status(client, company, request_id, "done", by="it_agent")
    assert done.json()["status"] == "done"


async def test_invalid_transitions_are_rejected(client, company):
    request_id = await create_request(client, company)

    # submitted -> done skips steps
    assert (await set_status(client, company, request_id, "done", by="it_manager")).status_code == 409

    await set_status(client, company, request_id, "rejected", by="it_manager")
    # rejected is final
    assert (await set_status(client, company, request_id, "in_progress", by="it_manager")).status_code == 409


async def test_status_endpoint_does_not_assign(client, company):
    request_id = await create_request(client, company)
    response = await set_status(client, company, request_id, "assigned", by="it_manager")
    assert response.status_code == 400


async def test_only_the_right_people_can_change_status(client, company):
    request_id = await create_request(client, company)
    await assign(client, company, request_id)

    # the creator cannot start work on their own request
    assert (await set_status(client, company, request_id, "in_progress", by="alice")).status_code == 403
    # a manager cannot cancel someone else's request
    assert (await set_status(client, company, request_id, "cancelled", by="it_manager")).status_code == 403


async def test_creator_can_cancel_before_work_starts(client, company):
    request_id = await create_request(client, company)
    response = await set_status(client, company, request_id, "cancelled", by="alice")
    assert response.json()["status"] == "cancelled"


async def test_creator_cannot_cancel_once_work_started(client, company):
    request_id = await create_request(client, company)
    await assign(client, company, request_id)
    await set_status(client, company, request_id, "in_progress", by="it_agent")

    response = await set_status(client, company, request_id, "cancelled", by="alice")
    assert response.status_code == 409


async def test_pagination_and_filters(client, company):
    for number in range(5):
        await create_request(client, company, title=f"Request {number}")
    done_id = await create_request(client, company, department="hr", title="HR thing")
    await set_status(client, company, done_id, "rejected", by="hr_manager")

    admin = auth(company["people"]["admin"])

    page = (await client.get("/requests?limit=2&offset=2", headers=admin)).json()
    assert page["total"] == 6
    assert len(page["items"]) == 2
    assert page["limit"] == 2 and page["offset"] == 2

    rejected = (await client.get("/requests?status=rejected", headers=admin)).json()
    assert [item["id"] for item in rejected["items"]] == [done_id]

    hr_only = (await client.get(f"/requests?department_id={company['hr']}", headers=admin)).json()
    assert hr_only["total"] == 1

    assert (await client.get("/requests?limit=1000", headers=admin)).status_code == 422


async def test_comments(client, company):
    request_id = await create_request(client, company)

    first = await client.post(
        f"/requests/{request_id}/comments",
        headers=auth(company["people"]["alice"]),
        json={"body": "Any news?"},
    )
    assert first.status_code == 201
    await client.post(
        f"/requests/{request_id}/comments",
        headers=auth(company["people"]["it_manager"]),
        json={"body": "Looking into it"},
    )

    comments = await client.get(
        f"/requests/{request_id}/comments", headers=auth(company["people"]["alice"])
    )
    assert [c["body"] for c in comments.json()] == ["Any news?", "Looking into it"]
    assert comments.json()[0]["author_id"] == company["ids"]["alice"]


async def test_cannot_comment_on_a_request_you_cannot_see(client, company):
    request_id = await create_request(client, company)

    for who in ("bob", "hr_manager"):
        headers = auth(company["people"][who])
        post = await client.post(
            f"/requests/{request_id}/comments", headers=headers, json={"body": "hi"}
        )
        get = await client.get(f"/requests/{request_id}/comments", headers=headers)
        assert post.status_code == 404
        assert get.status_code == 404
