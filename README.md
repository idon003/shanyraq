# Shanyraq

Every request. Every department. One place.

Shanyraq is a multi-tenant platform for managing internal company requests. Employees submit requests (a new laptop, an employment certificate, a contract review), departments pick them up, and everyone can follow a request from submission to completion.

## Stack

FastAPI, PostgreSQL, SQLAlchemy (async), Alembic

## Running locally

Create the env file and start the database:

```bash
cp .env.example .env
docker compose up -d
```

Install dependencies, create the tables and start the API:

```bash
cd backend
python -m venv ../venv && source ../venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Docs are at http://localhost:8000/docs. Run tests with `pytest` from `backend/`. They use a separate `shanyraq_test` database, which is created automatically.

## Design decisions

**Multi-tenancy: one database, a `tenant_id` on every table.** This is simpler to run than a schema or database per company and works well for many small tenants. To avoid forgetting the filter in a query, all data access goes through `TenantRepository`, which adds `tenant_id` itself. `tests/test_tenant_isolation.py` checks that one company cannot read another's rows.

**Indexes start with `tenant_id`.** Every query is for one company, so Postgres can narrow to that company first. `requests` has `(tenant_id, status)` and `(tenant_id, department_id)` for the two most common list views.

**Uniqueness is per tenant.** A department name or a user email only has to be unique inside one company, so the constraints are `(tenant_id, name)` and `(tenant_id, email)`. Two companies can both have an "HR" department.

**Enums are stored as plain text.** Roles and request statuses are `VARCHAR` columns, not Postgres enum types. Adding a status later is a code change instead of a database migration.
