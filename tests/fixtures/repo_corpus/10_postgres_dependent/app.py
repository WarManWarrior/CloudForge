import os

from fastapi import FastAPI

DATABASE_URL = os.environ["DATABASE_URL"]  # required at import time

app = FastAPI(title="corpus postgres fastapi")


@app.get("/health")
def health() -> dict[str, object]:
    return {"status": "ok", "database_configured": bool(DATABASE_URL)}
