from fastapi import FastAPI

app = FastAPI(title="corpus uv fastapi")


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}
