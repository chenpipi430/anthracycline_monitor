"""API v1 routers grouped by resource domain."""

from anthracycline_monitor.routers import audit, auth, clinical, drugs, patients

__all__ = ["audit", "auth", "clinical", "drugs", "patients"]
