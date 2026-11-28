from typing import Literal
from ..models import Model, OcrLine, OcrPage


class RawMedication(Model):
    type: Literal["medication"]
    line_ids: list[str]
    quote: str
    name: str | None
    strength: str | None
    dose_form: str | None
    schema: str | None
    route: str | None
    med_status_text: str | None
    date_text: str | None = None


class RawDiagnosis(Model):
    type: Literal["diagnosis"]
    line_ids: list[str]
    quote: str
    text: str | None
    certainty_text: str | None
    icd_code_in_document: str | None
    date_text: str | None = None


class Extraction(Model):
    items: list[RawMedication | RawDiagnosis]
    section_headings: list[str]
    document_date_text: str | None = None
    stay_text: str | None = None
