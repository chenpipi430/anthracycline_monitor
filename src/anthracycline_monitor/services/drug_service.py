"""Application service for anthracycline drug conversion rules."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.domain import (
    DuplicateResourceError,
    resolve_risk_thresholds,
)
from anthracycline_monitor.models import DrugRule, UserAccount
from anthracycline_monitor.schemas import DrugRuleCreate
from anthracycline_monitor.services import audit_service


def list_drug_rules(db: Session) -> list[DrugRule]:
    """Return all configured anthracycline drug rules."""
    stmt = select(DrugRule).order_by(DrugRule.drug_code)
    return list(db.scalars(stmt).all())


def create_drug_rule(
    db: Session,
    payload: DrugRuleCreate,
    actor: UserAccount,
) -> DrugRule:
    """Create a new drug conversion rule and record an audit log entry."""
    code = payload.drug_code.strip().upper()
    if db.get(DrugRule, code) is not None:
        raise DuplicateResourceError(f"Drug code '{code}' already exists.")

    resolve_risk_thresholds(
        hospital_policy={
            "moderate_limit": payload.moderate_limit,
            "high_limit": payload.high_limit,
            "max_limit": payload.max_limit,
        }
    )

    rule = DrugRule(
        drug_code=code,
        drug_name=payload.drug_name.strip(),
        equiv_factor=payload.equiv_factor,
        moderate_limit=payload.moderate_limit,
        high_limit=payload.high_limit,
        max_limit=payload.max_limit,
    )
    db.add(rule)
    audit_service.record_audit(
        db,
        actor=actor,
        action="DRUG_CREATED",
        target_type="DRUG",
        target_id=code,
        detail=(
            f"新增藥物換算規則 {rule.drug_name}（係數 {rule.equiv_factor}，"
            f"上限 {rule.max_limit} mg/m²）"
        ),
    )
    db.commit()
    db.refresh(rule)
    return rule
