from fastapi import FastAPI
from fastapi.openapi.utils import get_openapi
from pydantic.json_schema import models_json_schema

from afos_api.application.pre_eligibility_models import PreEligibilityApiRequest
from afos_api.routes.pre_eligibility import router as pre_eligibility_router
from afos_api.schemas import HealthResponse

app = FastAPI(
    title="AFOS Domain API",
    description="Deterministic services for Agentic Finance OS.",
    version="0.1.0",
)

app.include_router(pre_eligibility_router)


def _openapi_schema() -> dict[str, object]:
    if app.openapi_schema is not None:
        return app.openapi_schema
    schema = get_openapi(
        title=app.title,
        version=app.version,
        description=app.description,
        routes=app.routes,
    )
    _, generated = models_json_schema(
        [(PreEligibilityApiRequest, "validation")],
        ref_template="#/components/schemas/{model}",
    )
    request_schemas = generated.get("$defs")
    if not isinstance(request_schemas, dict):
        raise RuntimeError("request schema generation failed")
    components = schema.setdefault("components", {}).setdefault("schemas", {})
    components.update(request_schemas)
    app.openapi_schema = schema
    return schema


app.openapi = _openapi_schema


@app.get("/health", response_model=HealthResponse, tags=["system"])
def health() -> HealthResponse:
    return HealthResponse(status="ok", service="afos-api", version="0.1.0")
