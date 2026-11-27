from dataclasses import dataclass
from datetime import datetime
from ..models import Item


@dataclass(frozen=True)
class ApprovedCase:
    """Adapter-neutral, reviewed data. Future adapters consume this same model."""
    case_id: str
    version: int
    patient: dict
    practitioner: dict
    items: tuple[Item, ...]
    recorded_at: datetime
    source_pdf: bytes
    page_count: int
    enterer: dict | None = None
    confirmed_codes: dict | None = None


def from_case(case, patient, practitioner, source_pdf):
    return ApprovedCase(case.id, case.version, patient, practitioner,
                        tuple(item.model_copy(deep=True) for item in case.items if item.review_status in {'confirmed', 'edited'}),
                        case.approved_at or case.review_completed_at or case.created_at,
                        source_pdf, len(case.pages), {'id':case.created_by.practitioner_id,'name':case.created_by.display_name} if case.created_by else practitioner)
