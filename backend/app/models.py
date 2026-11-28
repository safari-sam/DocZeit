from datetime import date, datetime, timezone
from uuid import UUID, uuid4
from typing import Annotated, Any, Literal
from pydantic import BaseModel, Field, ConfigDict, field_validator,model_validator


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class User(Model):
    username: str
    display_name: str
    role: Literal['mfa','physician','coder']
    practitioner_id: str


class CaseCreate(Model):
    patient_id: str
    encounter_id: str


class PatientCreate(Model):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)
    given_name: str = Field(min_length=1, max_length=120)
    family_name: str = Field(min_length=1, max_length=120)
    birth_date: date
    patient_number: str | None = Field(default=None, max_length=100)
    case_number: str | None = Field(default=None, max_length=100)
    ward: str | None = Field(default=None, max_length=120)
    request_id: UUID = Field(default_factory=uuid4)

    @field_validator('patient_number', 'case_number', 'ward', mode='before')
    @classmethod
    def empty_is_missing(cls, value):
        return None if isinstance(value,str) and not value.strip() else value

    @field_validator('birth_date')
    @classmethod
    def valid_birth_date(cls, value):
        if value > datetime.now(timezone.utc).date(): raise ValueError('Birth date cannot be in the future')
        return value


class SelectedPatient(Model):
    id: str
    encounter_id: str
    patient_number: str
    name: str
    birthDate: str
    case_number: str
    ward: str | None = None


class SourceRef(Model):
    page: int = Field(ge=1)
    quote: str
    bbox: list[float] | None = None


class FieldValue(Model):
    value: str | None
    state: Literal["stated", "not_stated", "unreadable"]


class EditHistory(Model):
    field: str
    old_value: Any
    new_value: Any
    at: datetime
    by: str


class PartialDate(Model):
    year:int=Field(ge=1,le=9999)
    month:int|None=Field(default=None,ge=1,le=12)
    day:int|None=Field(default=None,ge=1,le=31)

    @model_validator(mode='after')
    def valid(self):
        if self.day is not None and self.month is None:raise ValueError('Day requires a month')
        date(self.year,self.month or 1,self.day or 1)  # Validate only; missing precision is never stored as 1.
        return self


class ReviewItem(Model):
    id: str
    source: SourceRef
    confidence: float = Field(ge=0, le=1)
    grounded: bool
    flags: list[str]
    review_status: Literal["pending", "confirmed", "edited", "rejected"] = "pending"
    edit_history: list[EditHistory] = Field(default_factory=list)
    rejection_reason: str | None = None
    sources: list[SourceRef] = Field(default_factory=list)
    section: str | None = None
    date_text:FieldValue=Field(default_factory=lambda:FieldValue(value=None,state='not_stated'))
    parsed_date:PartialDate|None=None
    date_kind:Literal['since','stopped','event']|None=None
    source_line_ids:list[str]=Field(default_factory=list)


class TableDose(Model):
    when: Literal['MORN','NOON','EVE','NIGHT']
    header: str
    value: str


class MedicationItem(ReviewItem):
    type: Literal["medication"] = "medication"
    name: FieldValue
    strength: FieldValue
    dose_form: FieldValue
    schema: FieldValue
    units_per_intake: FieldValue
    route: FieldValue
    med_status: Literal["new", "changed", "stopped", "unchanged", "unknown"]
    table_dosage: list[TableDose] | None = None


class ICDSuggestion(Model):
    code: str
    display: str


class ICDSelection(Model):
    code: str | None = None
    display: str | None = None
    source: Literal['document', 'suggested', 'doctor_selected', 'none'] = 'none'
    catalogue_version: str = '2026'
    demo_subset: bool = False


class DiagnosisItem(ReviewItem):
    type: Literal["diagnosis"] = "diagnosis"
    text: FieldValue
    certainty: Literal["G", "V", "Z", "A"]
    icd10gm_suggestion: ICDSuggestion | None = None
    icd: ICDSelection = Field(default_factory=ICDSelection)


Item = Annotated[MedicationItem | DiagnosisItem, Field(discriminator="type")]


class Page(Model):
    page_no: int
    filename: str
    content_type: Literal["image/jpeg", "image/png", "application/pdf"]
    label: str | None = None
    uploaded_at: datetime
    id: str = Field(default_factory=lambda:uuid4().hex)
    job_status: Literal['queued','reading','extracting','done','failed','outdated'] = 'queued'
    item_count: int = 0
    ocr_confidence: float | None = None
    needs_retake: bool = False
    identity_check: Literal['match','mismatch','not_found'] | None = None
    identity_display: str | None = None
    identity_notices: list[Literal['name_missing','dob_missing','name_differs','dob_differs']] = Field(default_factory=list)
    job_error: str | None = None
    upload_to_done_ms: float | None = None


class PageLabelPatch(Model):
    label: Literal["Discharge letter", "Medication list", "Lab report", "Other"] | None


class PageOrder(Model):
    order: list[int]


class TransferAck(Model):
    transfer_id: str
    received_at: datetime
    version: int
    server_time: datetime | None = None
    created: list[dict[str, str]] = Field(default_factory=list)
    status: Literal['accepted'] = 'accepted'
    bundle_version: int | None = None


class OcrLine(Model):
    id: str
    text: str
    polygon: list[float] = Field(default_factory=list)
    min_word_confidence: float = 0.0
    handwritten: bool = False
    table_headers: list[str] | None = None
    table_cells: list[str] | None = None
    context_headers: bool = False


class OcrPage(Model):
    page_no: int
    width: float
    height: float
    unit: str
    lines: list[OcrLine]
    average_confidence: float | None = None


class ProcessingState(Model):
    step: Literal["reading", "extracting", "checking", "coding", "done", "error"]
    message: str


class ReaderFinding(Model):
    id: str
    page: int
    item_id: str | None = None
    kind: Literal['disagreement','unverified','possible_missed']
    field: str
    first: str | None = None
    second: str | None = None
    quote: str = ''


class SecondReader(Model):
    status: Literal['disabled','checking','complete','partial','unavailable'] = 'disabled'
    findings: list[ReaderFinding] = Field(default_factory=list)
    checked_item_ids: list[str] = Field(default_factory=list)
    message: str | None = None
    completed_at: datetime | None = None
    late: bool = False
    duration_ms: float | None = None


class Case(Model):
    id: str
    patient_id: str
    practitioner_id: str
    created_at: datetime
    pages: list[Page] = Field(default_factory=list)
    items: list[Item] = Field(default_factory=list)
    status: Literal["capturing", "processing", "review", "awaiting_review", "in_review", "approved", "transferred"] = "capturing"
    encounter_id: str | None = None
    patient: SelectedPatient | None = None
    created_by: User | None = None
    submitted_by: User | None = None
    submitted_at: datetime | None = None
    reviewed_by: User | None = None
    review_lock_expires_at: datetime | None = None
    approved_by: User | None = None
    audit_log: list[dict] = Field(default_factory=list)
    version: int = 1
    started_at: datetime
    approved_at: datetime | None = None
    transfer_ack: TransferAck | None = None
    flags: list[str] = Field(default_factory=list)
    identity_check: Literal["match", "mismatch", "not_found"] | None = None
    identity_found_text: str | None = None
    identity_confirmed: bool = False
    identity_confirmed_at: datetime | None = None
    identity_confirmed_by: str | None = None
    ocr_pages: list[OcrPage] = Field(default_factory=list)
    section_headings: list[str] = Field(default_factory=list)
    review_completed_at: datetime | None = None
    validation: dict | None = None
    metrics: dict[str,float | None] = Field(default_factory=lambda:dict.fromkeys(('ocr','identity','masking','extraction','grounding','second_reader','send')))
    intake_id: str | None = None
    delivery_status: Literal['sending','delivered','failed'] | None = None
    delivery_error: str | None = None
    delivery_attempts: int = 0
    second_reader: SecondReader = Field(default_factory=SecondReader)
    document_date: str | None = None
    document_date_text: str | None = None
    stay_text: str | None = None
    transfer_state: Literal['sending','failed'] | None = None
    transfer_error: str | None = None
    transfer_audit: list[dict] = Field(default_factory=list)
    processing: ProcessingState | None = None
    final_check: Literal['outdated','checking','current'] = 'outdated'
    page_metrics: dict[str,float | None] = Field(default_factory=dict)


class ItemPatch(Model):
    review_status: Literal["pending", "confirmed", "edited", "rejected"]
    fields: dict | None = None
    editor_save: bool = False
    source_reviewed: bool = False
    reason: str | None = Field(default=None, max_length=500)


class ConfirmAllRequest(Model):
    item_ids: list[str]
    handwriting_reviewed: bool = False


class ConfirmAllResult(Model):
    items: list[Item]
    skipped_item_ids: list[str]
    version: int
