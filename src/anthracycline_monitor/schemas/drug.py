"""Pydantic schemas for anthracycline drug rules."""

from pydantic import BaseModel, ConfigDict, Field


class DrugRuleCreate(BaseModel):
    """Payload for adding a new anthracycline conversion rule."""

    drug_code: str = Field(..., min_length=1, max_length=16, examples=["EPI"])
    drug_name: str = Field(..., min_length=1, examples=["Epirubicin"])
    equiv_factor: float = Field(..., gt=0, examples=[0.67])
    moderate_limit: float = Field(default=250.0, gt=0)
    high_limit: float = Field(default=400.0, gt=0)
    max_limit: float = Field(default=550.0, gt=0)


class DrugRuleResponse(BaseModel):
    """Serialized drug conversion rule."""

    model_config = ConfigDict(from_attributes=True)

    drug_code: str
    drug_name: str
    equiv_factor: float
    moderate_limit: float
    high_limit: float
    max_limit: float
