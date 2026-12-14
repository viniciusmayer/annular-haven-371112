"""Pydantic schemas for Capital portfolio API and NoSQL documents (user-scoped)."""

from __future__ import annotations

import re
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator


ACCOUNT_CATEGORIES = (
    "Imóveis",
    "Previdência",
    "Renda Variável",
    "Renda Fixa & Tesouro",
    "Caixa & Liquidez",
    "Benefícios",
    "Cripto & Moedas",
    "Passivos & Dívidas",
    "Outros",
)


class UserDoc(BaseModel):
    id: str
    email: str
    name: str
    picture: str = ""
    auth_provider: Literal["google", "dev"] = "google"
    birth_year: int = 1984
    currency: str = "BRL"
    is_active: bool = True
    created_at: str
    updated_at: str
    last_login_at: str


class AccountCreate(BaseModel):
    institution: str = Field(..., min_length=1, max_length=100)
    account_type: str = Field("", max_length=100)
    category: str = Field("Outros", max_length=60)
    is_active: bool = True
    is_liability: bool = False
    is_real_estate: bool = False
    is_liquid: bool = False
    currency: str = "BRL"
    notes: str = ""
    display_order: int = 100


class AccountUpdate(BaseModel):
    institution: str | None = Field(None, min_length=1, max_length=100)
    account_type: str | None = Field(None, max_length=100)
    category: str | None = Field(None, max_length=60)
    is_active: bool | None = None
    is_liability: bool | None = None
    is_real_estate: bool | None = None
    is_liquid: bool | None = None
    notes: str | None = None
    display_order: int | None = None


class AccountDoc(BaseModel):
    id: str
    owner_email: str
    institution: str
    account_type: str = ""
    label: str
    category: str = "Outros"
    is_active: bool = True
    is_liability: bool = False
    is_real_estate: bool = False
    is_liquid: bool = False
    currency: str = "BRL"
    notes: str = ""
    display_order: int = 100
    created_at: str
    updated_at: str


class BalanceEntry(BaseModel):
    account_id: str
    value: float
    note: str = ""


class MonthlySnapshotUpsert(BaseModel):
    month: str = Field(..., description="YYYY-MM format")
    reference_date: str | None = None
    entries: dict[str, float] = Field(
        default_factory=dict,
        description="Map of account_id -> balance value in BRL",
    )
    notes: str = ""
    source: str = "manual"

    @field_validator("month")
    @classmethod
    def validate_month(cls, v: str) -> str:
        if not re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", v):
            raise ValueError("Mês deve estar no formato YYYY-MM (ex: 2026-12)")
        return v


class MonthlySnapshotDoc(BaseModel):
    id: str
    owner_email: str
    month: str
    reference_date: str
    entries: dict[str, float] = Field(default_factory=dict)
    total: float = 0.0
    notes: str = ""
    source: str = "manual"
    created_at: str
    updated_at: str
    updated_by: str = ""


class SingleBalancePatch(BaseModel):
    account_id: str
    value: float | None = Field(
        None, description="New balance value; pass null to remove entry from this month"
    )


class YearlyRecordUpsert(BaseModel):
    year: int = Field(..., ge=1990, le=2100)
    capital: float
    assets: float | None = None
    liabilities: float | None = None
    adjustment: float = 0.0
    notes: str = ""


class YearlyRecordDoc(BaseModel):
    id: str
    owner_email: str
    year: int
    capital: float
    assets: float | None = None
    liabilities: float | None = None
    adjustment: float = 0.0
    notes: str = ""
    source: str = "manual"
    created_at: str
    updated_at: str
    updated_by: str = ""


class GoogleAuthRequest(BaseModel):
    credential: str = Field(..., min_length=10)


class DevLoginRequest(BaseModel):
    email: str | None = None
    name: str | None = None


class UserInfo(BaseModel):
    id: str = ""
    email: str
    name: str
    picture: str = ""
    auth_provider: Literal["google", "dev"] = "google"
    birth_year: int = 1984
    is_new_user: bool = False


class AnalyticsRunRecord(BaseModel):
    run_id: str
    owner_email: str
    trigger_event: str
    triggered_by: str
    target_ref: str = ""
    executed_at: str
    duration_ms: float
    months_processed: int
    accounts_processed: int
    yearly_records_processed: int
    status: str = "success"


class ApiStatusResponse(BaseModel):
    ok: bool = True
    message: str = ""
    analytics_run: dict[str, Any] | None = None
