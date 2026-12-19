import pytest

from app.models import Role, User
from app.permissions import can_manage_department
from tests.helpers import auth, create_user, register


async def test_only_admin_can_create_departments(client):
    admin = await register(client)
    manager = await create_user(client, admin, "manager@acme.com", role="manager")
    employee = await create_user(client, admin, "emp@acme.com")

    for tokens, expected in [(admin, 201), (manager, 403), (employee, 403)]:
        response = await client.post(
            "/departments", headers=auth(tokens), json={"name": f"IT-{expected}"}
        )
        assert response.status_code == expected


async def test_only_admin_can_manage_users(client):
    admin = await register(client)
    employee = await create_user(client, admin, "emp@acme.com")

    assert (await client.get("/users", headers=auth(admin))).status_code == 200
    assert (await client.get("/users", headers=auth(employee))).status_code == 403

    response = await client.post(
        "/users",
        headers=auth(employee),
        json={"email": "new@acme.com", "full_name": "New", "password": "password123"},
    )
    assert response.status_code == 403


async def test_everyone_can_list_departments(client):
    admin = await register(client)
    employee = await create_user(client, admin, "emp@acme.com")
    await client.post("/departments", headers=auth(admin), json={"name": "IT"})

    response = await client.get("/departments", headers=auth(employee))
    assert [d["name"] for d in response.json()] == ["IT"]


async def test_tokens_only_see_their_own_company(client):
    acme = await register(client, slug="acme", email="admin@acme.com")
    globex = await register(client, slug="globex", email="admin@globex.com")
    await client.post("/departments", headers=auth(acme), json={"name": "IT"})

    response = await client.get("/departments", headers=auth(globex))
    assert response.json() == []
    users = await client.get("/users", headers=auth(globex))
    assert [u["email"] for u in users.json()] == ["admin@globex.com"]


async def test_cannot_put_a_user_in_another_companys_department(client):
    acme = await register(client, slug="acme", email="admin@acme.com")
    globex = await register(client, slug="globex", email="admin@globex.com")
    department = await client.post(
        "/departments", headers=auth(acme), json={"name": "IT"}
    )

    response = await client.post(
        "/users",
        headers=auth(globex),
        json={
            "email": "spy@globex.com",
            "full_name": "Spy",
            "password": "password123",
            "department_id": department.json()["id"],
        },
    )
    assert response.status_code == 404


@pytest.mark.parametrize(
    "role, own_department, target, allowed",
    [
        (Role.admin, None, 1, True),
        (Role.manager, 1, 1, True),
        (Role.manager, 1, 2, False),
        (Role.manager, None, 1, False),
        (Role.employee, 1, 1, False),
    ],
)
def test_can_manage_department(role, own_department, target, allowed):
    user = User(role=role, department_id=own_department)
    assert can_manage_department(user, target) is allowed
