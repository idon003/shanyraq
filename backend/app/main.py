from fastapi import FastAPI

app = FastAPI(title="Shanyraq")


@app.get("/health")
def health():
    return {"status": "ok"}
