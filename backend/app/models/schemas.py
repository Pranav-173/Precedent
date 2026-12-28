from pydantic import AfterValidator, BaseModel, Field, StringConstraints
from typing import Annotated, Optional, List
from datetime import datetime, timezone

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

class DealCreate(BaseModel):
    customer_name: RequiredText
    customer_industry: Optional[str] = None
    title: RequiredText
    value: float = Field(default=0.0, ge=0, allow_inf_nan=False)
    stage: str = "Prospecting"
    deal_score: int = Field(default=50, ge=0, le=100)
    risk_level: str = "MEDIUM"


class DealUpdate(BaseModel):
    stage: Optional[str] = None
    deal_score: Optional[int] = Field(default=None, ge=0, le=100)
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
    deal_id: int
    name: str
    role: str
    concern: Optional[str] = None


# ── Interaction ───────────────────────────────────────────────────────────────

class InteractionCreate(BaseModel):
    deal_id: int
    stakeholder_id: Optional[int] = None
    type: str  # call / meeting / email / note
    summary: RequiredText
    sentiment: str = "neutral"  # positive / neutral / negative
    strategy: Optional[str] = None
    outcome: Optional[str] = None  # worked / failed / neutral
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
