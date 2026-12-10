"""API v1 routers grouped by resource domain."""

from anthracycline_monitor.routers import auth, clinical, drugs, patients

__all__ = ["auth", "clinical", "drugs", "patients"]
