from fastapi import FastAPI

from afos_api.schemas import HealthResponse

app = FastAPI(
    title="AFOS Domain API",
    description="Deterministic services for Agentic Finance OS.",
    version="0.1.0",
)


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="afos-api", version="0.1.0")

