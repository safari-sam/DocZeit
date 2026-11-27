import json
import logging
import shutil
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from threading import RLock
from uuid import uuid4
from threading import Lock, Thread
import time

from fastapi import BackgroundTasks, FastAPI, File, Form, HTTPException, UploadFile, Response, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import ValidationError

from .config import AzureSettings
from .models import CaseCreate, Case, ConfirmAllRequest, ConfirmAllResult, EditHistory, ICDSelection, ItemPatch, Page, PageLabelPatch, PageOrder, ProcessingState, TransferAck
from .pipeline.runner import run as run_pipeline
from .imaging import crop_jpeg, display_path, rasterize_page
from .pipeline.clients import PipelineError
from .terminology import get_icd10gm, search_icd10gm, validate_icd10gm
from .fhir import service as fhir_service
from .demo import seed_all
from .auth import current_user, physician, session_user, actor_context
from . import auth
from fastapi.responses import JSONResponse
from .fhir.settings import get_config
from .fhir.scan_metadata import transfer_identity

app = FastAPI(title="Clinical Capture", version="0.1.0")
logger = logging.getLogger(__name__)
app.add_middleware(CORSMiddleware, allow_origin_regex=r"https?://(localhost|127\.0\.0\.1)(:\d+)?", allow_methods=["*"], allow_headers=["*"])


@app.middleware('http')
async def authenticate_request(request: Request, call_next):
    path=request.url.path
    protected=path.startswith(('/cases','/queue','/dashboard','/patients','/context','/terminology','/workstation'))
    public=path in {'/workstation/login'}
    token=None
    try:
        if protected and not public:
            user,_=session_user(request,touch=request.method not in {'GET','HEAD','OPTIONS'})
            token=actor_context.set(user)
            if path.startswith('/workstation'): physician()
            if path.startswith('/queue'): physician()
            if path.startswith('/cases/'):
                import re
                clinical=(request.method=='PATCH' and '/items/' in path) or any(path.endswith(suffix) for suffix in ('/confirm-all','/identity/confirm','/approve','/send','/transfer','/review/claim','/review/release')) or '/fhir' in path
                if clinical: physician()
        result=await call_next(request)
        if protected or path.startswith('/auth'): result.headers['Cache-Control']='no-store'
        return result
    except HTTPException as exc:
        return JSONResponse({'detail':exc.detail},status_code=exc.status_code,headers={'Cache-Control':'no-store'})
    finally:
        if token is not None: actor_context.reset(token)
cases: dict[str, Case] = {}
uploads: dict[str, Path] = {}
lock = RLock()
transfer_locks: dict[str, Lock] = {}
FIXTURE = Path(__file__).resolve().parents[2] / "fixtures" / "sample_extraction.json"


def now():
    return datetime.now(timezone.utc)


@app.on_event('startup')
def seed_demo_context():
    def seed():
        for attempt in range(150):
            try:
                seed_all(get_config())
                return
            except Exception:
                if attempt == 149:
                    logger.error('FHIR demo seeding failed after 150 attempts. Verify HAPI availability and server configuration.')
                else:
                    time.sleep(2)
    Thread(target=seed, daemon=True).start()


@app.get('/terminology/icd10gm/search')
def icd_search(q: str = ''):
    if len(q) > 500: raise HTTPException(422, 'Search text must be at most 500 characters')
    try: return search_icd10gm(q)
    except Exception: raise HTTPException(503, 'The ICD-10-GM catalogue is not available. Check the installed TXT files.') from None


def get_case(case_id: str):
    if case_id not in cases:
        raise HTTPException(404, "Case not found")
    case=cases[case_id]
    user=current_user()
    own=case.created_by and case.created_by.username==user.username
    if not own and (user.role!='physician' or case.status not in {'awaiting_review','in_review','approved','transferred'}):
        raise HTTPException(403,'This case is not available to your account')
    return case


def audit(case,action,user=None,**details):
    user=user or current_user()
    case.audit_log.append({'action':action,'at':now().isoformat(),'by':user.username,'display_name':user.display_name,'role':user.role,'practitioner_id':user.practitioner_id,**details})


def require_capture(case):
    if not case.created_by or case.created_by.username!=current_user().username: raise HTTPException(403,'Only the creator may capture or process this draft')
    require_status(case,'capturing')


def require_review(case):
    user=physician()
    require_status(case,'review','in_review')
    if case.status=='review':
        if not case.created_by or case.created_by.username!=user.username: raise HTTPException(409,'This draft has not been submitted for physician review')
        case.status='in_review';case.reviewed_by=user
        audit(case,'review_claimed')
    if case.reviewed_by and case.reviewed_by.username!=user.username:
        raise HTTPException(409,f'This case is in review by {case.reviewed_by.display_name}. It is read-only for you.')
    case.reviewed_by=user
    case.review_lock_expires_at=now()+__import__('datetime').timedelta(minutes=2)


def require_status(case: Case, *statuses: str):
    if case.status not in statuses:
        raise HTTPException(409, f"This action is not available while the case is {case.status}. Expected: {', '.join(statuses)}")


@app.get("/context")
def context():
    return current_user()


@app.post("/cases", response_model=Case, status_code=201)
def create_case(body: CaseCreate):
    from .patients import selected_patient
    patient=selected_patient(body.patient_id,body.encounter_id)
    user=current_user()
    with lock:
        timestamp = now()
        case = Case(id=f"CASE-26-{uuid4().hex[:8].upper()}", patient_id=patient.id, encounter_id=patient.encounter_id, patient=patient, practitioner_id=user.practitioner_id, created_by=user, created_at=timestamp, started_at=timestamp)
        audit(case,'created')
        cases[case.id] = case
        return case.model_copy(deep=True)


def case_summary(case):
    return {key:value for key,value in case.model_dump(mode='json').items() if key in {'id','patient','status','created_by','created_at','submitted_by','submitted_at','reviewed_by','review_lock_expires_at','approved_by','approved_at','transfer_ack'}} | {'page_count':len(case.pages),'item_count':len(case.items),'blocked_count':sum(any(f.startswith('block:') for f in i.flags) and i.review_status!='rejected' for i in case.items)+sum(f.startswith('block:') for f in case.flags)}


@app.get('/cases')
def list_cases(view: str='drafts'):
    user=current_user()
    if view not in {'drafts','transfers'}: raise HTTPException(422,'Choose drafts or transfers')
    with lock:
        selected=[c for c in cases.values() if (c.created_by and c.created_by.username==user.username) or (view=='transfers' and c.approved_by and c.approved_by.username==user.username)]
        selected=[c for c in selected if (c.status=='transferred')==(view=='transfers')]
        return [case_summary(c) for c in sorted(selected,key=lambda c:(c.transfer_ack.received_at if view=='transfers' and c.transfer_ack else c.created_at),reverse=True)]


@app.get('/queue')
def queue():
    physician()
    with lock:
        return [case_summary(c) for c in sorted(cases.values(),key=lambda c:c.submitted_at or c.created_at) if c.status in {'awaiting_review','in_review'} and c.submitted_at]


@app.post('/cases/{case_id}/submit', response_model=Case)
def submit(case_id: str):
    with lock:
        case=get_case(case_id)
        if not case.created_by or case.created_by.username!=current_user().username: raise HTTPException(403,'Only the creator may submit this case')
        require_status(case,'review')
        if case.processing is None or case.processing.step!='done': raise HTTPException(409,'Complete document processing before submitting')
        case.status='awaiting_review';case.submitted_by=current_user();case.submitted_at=now()
        audit(case,'submitted');case.version+=1
        return case.model_copy(deep=True)


@app.post('/cases/{case_id}/review/claim', response_model=Case)
def claim_review(case_id: str):
    user=physician()
    with lock:
        case=get_case(case_id)
        require_status(case,'review','awaiting_review','in_review')
        if case.status=='review' and (not case.created_by or case.created_by.username!=user.username): raise HTTPException(409,'This case has not been submitted')
        if case.status=='in_review' and case.reviewed_by and case.reviewed_by.username!=user.username and case.review_lock_expires_at and case.review_lock_expires_at>now():
            raise HTTPException(409,f'This case is in review by {case.reviewed_by.display_name}. You can view it read-only.')
        changed=case.status!='in_review' or not case.reviewed_by or case.reviewed_by.username!=user.username
        case.status='in_review';case.reviewed_by=user;case.review_lock_expires_at=now()+__import__('datetime').timedelta(minutes=2)
        if changed: audit(case,'review_claimed');case.version+=1
        return case.model_copy(deep=True)


@app.post('/cases/{case_id}/review/release', response_model=Case)
def release_review(case_id: str):
    user=physician()
    with lock:
        case=get_case(case_id);require_status(case,'in_review')
        if not case.reviewed_by or case.reviewed_by.username!=user.username: raise HTTPException(409,'Only the reviewing physician may release this case')
        case.status='awaiting_review' if case.submitted_at else 'review';case.reviewed_by=None;case.review_lock_expires_at=None
        audit(case,'review_released');case.version+=1
        return case.model_copy(deep=True)


@app.get("/cases/{case_id}", response_model=Case)
def read_case(case_id: str):
    with lock:
        case=get_case(case_id)
        if case.status=='in_review' and case.reviewed_by and case.reviewed_by.username==current_user().username:
            case.review_lock_expires_at=now()+__import__('datetime').timedelta(minutes=2)
        return case.model_copy(deep=True)


@app.post("/cases/{case_id}/pages", response_model=Case)
def upload_page(case_id: str, file: UploadFile = File(...), label: str | None = Form(None)):
    with lock:
        case = get_case(case_id)
        require_capture(case)
        types = {"image/jpeg": ".jpg", "image/png": ".png", "application/pdf": ".pdf"}
        if file.content_type not in types:
            raise HTTPException(415, "Unsupported file type. Upload a JPEG, PNG or PDF.")
        if label is not None and label not in {"Discharge letter", "Medication list", "Lab report", "Other"}:
            raise HTTPException(422, "Invalid page label")
        suffix = types[file.content_type]
        data = file.file.read(15 * 1024 * 1024 + 1)
        if len(data) > 15 * 1024 * 1024:
            raise HTTPException(413, "Maximum upload size is 15 MB per file.")
        valid = (suffix == ".jpg" and data.startswith(b"\xff\xd8\xff")) or (suffix == ".png" and data.startswith(b"\x89PNG\r\n\x1a\n")) or (suffix == ".pdf" and data.startswith(b"%PDF-"))
        if not valid:
            raise HTTPException(415, "File content does not match its declared JPEG, PNG or PDF type.")
        if case_id not in uploads:
            uploads[case_id] = Path(tempfile.mkdtemp(prefix="clinical-capture-"))
        folder = uploads[case_id]
        filename = f"{uuid4().hex}{suffix}"
        (folder / filename).write_bytes(data)
        case.pages.append(Page(page_no=len(case.pages) + 1, filename=filename, content_type=file.content_type, label=label, uploaded_at=now()))
        audit(case,'page_uploaded')
        case.version += 1
        return case.model_copy(deep=True)


def find_page(case: Case, page_no: int):
    page = next((page for page in case.pages if page.page_no == page_no), None)
    if page is None:
        raise HTTPException(404, "Page not found")
    return page


@app.delete("/cases/{case_id}/pages/{page_no}", response_model=Case)
def delete_page(case_id: str, page_no: int):
    with lock:
        case = get_case(case_id)
        require_capture(case)
        page = find_page(case, page_no)
        (uploads[case_id] / page.filename).unlink()
        if page.content_type == 'application/pdf':
            display_path(page, uploads[case_id]).unlink(missing_ok=True)
        case.pages.remove(page)
        for number, remaining in enumerate(case.pages, 1):
            remaining.page_no = number
        audit(case,'page_deleted')
        case.version += 1
        return case.model_copy(deep=True)


@app.put("/cases/{case_id}/pages/order", response_model=Case)
def order_pages(case_id: str, body: PageOrder):
    with lock:
        case = get_case(case_id)
        require_capture(case)
        if len(body.order) != len(case.pages) or set(body.order) != {p.page_no for p in case.pages}:
            raise HTTPException(422, "Order must contain every current page number exactly once")
        by_number = {p.page_no: p for p in case.pages}
        case.pages = [by_number[number] for number in body.order]
        for number, page in enumerate(case.pages, 1):
            page.page_no = number
        audit(case,'pages_reordered')
        case.version += 1
        return case.model_copy(deep=True)


@app.patch("/cases/{case_id}/pages/{page_no}", response_model=Case)
def label_page(case_id: str, page_no: int, body: PageLabelPatch):
    with lock:
        case = get_case(case_id)
        require_capture(case)
        find_page(case, page_no).label = body.label
        audit(case,'page_labeled')
        case.version += 1
        return case.model_copy(deep=True)


@app.get("/cases/{case_id}/pages/{page_no}/image")
def page_image(case_id: str, page_no: int):
    with lock:
        case = get_case(case_id)
        page = find_page(case, page_no)
        folder = uploads.get(case_id)
        if folder is None or not (folder / page.filename).is_file():
            raise HTTPException(404, "Page file is no longer available")
        try:
            path = rasterize_page(page, folder)
        except PipelineError:
            raise HTTPException(415, 'A display image could not be prepared from this PDF') from None
        return Response(path.read_bytes(), media_type='image/png' if page.content_type == 'application/pdf' else page.content_type,
                        headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


def find_item(case, item_id):
    item = next((item for item in case.items if item.id == item_id), None)
    if item is None:
        raise HTTPException(404, 'Item not found')
    return item


@app.get('/cases/{case_id}/items/{item_id}/crop')
def item_crop(case_id: str, item_id: str):
    with lock:
        case = get_case(case_id)
        item = find_item(case, item_id)
        page = find_page(case, item.source.page)
        folder = uploads.get(case_id)
        if folder is None or not (folder / page.filename).is_file():
            raise HTTPException(404, 'The source image is no longer available')
        try:
            content = crop_jpeg(rasterize_page(page, folder), item.source.bbox)
        except Exception:
            raise HTTPException(422, 'The source preview could not be prepared. Open the full page instead.') from None
        return Response(content, media_type='image/jpeg', headers={'Cache-Control': 'no-store', 'X-Content-Type-Options': 'nosniff'})


def process_background(case_id, pages, folder, settings, patient, actor):
    def publish(**changes):
        with lock:
            case = cases[case_id]
            for key, value in changes.items():
                setattr(case, key, value)
            case.version += 1
            if changes.get('status') in {'review','capturing'}: audit(case,'processing_completed' if changes['status']=='review' else 'processing_failed',actor)
    run_pipeline(pages, folder, patient, settings, publish)


@app.get("/cases/{case_id}/processing", response_model=ProcessingState)
def processing_state(case_id: str):
    with lock:
        state = get_case(case_id).processing
        if state is None:
            raise HTTPException(409, "Processing has not started for this case")
        return state.model_copy(deep=True)


@app.post("/cases/{case_id}/process", response_model=Case)
def process(case_id: str, background_tasks: BackgroundTasks):
    with lock:
        case = get_case(case_id)
        if case.status == 'processing':
            return case.model_copy(deep=True)
        require_capture(case)
        audit(case,'processing_started')
        settings = AzureSettings.from_env()
        if settings.demo_fallback:
            # Explicit offline mode is immediate; the real Azure pipeline runs in the background.
            updated = Case.model_validate({**case.model_dump(), "items": json.loads(FIXTURE.read_text(encoding="utf-8")), "status": "review", "version": case.version + 1,
                                           "flags": ['demo_fallback_used'], 'identity_check': 'not_found', 'identity_confirmed': False,
                                           'identity_confirmed_at': None, 'identity_confirmed_by': None,
                                           "processing": {'step': 'done', 'message': 'Demo fallback data - not extracted from your pages'}})
            cases[case_id] = updated
            for item in updated.items:
                if item.type == 'diagnosis' and item.icd10gm_suggestion:
                    entry = get_icd10gm(item.icd10gm_suggestion.code)
                    if entry and entry['terminal']:
                        item.icd = ICDSelection(code=entry['code'], display=entry['display'], source='suggested', demo_subset=entry['demo_subset'])
            return updated.model_copy(deep=True)
        case.status = 'processing'
        case.items = []
        case.flags = []
        case.ocr_pages = []
        case.identity_check = None
        case.identity_found_text = None
        case.identity_confirmed = False
        case.identity_confirmed_at = None
        case.identity_confirmed_by = None
        case.section_headings = []
        case.processing = ProcessingState(step='reading', message='Reading uploaded pages with Document Intelligence.')
        case.version += 1
        background_tasks.add_task(process_background, case_id, [page.model_copy(deep=True) for page in case.pages], uploads.get(case_id), settings, case.patient.model_dump(), current_user())
        return case.model_copy(deep=True)


def identity_resolved(case):
    return case.identity_check == 'match' or case.identity_confirmed


def update_review_completion(case):
    complete = identity_resolved(case) and not any(flag.startswith('block:') for flag in case.flags) and not any(item.review_status == 'pending' or (item.review_status != 'rejected' and any(flag.startswith('block:') for flag in item.flags)) for item in case.items)
    case.review_completed_at = now() if complete else None


def add_history(before, after):
    at = now()
    for name in type(before).model_fields:
        if name in {'edit_history', 'source', 'confidence', 'grounded', 'id', 'type'}:
            continue
        old_value = before.model_dump(mode='json')[name]
        new_value = after.model_dump(mode='json')[name]
        if old_value != new_value:
            after.edit_history.append(EditHistory(field=name, old_value=old_value, new_value=new_value, at=at, by=current_user().practitioner_id))


def confirm_printed_values(item):
    """Upgrade legacy blanket low-OCR states only after an explicit physician confirmation."""
    from .models import FieldValue
    from .pipeline.grounding import collapsed
    if not item.grounded or 'handwritten' in item.flags or any(f.startswith('block:') for f in item.flags):return
    for name in type(item).model_fields:
        field=getattr(item,name)
        if isinstance(field,FieldValue) and field.state=='unreadable' and 'warn:low_ocr_confidence' in item.flags:
            if field.value is None:field.state='not_stated'
            elif collapsed(field.value) in collapsed(item.source.quote):field.state='stated'


@app.post('/cases/{case_id}/identity/confirm', response_model=Case)
def confirm_identity(case_id: str):
    with lock:
        case = get_case(case_id)
        require_review(case)
        if case.identity_check not in {'not_found', 'mismatch'}:
            raise HTTPException(409, 'Only a missing or mismatched identity can be reviewed manually')
        if not case.identity_confirmed:
            if case.identity_check == 'mismatch':
                case.flags = [f for f in case.flags if f != 'block:identity_mismatch']
                if 'warn:identity_mismatch_reviewed' not in case.flags:
                    case.flags.append('warn:identity_mismatch_reviewed')
            case.identity_confirmed = True
            case.identity_confirmed_at = now()
            case.identity_confirmed_by = current_user().practitioner_id
            update_review_completion(case)
            audit(case,'identity_mismatch_reviewed' if case.identity_check == 'mismatch' else 'identity_confirmed')
            case.version += 1
        return case.model_copy(deep=True)


@app.post('/cases/{case_id}/confirm-all', response_model=ConfirmAllResult)
def confirm_all(case_id: str, body: ConfirmAllRequest):
    with lock:
        case = get_case(case_id)
        require_review(case)
        if not identity_resolved(case):
            raise HTTPException(409, 'Resolve patient identity before confirming items')
        if len(set(body.item_ids)) != len(body.item_ids) or set(body.item_ids) - {item.id for item in case.items}:
            raise HTTPException(422, 'Item IDs must be unique and belong to this case')
        selected, skipped, changed = set(body.item_ids), [], False
        for index, item in enumerate(case.items):
            if item.id not in selected:
                continue
            if item.review_status != 'pending' or any(flag.startswith('block:') for flag in item.flags):
                skipped.append(item.id)
                continue
            updated = item.model_copy(deep=True)
            confirm_printed_values(updated)
            updated.review_status = 'confirmed'
            add_history(item, updated)
            case.items[index] = updated
            changed = True
        if changed:
            update_review_completion(case)
            audit(case,'items_confirmed')
            case.version += 1
        return ConfirmAllResult(items=[item.model_copy(deep=True) for item in case.items], skipped_item_ids=skipped, version=case.version)


@app.patch("/cases/{case_id}/items/{item_id}", response_model=Case)
def patch_item(case_id: str, item_id: str, patch: ItemPatch):
    with lock:
        case = get_case(case_id)
        require_review(case)
        item = find_item(case, item_id)
        fields = patch.fields or {}
        if patch.editor_save and patch.review_status == 'rejected':
            raise HTTPException(422, 'Use either editor Save or Reject, not both')
        editable = {"name", "strength", "dose_form", "schema", "units_per_intake", "route", "med_status"} if item.type == "medication" else {"text", "certainty", "icd10gm_suggestion", "icd"}
        editable.add("flags")
        if fields.keys() - editable:
            raise HTTPException(422, "Only clinical fields and review flags may be edited; source evidence is immutable")
        if 'icd' in fields:
            choice = fields['icd']
            if not isinstance(choice, dict): raise HTTPException(422, 'ICD selection must be an object')
            code = choice.get('code')
            if code is None:
                fields['icd'] = ICDSelection().model_dump()
            else:
                if not isinstance(code, str) or not validate_icd10gm(code): raise HTTPException(422, 'Select a terminal code from the installed ICD-10-GM catalogue, or choose No code')
                entry = get_icd10gm(code)
                source = item.icd.source if code == item.icd.code and choice.get('source') == item.icd.source else 'doctor_selected'
                fields['icd'] = ICDSelection(code=code, display=entry['display'], source=source, demo_subset=entry['demo_subset']).model_dump()
        manual_blocks = {'block:handwritten_needs_manual_review', 'block:quote_not_found', 'block:unresolved', 'block:marker_not_in_quote'}
        if 'icd' in fields: manual_blocks.add('block:invalid_icd_code')
        blocks = {flag for flag in item.flags if flag.startswith('block:')}
        if blocks and patch.review_status != 'rejected' and not patch.editor_save:
            raise HTTPException(409, 'This item requires an explicit editor Save or Reject')
        try:
            updated = type(item).model_validate({**item.model_dump(), **fields})
        except ValidationError:
            raise HTTPException(422, "Invalid clinical field values") from None
        if item.type=='medication' and 'schema' in fields and updated.schema!=item.schema:updated.table_dosage=None
        removed = blocks - set(updated.flags)
        if removed and (not patch.editor_save or removed - manual_blocks):
            raise HTTPException(409, 'Source blocks can only be resolved by an explicit editor Save or by rejecting the item')
        if 'icd10gm_suggestion' in fields and updated.icd10gm_suggestion != getattr(item, 'icd10gm_suggestion', None) and updated.icd10gm_suggestion:
            code = updated.icd10gm_suggestion.code
            source = '\n'.join([item.source.quote] + [line.text for page in case.ocr_pages if page.page_no == item.source.page for line in page.lines])
            if not code.strip() or code not in source:
                raise HTTPException(422, 'Only enter an ICD code that is stated in the source text')
        if 'icd10gm_suggestion' in fields and 'icd' not in fields:
            legacy = updated.icd10gm_suggestion
            if legacy:
                if not validate_icd10gm(legacy.code): raise HTTPException(422, 'The source ICD code is not a terminal code in the installed catalogue')
                entry = get_icd10gm(legacy.code)
                updated.icd = ICDSelection(code=legacy.code, display=entry['display'], source='document', demo_subset=entry['demo_subset'])
            else:
                updated.icd = ICDSelection()
            fields['icd'] = updated.icd.model_dump()
        changed = any(item.model_dump()[name] != updated.model_dump()[name] for name in fields)
        if patch.editor_save:
            updated.review_status = 'edited' if changed else 'confirmed'
            updated.flags = [flag for flag in updated.flags if flag not in manual_blocks]
        else:
            updated.review_status = 'edited' if changed else patch.review_status
        # Reject intentionally retains provenance flags; rejection resolves them for approval.
        if patch.review_status == 'rejected' and not patch.editor_save:
            updated.review_status = 'rejected'
        updated.rejection_reason = patch.reason if updated.review_status == 'rejected' else None
        if updated.review_status in {'confirmed','edited'}:confirm_printed_values(updated)
        add_history(item, updated)
        case.items[case.items.index(item)] = updated
        case.validation = None
        update_review_completion(case)
        audit(case,'item_reviewed')
        case.version += 1
        return case.model_copy(deep=True)


@app.post("/cases/{case_id}/approve", response_model=Case)
def approve(case_id: str):
    with lock:
        case = get_case(case_id)
        require_review(case)
        reasons = [f"{item.id}: review pending" for item in case.items if item.review_status == "pending"]
        reasons += [f"{item.id}: {flag}" for item in case.items if item.review_status != 'rejected' for flag in item.flags if flag.startswith("block:")]
        reasons += [flag for flag in case.flags if flag.startswith('block:')]
        if not identity_resolved(case):
            reasons.append('Patient identity must match or be explicitly confirmed before approval')
        if reasons:
            raise HTTPException(409, {"reasons": reasons})
        case.status = "approved"
        case.approved_at = now()
        case.approved_by = current_user()
        audit(case,'approved')
        case.version += 1
        return case.model_copy(deep=True)


@app.post("/cases/{case_id}/transfer", response_model=TransferAck)
def transfer(case_id: str):
    with lock:
        get_case(case_id)
        operation_lock = transfer_locks.setdefault(case_id, Lock())
    with operation_lock:
        with lock:
            case = get_case(case_id)
            require_status(case, 'approved', 'transferred')
            if case.transfer_ack:
                folder = uploads.get(case_id)
                if folder is not None:
                    try:
                        shutil.rmtree(folder, ignore_errors=False)
                        uploads.pop(case_id, None)
                        case.transfer_audit.append({'cleanup_completed_at': now().isoformat()})
                    except OSError: pass
                return case.transfer_ack.model_copy(deep=True)
            snapshot = case.model_copy(deep=True)
            folder = uploads.get(case_id)
        try:
            bundle = fhir_service.build(snapshot, folder)
            result = fhir_service.send(bundle)
        except HTTPException: raise
        except (PipelineError, ValueError) as exc:
            raise HTTPException(502, str(exc) if isinstance(exc, PipelineError) else 'FHIR export could not be prepared. Check the reviewed data and configured adapter.') from None
        except Exception:
            raise HTTPException(502, 'KIS transfer failed. The case remains approved; retry is safe.') from None
        with lock:
            case = get_case(case_id)
            case.status = 'transferred'
            case.transfer_state = None
            case.transfer_error = None
            audit(case,'transferred',transfer_id=transfer_identity(snapshot.id,get_config()))
            case.version += 1
            server_time = result['server_time']
            case.transfer_ack = TransferAck(transfer_id=transfer_identity(snapshot.id, get_config()), received_at=server_time, server_time=server_time,
                                             created=result['created'], version=case.version, bundle_version=snapshot.version)
            case.validation = None
            fhir_service.retain_export_metadata(case_id, bundle)
            for item in case.items:
                if item.review_status == 'rejected':
                    case.transfer_audit.append({'item_id': item.id, 'type': item.type, 'review_status': 'rejected', 'reason': item.rejection_reason, 'edit_history': [entry.model_dump(mode='json') for entry in item.edit_history]})
            case.items = [item for item in case.items if item.review_status in {'confirmed', 'edited'}]
            case.ocr_pages = []
            case.identity_found_text = None
            case.section_headings = []
            case.pages = []
            fhir_service.forget_source(case_id)
            if folder is not None:
                try:
                    shutil.rmtree(folder)
                    uploads.pop(case_id, None)
                except OSError:
                    # The stored acknowledgment prevents another transaction while cleanup is retried.
                    case.transfer_audit.append({'cleanup_pending': True})
            return case.transfer_ack.model_copy(deep=True)


@app.post('/cases/{case_id}/send', response_model=Case, status_code=202)
def send_in_background(case_id: str):
    from contextvars import copy_context
    with lock:
        case=get_case(case_id)
        physician()
        if case.status == 'transferred' or case.transfer_state == 'sending':
            return case.model_copy(deep=True)
        if case.status != 'approved': approve(case_id)
        case.transfer_state='sending'
        case.transfer_error=None
        case.version+=1
        context=copy_context()
        def work():
            try: transfer(case_id)
            except Exception:
                with lock:
                    case=cases.get(case_id)
                    if case and case.status != 'transferred':
                        case.transfer_state='failed'
                        case.transfer_error='Sending failed. Your reviewed data is kept. Retry sending.'
                        case.version+=1
        Thread(target=lambda:context.run(work),daemon=True).start()
        return case.model_copy(deep=True)


def reviewed_snapshot(case_id):
    with lock:
        case = get_case(case_id)
        require_status(case, 'review', 'in_review', 'approved', 'transferred')
        if case.status in {'review','in_review'}: require_review(case)
        if not identity_resolved(case) or any(flag.startswith('block:') for flag in case.flags) or any(item.review_status == 'pending' or (item.review_status != 'rejected' and any(flag.startswith('block:') for flag in item.flags)) for item in case.items):
            raise HTTPException(409, 'Resolve identity and every pending or blocked item before building FHIR output')
        return case.model_copy(deep=True), uploads.get(case_id)


@app.get('/cases/{case_id}/fhir')
def download_fhir(case_id: str):
    case, folder = reviewed_snapshot(case_id)
    try: bundle = fhir_service.build(case, folder)
    except PipelineError as exc: raise HTTPException(409, str(exc)) from None
    except Exception: raise HTTPException(409, 'The reviewed FHIR export could not be prepared') from None
    return Response(json.dumps(bundle, ensure_ascii=False), media_type='application/fhir+json', headers={'Content-Disposition': f'attachment; filename="{case.id}-v{case.version}.json"', 'Cache-Control': 'no-store'})


@app.post('/cases/{case_id}/fhir/validate')
def validate_fhir(case_id: str):
    case, folder = reviewed_snapshot(case_id)
    try:
        bundle = fhir_service.build(case, folder)
        report = fhir_service.validate(bundle)
    except PipelineError as exc: raise HTTPException(409, str(exc)) from None
    except Exception: raise HTTPException(503, 'FHIR export validation could not be started. Check the adapter configuration.') from None
    with lock:
        current = get_case(case_id)
        if current.version != case.version: raise HTTPException(409, 'The case changed during validation. Check FHIR again.')
        current.validation = report
        audit(current,'fhir_validated')
        current.version += 1
    return report



from .workstation import router as workstation_router
app.include_router(workstation_router)

from .patients import router as patients_router
app.include_router(patients_router)
app.include_router(auth.router)
