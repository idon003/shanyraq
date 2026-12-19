import pytest
from sqlalchemy.exc import IntegrityError

from app.models import Tenant
from app.repositories import DepartmentRepository, RequestRepository, UserRepository


async def make_tenants(session):
    acme = Tenant(name="Acme", slug="acme")
    globex = Tenant(name="Globex", slug="globex")
    session.add_all([acme, globex])
    await session.commit()
    return acme, globex


async def test_tenant_cannot_see_other_tenants_departments(session):
    acme, globex = await make_tenants(session)

    acme_departments = DepartmentRepository(session, acme.id)
    it = acme_departments.add(name="IT")
    await session.commit()

    globex_departments = DepartmentRepository(session, globex.id)
    assert await globex_departments.get(it.id) is None
    assert await globex_departments.list() == []

    assert await acme_departments.get(it.id) is not None
    assert len(await acme_departments.list()) == 1


async def test_tenant_cannot_see_other_tenants_requests(session):
    acme, globex = await make_tenants(session)

    dept = DepartmentRepository(session, acme.id).add(name="IT")
    user = UserRepository(session, acme.id).add(
        email="ann@acme.com", full_name="Ann", password_hash="x"
    )
    await session.flush()

    request = RequestRepository(session, acme.id).add(
        title="New laptop", created_by_id=user.id, department_id=dept.id
    )
    await session.commit()

    assert await RequestRepository(session, globex.id).get(request.id) is None
    assert await RequestRepository(session, globex.id).list() == []
    assert await RequestRepository(session, acme.id).get(request.id) is not None


async def test_same_department_name_allowed_in_different_tenants(session):
    acme, globex = await make_tenants(session)

    DepartmentRepository(session, acme.id).add(name="HR")
    DepartmentRepository(session, globex.id).add(name="HR")
    await session.commit()


async def test_duplicate_department_name_rejected_within_a_tenant(session):
    acme, _ = await make_tenants(session)

    departments = DepartmentRepository(session, acme.id)
    departments.add(name="HR")
    departments.add(name="HR")

    with pytest.raises(IntegrityError):
        await session.commit()
