from datetime import date
import re
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, EmailStr, Field, HttpUrl, field_validator, model_validator

from .ingestion import ALIASES


class Input(BaseModel, str_strip_whitespace=True, extra="forbid"):
    pass


class Registration(Input):
    name: str = Field(min_length=2, max_length=160)
    email: EmailStr
    domain: str | None = Field(default=None, min_length=3, max_length=253)
    website: HttpUrl
    industry: str = Field(min_length=2, max_length=100)
    location: str = Field(min_length=2, max_length=150)
    address: str = Field(min_length=5, max_length=500)
    registration_number: str = Field(default="", max_length=80)
    employees: int = Field(ge=1, le=100_000_000)
    representative: str = Field(min_length=2, max_length=120)
    designation: str = Field(min_length=2, max_length=120)
    contact: str = Field(min_length=5, max_length=40)
    password: str = Field(min_length=12, max_length=128)

    @field_validator("domain")
    @classmethod
    def normalize_domain(cls, value):
        if value is None:
            return None
        try:
            domain = value.rstrip(".").encode("idna").decode("ascii").lower()
        except UnicodeError:
            raise ValueError("Enter a company domain such as example.com.") from None
        labels = domain.split(".")
        label_pattern = r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?"
        if len(domain) > 253 or len(labels) < 2 or labels[-1].isdigit() or not all(
            re.fullmatch(label_pattern, label) for label in labels
        ):
            raise ValueError("Enter a company domain such as example.com.")
        return domain


class Login(BaseModel):
    email: EmailStr
    password: str = Field(min_length=1, max_length=128)


class EmailPayload(Input):
    email: EmailStr


class KeyPayload(Input):
    token: str = Field(min_length=30, max_length=150)


class PasswordPayload(KeyPayload):
    password: str = Field(min_length=12, max_length=128)


class CategoryPayload(Input):
    name: str = Field(min_length=1, max_length=80)


class DatasetPatch(Input):
    name: str = Field(min_length=1, max_length=150)
    description: str = Field(default="", max_length=2000)
    category_id: UUID | None = None


class Options(Input):
    drop_duplicates: bool = False
    day_first: bool | None = None
    sheet: str | None = Field(default=None, max_length=128)


class MappingPayload(Options):
    mappings: dict[str, str | None] = Field(default_factory=dict, max_length=40)

    @field_validator("mappings")
    @classmethod
    def roles_are_supported(cls, values):
        if set(values) - ALIASES.keys() or any(value and len(value) > 128 for value in values.values()):
            raise ValueError("Invalid mapping")
        return values


class RelationshipPayload(Input):
    left_id: UUID
    right_id: UUID
    left_column: str = Field(min_length=1, max_length=128)
    right_column: str = Field(min_length=1, max_length=128)


class Filters(Input):
    start: date | None = None
    end: date | None = None
    category: str | None = Field(default=None, max_length=200)
    segment: str | None = Field(default=None, max_length=200)

    @model_validator(mode="after")
    def validate_dates(self):
        if self.start and self.end and self.start > self.end:
            raise ValueError("Start date must precede or match end date.")
        if any(value and (value.year < 1700 or value.year > 2200) for value in (self.start, self.end)):
            raise ValueError("Reporting dates must be between 1700 and 2200.")
        return self


class ReportPayload(Filters):
    version_id: UUID
    format: Literal["pdf", "xlsx"]


class ChatPayload(Filters):
    version_id: UUID
    question: str = Field(min_length=2, max_length=1200)


class InvitePayload(Input):
    email: EmailStr
    name: str = Field(min_length=2, max_length=120)
    role: Literal["company_admin", "analyst", "viewer"]


class MemberRole(Input):
    role: Literal["company_admin", "analyst", "viewer"]


class PlatformRole(Input):
    enabled: bool


class CompanyReview(Input):
    status: Literal["approved", "rejected", "suspended", "needs_info"]
    note: str = Field(default="", max_length=1500)


class SettingsPayload(Input):
    llm_enabled: bool


class VerificationDocument(Input):
    company_email: EmailStr
    password: str = Field(min_length=1, max_length=128)
