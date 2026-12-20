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
| `POST /requests` | any user | submit a request to a department |
| `GET /requests` | any user | list the requests you can see (`status`, `department_id`, `limit`, `offset`) |
| `GET /requests/{id}` | any user | one request, if you can see it |
| `POST /requests/{id}/assign` | manager of the department, admin | give the request to someone in that department |
| `POST /requests/{id}/status` | depends on the status | move the request forward, reject it or cancel it |
| `GET /requests/{id}/history` | anyone who can see the request | who did what and when, with the state before and after |
| `GET/POST /requests/{id}/comments` | anyone who can see the request | read or add comments |

## Design decisions

**Multi-tenancy: one database, a `tenant_id` on every table.** This is simpler to run than a schema or database per company and works well for many small tenants. To avoid forgetting the filter in a query, all data access goes through `TenantRepository`, which adds `tenant_id` itself. `tests/test_tenant_isolation.py` checks that one company cannot read another's rows.

**Indexes start with `tenant_id`.** Every query is for one company, so Postgres can narrow to that company first. `requests` has `(tenant_id, status)` and `(tenant_id, department_id)` for the two most common list views.

**Uniqueness is per tenant.** A department name or a user email only has to be unique inside one company, so the constraints are `(tenant_id, name)` and `(tenant_id, email)`. Two companies can both have an "HR" department.

**Enums are stored as plain text.** Roles and request statuses are `VARCHAR` columns, not Postgres enum types. Adding a status later is a code change instead of a database migration.

**Login needs a company slug.** Emails are only unique inside one company, so the same address can exist in two companies. The user logs in with the company slug plus email and password.

**The tenant comes from the token, the role from the database.** The token holds the user id and company id. On each request the user is loaded from the database inside that company, so a changed role or a removed user takes effect immediately instead of when the token expires. Access tokens last 15 minutes and refresh tokens 7 days. A refresh token cannot be used as an access token, or the other way round.

**Passwords are hashed with argon2.** Login returns the same error for a wrong company, email or password, so it does not reveal which one was wrong.

**Roles and resource checks are separate.** `require_role` answers "may this role call this endpoint". `can_manage_department` (`app/permissions.py`) answers "may this manager act on this department's data". Admins manage every department, managers only their own.

**A request moves through a fixed set of statuses.** `submitted` goes to `assigned`, then `in_progress`, then `done`. A request can be `rejected` at any point before it is done, and `cancelled` by its creator before work starts. `done`, `rejected` and `cancelled` are final. The allowed moves are one dictionary in `app/workflow.py`, so the rules are easy to read and test. An invalid move returns 409, and a move you are not allowed to make returns 403.

**Who can see a request is a database filter, not a check after loading.** Employees see requests they created or are assigned to, managers also see their department's requests, and admins see all. The rule is a SQL condition (`visible_requests` in `app/permissions.py`), so lists and pagination counts are right without loading rows only to throw them away. A request you cannot see returns 404, the same as one that does not exist, so its existence is not revealed.

**Lists are paginated** with `limit` (1 to 100) and `offset`, and return the total count. Newest requests come first.

**Two people cannot change the same request at once.** Assigning or changing the status first locks the request's row (`SELECT ... FOR UPDATE`), checks the rules, writes, and commits. If two managers press "assign" at the same moment, the second waits for the first to finish and then sees the request is already assigned, so it gets a 409 instead of silently overwriting the first. I chose a row lock over an optimistic version column because conflicts here are real and the lock is held for a few milliseconds. The lock is only on the one request, so requests do not block each other. `tests/test_concurrency.py` fires ten assigns at once and checks that exactly one wins and that the saved assignee is the winner's.

**The audit log is saved in the same transaction as the change.** Creating a request, assigning it and every status change add a row to `audit_logs` (who, what, when, and the values before and after as JSON), and one `commit` saves both. If the audit row cannot be written, the change is rolled back too, so there is never a change without a record, or a record of something that did not happen. Changes that are refused (403, 409) are not logged because nothing happened. The log is append-only in the code: the repository only has `record` and `list_for`, and there is no endpoint to edit or delete entries. Anyone who can see a request can read its history, so employees can follow the progress of their own requests. `tests/test_audit.py` includes a test that breaks the audit write on purpose and checks the request is left unchanged.

