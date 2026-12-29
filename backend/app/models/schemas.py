from pydantic import AfterValidator, BaseModel, BeforeValidator, Field, StringConstraints
from typing import Annotated, Optional, List
from datetime import datetime, timezone

from .db_models import InteractionType, Outcome, Sentiment

RequiredText = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]


def _as_utc(value: datetime) -> datetime:
    # SQLite drops the offset. Convert before writing and label naive reads as UTC.
    if value.tzinfo is None:
        return value.replace(tzinfo=timezone.utc)
    try:
        return value.astimezone(timezone.utc)
    except OverflowError as exc:
        raise ValueError("Timestamp is outside the supported UTC range") from exc


UtcTimestamp = Annotated[datetime, AfterValidator(_as_utc)]


# ── Customer ──────────────────────────────────────────────────────────────────

class CustomerCreate(BaseModel):
    name: RequiredText
    industry: Optional[str] = None
    website: Optional[str] = None


class CustomerRead(BaseModel):
    id: int
    name: str
    industry: Optional[str] = None
    website: Optional[str] = None
    created_at: datetime

    model_config = {"from_attributes": True}


# ── Deal ──────────────────────────────────────────────────────────────────────

def _reject_boolean(value):
    # JSON booleans are not numeric inputs, even though bool subclasses int.
    if isinstance(value, bool):
        raise ValueError("Expected a number, received a boolean")
    return value


# Database keys are positive signed 64-bit integers. Keep path strings
# parseable but reject JSON booleans before Pydantic can turn true into 1.
RecordId = Annotated[int, Field(ge=1, le=2**63 - 1), BeforeValidator(_reject_boolean)]
DealValue = Annotated[float, Field(ge=0, allow_inf_nan=False), BeforeValidator(_reject_boolean)]
DealScore = Annotated[int, Field(ge=0, le=100), BeforeValidator(_reject_boolean)]


class DealCreate(BaseModel):
    customer_name: RequiredText
    customer_industry: Optional[str] = None
    title: RequiredText
    value: DealValue = 0.0
    stage: str = "Prospecting"
    deal_score: DealScore = 50
    risk_level: str = "MEDIUM"


class DealUpdate(BaseModel):
    stage: Optional[str] = None
    deal_score: Optional[DealScore] = None
    risk_level: Optional[str] = None


class StakeholderRead(BaseModel):
    id: int
    name: str
    role: str
    concern: Optional[str] = None

    model_config = {"from_attributes": True}


class DealListItem(BaseModel):
    id: int
    title: str
    value: float
    stage: str
    deal_score: int
    risk_level: str
    created_at: datetime
    updated_at: datetime
    customer: CustomerRead

    model_config = {"from_attributes": True}


class DealDetail(BaseModel):
    id: int
    title: str
    value: float
    stage: str
    deal_score: int
    risk_level: str
    created_at: datetime
    updated_at: datetime
    customer: CustomerRead
    stakeholders: List[StakeholderRead]
    interaction_count: int

    model_config = {"from_attributes": True}


# ── Stakeholder ───────────────────────────────────────────────────────────────

class StakeholderCreate(BaseModel):
    deal_id: RecordId
    name: str
    role: str
    concern: Optional[str] = None


# ── Interaction ───────────────────────────────────────────────────────────────

class InteractionFields(BaseModel):
    """Use the same labels for stored interactions and direct agent analysis."""

    model_config = {"use_enum_values": True, "validate_default": True}

    type: InteractionType
    summary: RequiredText
    sentiment: Sentiment = Sentiment.neutral
    strategy: Optional[str] = None
    outcome: Optional[Outcome] = None
    stakeholder_id: Optional[int] = None


class InteractionCreate(InteractionFields):
    deal_id: RecordId
    stakeholder_id: Optional[RecordId] = None
    occurred_at: Optional[UtcTimestamp] = None


class InteractionRead(BaseModel):
    id: int
    deal_id: int
    stakeholder_id: Optional[int] = None
    type: str
    summary: str
    sentiment: str
    strategy: Optional[str] = None
    outcome: Optional[str] = None
    occurred_at: UtcTimestamp
    stakeholder: Optional[StakeholderRead] = None

    model_config = {"from_attributes": True}
