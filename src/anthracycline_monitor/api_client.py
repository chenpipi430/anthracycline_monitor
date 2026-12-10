"""HTTP client layer used by the Streamlit UI to communicate with FastAPI."""

from typing import Any

import requests

DEFAULT_BASE_URL = "http://127.0.0.1:8000"
REQUEST_TIMEOUT = 5


class ApiClientError(Exception):
    """Raised when the FastAPI backend returns a non-2xx HTTP status."""

    def __init__(self, status_code: int, detail: str) -> None:
        self.status_code = status_code
        self.detail = detail
        super().__init__(f"HTTP {status_code}: {detail}")


def _handle_response(response: requests.Response) -> Any:
    """Parse JSON on success or raise a structured ApiClientError."""
    if response.status_code == 204:
        return None
    if response.ok:
        return response.json()

    try:
        payload = response.json()
        detail = payload.get("detail", response.text)
        if isinstance(detail, list):
            messages = [
                f"{'.'.join(str(x) for x in item.get('loc', []))}: "
                f"{item.get('msg', '')}"
                for item in detail
                if isinstance(item, dict)
            ]
            detail_str = "; ".join(messages) if messages else str(detail)
        else:
            detail_str = str(detail)
    except ValueError:
        detail_str = response.text

    raise ApiClientError(response.status_code, detail_str)


def _request(
    method: str,
    path: str,
    base_url: str = DEFAULT_BASE_URL,
    params: dict[str, Any] | None = None,
    json_body: dict[str, Any] | None = None,
) -> Any:
    """Send an HTTP request to FastAPI with consistent connection error handling."""
    url = f"{base_url.rstrip('/')}{path}"
    try:
        response = requests.request(
            method=method,
            url=url,
            params=params,
            json=json_body,
            timeout=REQUEST_TIMEOUT,
        )
    except requests.exceptions.RequestException as exc:
        raise RuntimeError(
            "無法連線至 FastAPI Server，請確認已在另一個終端機執行 "
            "`uv run fastapi dev`。"
        ) from exc

    return _handle_response(response)


# ==========================================
# Health, Dashboard & Drug Rules
# ==========================================
def check_health(base_url: str = DEFAULT_BASE_URL) -> dict[str, str]:
    """Check FastAPI server health."""
    return _request("GET", "/", base_url=base_url)


def get_dashboard_summary(
    risk_level: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Fetch cohort-wide risk counts and patient monitoring table."""
    params = {"risk_level": risk_level} if risk_level else None
    return _request("GET", "/dashboard/summary", base_url=base_url, params=params)


def list_drugs(base_url: str = DEFAULT_BASE_URL) -> list[dict[str, Any]]:
    """List all anthracycline drug rules."""
    return _request("GET", "/drugs", base_url=base_url)


def create_drug(
    drug_code: str,
    drug_name: str,
    equiv_factor: float,
    moderate_limit: float = 250.0,
    high_limit: float = 400.0,
    max_limit: float = 550.0,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Register a new anthracycline conversion rule."""
    payload = {
        "drug_code": drug_code.strip().upper(),
        "drug_name": drug_name.strip(),
        "equiv_factor": equiv_factor,
        "moderate_limit": moderate_limit,
        "high_limit": high_limit,
        "max_limit": max_limit,
    }
    return _request("POST", "/drugs", base_url=base_url, json_body=payload)


# ==========================================
# Patients & Body Measurements (BSA)
# ==========================================
def list_patients(
    sex: str | None = None,
    min_age: int | None = None,
    max_age: int | None = None,
    base_url: str = DEFAULT_BASE_URL,
) -> list[dict[str, Any]]:
    """Query patients with optional sex and age filters."""
    params: dict[str, Any] = {}
    if sex:
        params["sex"] = sex
    if min_age is not None:
        params["min_age"] = min_age
    if max_age is not None:
        params["max_age"] = max_age
    return _request("GET", "/patients", base_url=base_url, params=params or None)


def create_patient(
    patient_id: str,
    name: str,
    age: int,
    sex: str,
    custom_moderate_limit: float | None = None,
    custom_high_limit: float | None = None,
    custom_max_limit: float | None = None,
    risk_note: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Create a new patient record."""
    payload = {
        "patient_id": patient_id.strip(),
        "name": name.strip(),
        "age": age,
        "sex": sex,
        "custom_moderate_limit": custom_moderate_limit,
        "custom_high_limit": custom_high_limit,
        "custom_max_limit": custom_max_limit,
        "risk_note": risk_note.strip() if risk_note else None,
    }
    return _request("POST", "/patients", base_url=base_url, json_body=payload)


def update_patient(
    patient_id: str,
    age: int | None = None,
    custom_moderate_limit: float | None = None,
    custom_high_limit: float | None = None,
    custom_max_limit: float | None = None,
    risk_note: str | None = None,
    include_limits: bool = False,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Update a patient's age and optionally personalized risk limits."""
    payload: dict[str, Any] = {}
    if age is not None:
        payload["age"] = age
    if include_limits:
        payload["custom_moderate_limit"] = custom_moderate_limit
        payload["custom_high_limit"] = custom_high_limit
        payload["custom_max_limit"] = custom_max_limit
        payload["risk_note"] = risk_note.strip() if risk_note else None
    return _request(
        "PUT",
        f"/patients/{patient_id.strip()}",
        base_url=base_url,
        json_body=payload,
    )


def delete_patient(patient_id: str, base_url: str = DEFAULT_BASE_URL) -> None:
    """Cascade-delete a patient along with measurements and administrations."""
    _request("DELETE", f"/patients/{patient_id.strip()}", base_url=base_url)


def list_measurements(
    patient_id: str,
    base_url: str = DEFAULT_BASE_URL,
) -> list[dict[str, Any]]:
    """List body measurements for a patient."""
    return _request(
        "GET",
        f"/patients/{patient_id.strip()}/measurements",
        base_url=base_url,
    )


def create_measurement(
    patient_id: str,
    measured_date: str,
    height_cm: float,
    weight_kg: float,
    formula: str = "Mosteller",
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Record a body measurement and compute BSA on the backend."""
    payload = {
        "measured_date": measured_date,
        "height_cm": height_cm,
        "weight_kg": weight_kg,
        "formula": formula,
    }
    return _request(
        "POST",
        f"/patients/{patient_id.strip()}/measurements",
        base_url=base_url,
        json_body=payload,
    )


# ==========================================
# Clinical Summary, Simulation & Administration
# ==========================================
def get_patient_summary(
    patient_id: str,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Fetch full clinical summary, risk assessment, and timeline."""
    return _request(
        "GET",
        f"/patients/{patient_id.strip()}/summary",
        base_url=base_url,
    )


def simulate_dose(
    patient_id: str,
    drug_code: str,
    dose_mg: float,
    planned_date: str | None = None,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Run a non-destructive pre-order cumulative dose simulation."""
    payload: dict[str, Any] = {
        "drug_code": drug_code.strip().upper(),
        "dose_mg": dose_mg,
    }
    if planned_date:
        payload["planned_date"] = planned_date
    return _request(
        "POST",
        f"/patients/{patient_id.strip()}/simulate",
        base_url=base_url,
        json_body=payload,
    )


def create_administration(
    patient_id: str,
    drug_code: str,
    admin_date: str,
    dose_mg: float,
    force_override: bool = False,
    base_url: str = DEFAULT_BASE_URL,
) -> dict[str, Any]:
    """Commit an administration record to the database."""
    payload = {
        "drug_code": drug_code.strip().upper(),
        "admin_date": admin_date,
        "dose_mg": dose_mg,
        "force_override": force_override,
    }
    return _request(
        "POST",
        f"/patients/{patient_id.strip()}/administrations",
        base_url=base_url,
        json_body=payload,
    )
