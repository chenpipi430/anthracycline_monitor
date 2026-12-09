"""FastAPI application entry point."""

from fastapi import FastAPI

from anthracycline_monitor import models  # noqa: F401
from anthracycline_monitor.database import Base, engine
from anthracycline_monitor.routers import monitor

Base.metadata.create_all(bind=engine)

app = FastAPI(
    title="Anthracycline Cumulative Dose Monitor API",
    description=(
        "Clinical decision support API for tracking lifetime anthracycline "
        "cumulative exposure and cardiotoxicity risk."
    ),
    version="1.0.0",
)


@app.get("/")
def health_check() -> dict[str, str]:
    """Verify that the API server is running."""
    return {"message": "Anthracycline Dose Monitor API is running"}


app.include_router(monitor.router)
