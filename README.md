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

Set `SECRET_KEY` in `.env` to a random value, for example the output of `openssl rand -hex 32`.

Install dependencies, create the tables and start the API:

```bash
cd backend
python -m venv ../venv && source ../venv/bin/activate
pip install -r requirements.txt
alembic upgrade head
uvicorn app.main:app --reload
```

Docs are at http://localhost:8000/docs. Run tests with `pytest` from `backend/`. They use a separate `shanyraq_test` database, which is created automatically.

## API

| Endpoint | Who | What |
|---|---|---|
| `POST /auth/register` | anyone | create a company and its first admin |
| `POST /auth/login` | anyone | log in with company slug, email and password |
| `POST /auth/refresh` | anyone with a refresh token | get a new pair of tokens |
| `GET /me` | any user | current user |
| `GET /departments` | any user | list departments of your company |
| `POST /departments` | admin | create a department |
| `GET /users`, `POST /users` | admin | list or create users |

## Design decisions

**Multi-tenancy: one database, a `tenant_id` on every table.** This is simpler to run than a schema or database per company and works well for many small tenants. To avoid forgetting the filter in a query, all data access goes through `TenantRepository`, which adds `tenant_id` itself. `tests/test_tenant_isolation.py` checks that one company cannot read another's rows.

**Indexes start with `tenant_id`.** Every query is for one company, so Postgres can narrow to that company first. `requests` has `(tenant_id, status)` and `(tenant_id, department_id)` for the two most common list views.

**Uniqueness is per tenant.** A department name or a user email only has to be unique inside one company, so the constraints are `(tenant_id, name)` and `(tenant_id, email)`. Two companies can both have an "HR" department.

**Enums are stored as plain text.** Roles and request statuses are `VARCHAR` columns, not Postgres enum types. Adding a status later is a code change instead of a database migration.

**Login needs a company slug.** Emails are only unique inside one company, so the same address can exist in two companies. The user logs in with the company slug plus email and password.

**The tenant comes from the token, the role from the database.** The token holds the user id and company id. On each request the user is loaded from the database inside that company, so a changed role or a removed user takes effect immediately instead of when the token expires. Access tokens last 15 minutes and refresh tokens 7 days. A refresh token cannot be used as an access token, or the other way round.

**Passwords are hashed with argon2.** Login returns the same error for a wrong company, email or password, so it does not reveal which one was wrong.

**Roles and resource checks are separate.** `require_role` answers "may this role call this endpoint". `can_manage_department` (`app/permissions.py`) answers "may this manager act on this department's data". Admins manage every department, managers only their own.

