from fastapi import FastAPI

from app.routers import auth, departments, requests, users

app = FastAPI(title="Shanyraq")
app.include_router(auth.router)
app.include_router(departments.router)
app.include_router(users.router)
app.include_router(requests.router)


@app.get("/health")
def health():
    return {"status": "ok"}
