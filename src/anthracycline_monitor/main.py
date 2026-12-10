"""FastAPI application assembly: exception handlers, API v1, and SSO portal."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from anthracycline_monitor.core.config import API_V1_PREFIX
from anthracycline_monitor.core.database import Base, engine
from anthracycline_monitor.core.exception_handlers import (
    register_exception_handlers,
)
from anthracycline_monitor.routers import auth, clinical, drugs, patients

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Anthracycline Cumulative Dose Monitor API",
    description=(
        "Enterprise cardio-oncology CDSS API with SSO authentication, "
        "BSA calculations, and multi-tier cardiotoxicity risk stratification."
    ),
    version="1.0.0",
)

register_exception_handlers(app)

FRONTEND_DIR = Path(__file__).resolve().parents[2] / "frontend"
if FRONTEND_DIR.exists():
    app.mount("/web", StaticFiles(directory=FRONTEND_DIR, html=True), name="web")


@app.get("/", include_in_schema=False)
def root_redirect() -> RedirectResponse:
    """Redirect root browser visits to the hospital SSO login portal."""
    return RedirectResponse(url="/web/login.html")


@app.get("/health", tags=["Health"])
def health_check() -> dict[str, str]:
    """Public health check endpoint for startup probes."""
    return {"status": "ok", "message": "Anthracycline Dose Monitor API is running."}


app.include_router(auth.router, prefix=API_V1_PREFIX)
app.include_router(drugs.router, prefix=API_V1_PREFIX)
app.include_router(patients.router, prefix=API_V1_PREFIX)
app.include_router(clinical.router, prefix=API_V1_PREFIX)
