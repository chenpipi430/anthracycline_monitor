"""Application service for anthracycline drug conversion rules."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from anthracycline_monitor.domain import (
    DuplicateResourceError,
    resolve_risk_thresholds,
)
from anthracycline_monitor.models import DrugRule
from anthracycline_monitor.schemas import DrugRuleCreate


def list_drug_rules(db: Session) -> list[DrugRule]:
    """Return all configured anthracycline drug rules."""
    stmt = select(DrugRule).order_by(DrugRule.drug_code)
    return list(db.scalars(stmt).all())


def create_drug_rule(db: Session, payload: DrugRuleCreate) -> DrugRule:
    """Create a new drug conversion rule after validating thresholds."""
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
    db.commit()
    db.refresh(rule)
    return rule
