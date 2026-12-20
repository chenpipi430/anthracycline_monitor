"""Anthracycline drug rule endpoints (/api/v1/drugs)."""

from fastapi import APIRouter, Depends

from anthracycline_monitor.core.dependencies import (
    AdminUser,
    DbSession,
    get_current_user,
)
from anthracycline_monitor.schemas import DrugRuleCreate, DrugRuleResponse
from anthracycline_monitor.services import drug_service

router = APIRouter(
    prefix="/drugs",
    tags=["Drug Rules"],
    dependencies=[Depends(get_current_user)],
)


@router.get("", response_model=list[DrugRuleResponse])
def list_drugs(db: DbSession):
    """List all anthracycline conversion rules."""
    return drug_service.list_drug_rules(db)


@router.post("", response_model=DrugRuleResponse, status_code=201)
def create_drug(
    payload: DrugRuleCreate,
    admin_user: AdminUser,
    db: DbSession,
):
    """Create a new drug conversion rule (administrator only)."""
    return drug_service.create_drug_rule(db, payload, actor=admin_user)
