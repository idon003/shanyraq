from fastapi import FastAPI

from app.routers import (
    analytics,
    auth,
    departments,
    notifications,
    requests,
    users,
)

app = FastAPI(title="Shanyraq")
app.include_router(auth.router)
app.include_router(departments.router)
app.include_router(users.router)
app.include_router(requests.router)
app.include_router(notifications.router)
app.include_router(analytics.router)


@app.get("/health")
def health():
    return {"status": "ok"}
