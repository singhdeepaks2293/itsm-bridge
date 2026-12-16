"""Canonical model. schema_version on every document; raw/extensions preserved, never auto-writable."""
from __future__ import annotations
from datetime import datetime, timezone
from typing import Any, ClassVar, Literal
from pydantic import BaseModel, ConfigDict, Field, field_validator

SCHEMA_VERSION = "1.0"


class RichText(BaseModel):
    format: Literal["plain", "html", "adf", "markdown"] = "plain"
    body: Any = ""  # str, or ADF dict when format=adf

    @classmethod
    def __get_pydantic_core_schema__(cls, source, handler):
        from pydantic_core import core_schema
        return core_schema.no_info_before_validator_function(
            lambda v: {"format": "plain", "body": v} if isinstance(v, str) else v,
            handler(cls))


class PersonRef(BaseModel):
    account_id: str | None = None
    sys_id: str | None = None
    email: str | None = None
    username: str | None = None
    display: str | None = None

    def best_key(self) -> str | None:
        return self.account_id or self.sys_id or self.email or self.username

    def require_key(self) -> str:
        k = self.best_key()
        if not k:
            from .errors import ValidationFailed
            raise ValidationFailed("person reference has no account_id/sys_id/email/username; refusing to guess")
        return k


class Reference(BaseModel):
    value: str
    display: str | None = None


class Group(BaseModel):
    external_id: str | None = None
    name: str | None = None
    display: str | None = None


class Category(BaseModel):
    external_id: str | None = None
    name: str | None = None
    parent: str | None = None


class CIReference(BaseModel):
    external_id: str
    display: str | None = None
    ci_class: str | None = None
    source_system: str | None = None  # e.g. netsot; external id only, no CMDB duplication


class Link(BaseModel):
    link_type: Literal["parent", "child", "duplicates", "duplicate_of", "blocks", "blocked_by",
                       "caused_by", "causes", "related", "problem_incident", "change_incident",
                       "change_problem"] = "related"
    target_urn: str | None = None
    target_external_id: str | None = None
    target_entity: str | None = None
    direction: Literal["outbound", "inbound"] = "outbound"


class JournalEntry(BaseModel):
    external_id: str | None = None
    visibility: Literal["public", "internal"] = "internal"
    author: PersonRef | None = None
    created_at: datetime | None = None
    body: RichText = Field(default_factory=RichText)


class Attachment(BaseModel):
    external_id: str | None = None
    file_name: str
    mime_type: str | None = None
    size_bytes: int | None = None
    sha256: str | None = None
    download_url: str | None = None  # reference only; content streamed, never inlined/rendered

    @field_validator("file_name")
    @classmethod
    def _sanitise(cls, v: str) -> str:
        v = v.replace("\\", "/").split("/")[-1].strip()
        if not v or v in (".", ".."):
            raise ValueError("invalid attachment file_name")
        return v


class SLA(BaseModel):
    name: str | None = None
    target_at: datetime | None = None
    breach_at: datetime | None = None
    breached: bool | None = None
    paused: bool | None = None
    business_time: bool | None = None
    remaining_seconds: int | None = None
    elapsed_seconds: int | None = None


class Source(BaseModel):
    vendor: str | None = None
    product: str | None = None
    instance: str | None = None
    tenant: str | None = None
    adapter_version: str | None = None
    verification_state: str = "docs_synthetic"


class BaseRecord(BaseModel):
    model_config = ConfigDict(extra="allow")
    entity_type: ClassVar[str] = "record"
    schema_version: str = SCHEMA_VERSION
    urn: str | None = None
    external_id: str | None = None
    number: str | None = None
    key: str | None = None  # e.g. Jira issue key, distinct from id
    title: str | None = None
    description: RichText | None = None
    status: str | None = None
    vendor_status: str | None = None
    priority: int | None = Field(default=None, ge=1, le=5)
    impact: int | None = Field(default=None, ge=1, le=5)
    urgency: int | None = Field(default=None, ge=1, le=5)
    category: str | None = None
    subcategory: str | None = None
    requester: PersonRef | None = None
    assignee: PersonRef | None = None
    assignment_group: Group | None = None
    opened_at: datetime | None = None
    updated_at: datetime | None = None
    resolved_at: datetime | None = None
    closed_at: datetime | None = None
    due_at: datetime | None = None
    closure_code: str | None = None
    closure_notes: str | None = None
    hold_reason: str | None = None
    external_ref: str | None = None  # caller correlation/dedupe id
    journal: list[JournalEntry] = Field(default_factory=list)
    attachments: list[Attachment] = Field(default_factory=list)
    links: list[Link] = Field(default_factory=list)
    ci_refs: list[CIReference] = Field(default_factory=list)
    slas: list[SLA] = Field(default_factory=list)
    custom_fields: dict[str, Any] = Field(default_factory=dict)
    extensions: dict[str, Any] = Field(default_factory=dict)
    raw: dict[str, Any] | None = None  # diagnostic only, NEVER replayed as a write
    source: Source = Field(default_factory=Source)

    @field_validator("opened_at", "updated_at", "resolved_at", "closed_at", "due_at", mode="before")
    @classmethod
    def _aware(cls, v):
        if isinstance(v, datetime) and v.tzinfo is None:
            return v.replace(tzinfo=timezone.utc)
        return v

    def writable_projection(self, owned: set[str] | None = None) -> dict[str, Any]:
        d = self.model_dump(mode="json", exclude={"raw", "extensions", "source", "urn", "schema_version"})
        d = {k: v for k, v in d.items() if v not in (None, [], {})}
        if owned is not None:
            d = {k: v for k, v in d.items() if k in owned}
        return d


class Incident(BaseRecord):
    entity_type: ClassVar[str] = "incident"


class Problem(BaseRecord):
    entity_type: ClassVar[str] = "problem"
    workaround: str | None = None
    root_cause: str | None = None


class KnownError(BaseRecord):
    entity_type: ClassVar[str] = "known_error"
    workaround: str | None = None


class Change(BaseRecord):
    entity_type: ClassVar[str] = "change"
    change_type: Literal["normal", "standard", "emergency"] | None = None
    risk: str | None = None
    planned_start: datetime | None = None
    planned_end: datetime | None = None
    implementation_plan: str | None = None
    backout_plan: str | None = None
    test_plan: str | None = None
    approval_state: str | None = None


class Release(BaseRecord):
    entity_type: ClassVar[str] = "release"
    planned_start: datetime | None = None
    planned_end: datetime | None = None


class Task(BaseRecord):
    entity_type: ClassVar[str] = "task"


class ServiceCatalog(BaseRecord):
    entity_type: ClassVar[str] = "service_catalog"


class CatalogItemVariable(BaseModel):
    name: str
    label: str | None = None
    var_type: Literal["text", "select", "checkbox", "date", "reference", "masked"] = "text"
    required: bool = False
    default: Any = None
    options: list[dict[str, Any]] = Field(default_factory=list)  # [{value,label}]


class CatalogItem(BaseRecord):
    entity_type: ClassVar[str] = "catalog_item"
    catalog_id: str | None = None
    variables: list[CatalogItemVariable] = Field(default_factory=list)


class ServiceRequest(BaseRecord):
    entity_type: ClassVar[str] = "service_request"
    catalog_item_id: str | None = None
    variables: dict[str, Any] = Field(default_factory=dict)


class RequestedItem(BaseRecord):
    entity_type: ClassVar[str] = "requested_item"
    request_id: str | None = None
    catalog_item_id: str | None = None
    variables: dict[str, Any] = Field(default_factory=dict)


class FulfillmentTask(BaseRecord):
    entity_type: ClassVar[str] = "fulfillment_task"
    requested_item_id: str | None = None


class Approval(BaseRecord):
    entity_type: ClassVar[str] = "approval"
    subject_urn: str | None = None
    subject_external_id: str | None = None
    subject_entity: str | None = None
    approver: PersonRef | None = None
    approver_group: Group | None = None
    quorum_required: int | None = None
    quorum_received: int | None = None
    stage: str | None = None
    delegated_to: PersonRef | None = None
    decided_at: datetime | None = None
    comments: str | None = None


class KnowledgeArticle(BaseRecord):
    entity_type: ClassVar[str] = "knowledge_article"
    body: RichText | None = None


ENTITY_MODELS: dict[str, type[BaseRecord]] = {
    m.entity_type: m for m in [Incident, Problem, KnownError, Change, Release, Task,
                               ServiceCatalog, CatalogItem, ServiceRequest, RequestedItem,
                               FulfillmentTask, Approval, KnowledgeArticle]
}
# journal/attachment/user/group/category/sla/ci/link are sub-resources, modelled above.


def json_schemas() -> dict[str, Any]:
    out = {name: m.model_json_schema() for name, m in ENTITY_MODELS.items()}
    for m in [JournalEntry, Attachment, PersonRef, Group, Category, SLA, CIReference, Link, CatalogItemVariable]:
        out[m.__name__] = m.model_json_schema()
    return {"schema_version": SCHEMA_VERSION, "entities": out}
