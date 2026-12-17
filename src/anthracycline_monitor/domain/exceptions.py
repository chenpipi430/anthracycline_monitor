"""Custom exception hierarchy for clinical dose monitoring."""


class DoseMonitorError(Exception):
    """Base exception for the anthracycline dose monitoring system."""


class InvalidClinicalValueError(DoseMonitorError):
    """Raised when a clinical value is invalid (e.g., <= 0)."""


class MissingBSAError(DoseMonitorError):
    """Raised when a patient has no body surface area (BSA) measurement."""


class DoseLimitExceededError(DoseMonitorError):
    """Raised when a planned dose exceeds the maximum cumulative limit."""


class ResourceNotFoundError(DoseMonitorError):
    """Raised when a requested clinical record cannot be found."""


class DuplicateResourceError(DoseMonitorError):
    """Raised when attempting to insert a duplicate primary key."""


class ClinicalConflictError(DoseMonitorError):
    """Raised when an operation violates a clinical state or workflow rule."""


class AuthenticationError(DoseMonitorError):
    """Raised when login credentials or SSO authorization codes are invalid."""


class AuthorizationError(DoseMonitorError):
    """Raised when an authenticated user lacks the required role permission."""
