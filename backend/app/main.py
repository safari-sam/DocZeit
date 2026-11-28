import json
import os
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
from .models import CaseCreate, Case, ConfirmAllRequest, ConfirmAllResult, EditHistory, ICDSelection, ItemPatch, Page, PageLabelPatch, PageOrder, ProcessingState, TransferAck, SecondReader
from .imaging import crop_jpeg, display_path, rasterize_page,render_lock
from .pipeline.handwriting import handwritten, unclear, acknowledge
from .pipeline.clients import PipelineError
from .terminology import get_icd10gm, search_icd10gm, validate_icd10gm
from .fhir import service as fhir_service
from .demo import seed_all
from .auth import current_user, physician, session_user, actor_context
from . import auth, outbox
from . import intake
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
            if path.startswith('/workstation/intake'):
                from .kis_coding import require_coder
                require_coder(user)
            elif path.startswith('/workstation/documents/') and user.role!='physician':
                from .kis_coding import require_coder
                require_coder(user)
            elif path.startswith('/workstation'): physician()
            if path.startswith('/queue'): physician()
            if path.startswith('/cases/'):
                import re
                clinical=(request.method=='PATCH' and '/items/' in path) or any(path.endswith(suffix) for suffix in ('/confirm-all','/identity/confirm','/approve','/send','/submit-intake','/transfer','/review/claim','/review/release')) or '/fhir' in path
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
from .pipeline.page_jobs import PageQueue
page_queue=PageQueue(cases,lock)


def queue_pages(case,force=None,retry_failed=False):
    settings=AzureSettings.from_env()
    if not settings.demo_fallback:
        page_queue.sync(case,uploads.get(case.id),settings,case.patient.model_dump(),force,retry_failed)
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
    for restored,folder in outbox.recover():
        cases[restored.id]=restored
        if restored.second_reader.status=='checking':
            restored.second_reader=SecondReader(status='unavailable',late=restored.delivery_status=='delivered',message='Second check did not finish before restart. The reviewed intake is preserved.')
            outbox.save(restored,folder)
        if folder:uploads[restored.id]=folder
        if restored.delivery_status=='delivered' and folder:
            try:
                if folder.exists():shutil.rmtree(folder)
                uploads.pop(restored.id,None)
                restored.pages=[];restored.ocr_pages=[];restored.identity_found_text=None;restored.section_headings=[]
                restored.items=[i for i in restored.items if i.review_status in {'confirmed','edited'}]
                outbox.save(restored,None)
            except OSError:pass
        if restored.delivery_status=='sending':
            Thread(target=deliver_intake,args=(restored.id,),daemon=True).start()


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
    return {key:value for key,value in case.model_dump(mode='json').items() if key in {'id','patient','status','created_by','created_at','submitted_by','submitted_at','reviewed_by','review_lock_expires_at','approved_by','approved_at','transfer_ack','intake_id','delivery_status','delivery_error','delivery_attempts'}} | {'page_count':len(case.pages),'item_count':len(case.items),'blocked_count':sum(any(f.startswith('block:') for f in i.flags) and i.review_status!='rejected' for i in case.items)+sum(f.startswith('block:') for f in case.flags)}


@app.get('/cases')
def list_cases(view: str='drafts'):
    user=current_user()
    if view not in {'drafts','transfers'}: raise HTTPException(422,'Choose drafts or transfers')
    with lock:
        selected=[c for c in cases.values() if (c.created_by and c.created_by.username==user.username) or (view=='transfers' and c.approved_by and c.approved_by.username==user.username)]
        selected=[c for c in selected if (c.intake_id is not None or c.status=='transferred')==(view=='transfers')]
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
            storage=os.getenv('CAPTURE_STORAGE_ROOT')
            if storage:Path(storage).mkdir(parents=True,exist_ok=True)
            uploads[case_id] = Path(tempfile.mkdtemp(prefix="clinical-capture-",dir=storage))
        folder = uploads[case_id]
        filename = f"{uuid4().hex}{suffix}"
        (folder / filename).write_bytes(data)
        case.pages.append(Page(page_no=len(case.pages) + 1, filename=filename, content_type=file.content_type, label=label, uploaded_at=now()))
        if file.content_type=='application/pdf' and not AzureSettings.from_env().demo_fallback:
            from .pipeline.documents import expand_pdfs
            try:
                expanded,obsolete=expand_pdfs([case.pages[-1]],folder)
                case.pages[-1:]=expanded
                for number,page in enumerate(case.pages,1):page.page_no=number
                for path in obsolete:path.unlink(missing_ok=True)
            except PipelineError:
                case.pages.pop();(folder/filename).unlink(missing_ok=True)
                raise HTTPException(415,'The PDF could not be split into readable pages. Upload an unlocked, valid PDF.') from None
        queue_pages(case)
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
        with render_lock:
            (uploads[case_id] / page.filename).unlink()
            if page.content_type == 'application/pdf':
                display_path(page, uploads[case_id]).unlink(missing_ok=True)
        case.pages.remove(page)
        for number, remaining in enumerate(case.pages, 1):
            remaining.page_no = number
        queue_pages(case)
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
        queue_pages(case)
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


@app.post('/cases/{case_id}/pages/{page_no}/retry',response_model=Case)
def retry_page_job(case_id:str,page_no:int):
    with lock:
        case=get_case(case_id);require_capture(case)
        page=find_page(case,page_no)
        queue_pages(case,force=page.id)
        case.version+=1
        audit(case,'page_processing_retried')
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


def process_background(case_id, actor):
    def publish(**changes):
        with lock:
            case = cases.get(case_id)
            if case is None or case.status!='processing':return
            for key, value in changes.items():
                setattr(case, key, value)
            case.version += 1
            if changes.get('status') in {'review','capturing'}: audit(case,'processing_completed' if changes['status']=='review' else 'processing_failed',actor)
    try:page_queue.finalise(case_id,publish)
    except PipelineError as exc:
        publish(status='capturing',final_check='outdated',processing=ProcessingState(step='error',message=str(exc)))
    except Exception:
        publish(status='capturing',final_check='outdated',processing=ProcessingState(step='error',message='Document checks failed. Your pages are kept; retry processing.'))


def apply_reader_report(case_id,report,actor):
    with lock:
        case=cases.get(case_id)
        if case is None or case.status=='capturing':return
        if case.status=='transferred':
            case.second_reader=SecondReader(status='unavailable',late=True,message='Second check did not finish before transfer. No additional review was applied.',completed_at=now())
            case.metrics['second_reader']=report.duration_ms
            case.version+=1
            outbox.save(case,uploads.get(case_id))
            return
        report.late=case.status=='approved'
        case.second_reader=report
        case.metrics['second_reader']=report.duration_ms
        affected={f.item_id for f in report.findings if f.item_id}
        if not report.late:
            for item in case.items:
                if item.id in affected and item.review_status in {'confirmed','edited'}:
                    previous=item.review_status
                    item.review_status='pending'
                    item.edit_history.append(EditHistory(field='review_status',old_value=previous,new_value='pending',at=now(),by='system:second_reader'))
            update_review_completion(case)
        audit(case,'second_reader_completed',actor,status=report.status,finding_count=len(report.findings),late=report.late)
        case.version+=1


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
            return updated.model_copy(deep=True)
        queue_pages(case,retry_failed=bool(case.processing and case.processing.step=='error'))
        if not case.pages:raise HTTPException(409,'Add at least one page before processing.')
        case.final_check='checking'
        case.second_reader = SecondReader()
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
        case.processing = ProcessingState(step='reading', message='Waiting for unfinished page jobs, then checking the document.')
        case.version += 1
        background_tasks.add_task(process_background, case_id, current_user())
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
    from .pipeline.dates import refresh_date
    refresh_date(item)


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
            if item.review_status != 'pending' or any(flag.startswith('block:') for flag in item.flags) or (handwritten(item) and (not body.handwriting_reviewed or unclear(item))):
                skipped.append(item.id)
                continue
            updated = item.model_copy(deep=True)
            confirm_printed_values(updated)
            if handwritten(item):acknowledge(updated)
            updated.review_status = 'confirmed'
            add_history(item, updated)
            case.items[index] = updated
            changed = True
        if changed:
            update_review_completion(case)
            audit(case,'handwritten_items_confirmed' if body.handwriting_reviewed else 'items_confirmed',item_ids=[i.id for i in case.items if i.id in selected and i.id not in skipped])
            case.version += 1
        return ConfirmAllResult(items=[item.model_copy(deep=True) for item in case.items], skipped_item_ids=skipped, version=case.version)


@app.patch("/cases/{case_id}/items/{item_id}", response_model=Case)
def patch_item(case_id: str, item_id: str, patch: ItemPatch):
    with lock:
        case = get_case(case_id)
        require_review(case)
        item = find_item(case, item_id)
        if patch.source_reviewed and (patch.review_status!='confirmed' or patch.fields or patch.editor_save):
            raise HTTPException(422,'Source acknowledgment confirms the existing item without changing its fields')
        if patch.source_reviewed and not identity_resolved(case):
            raise HTTPException(409,'Resolve patient identity before confirming items')
        if handwritten(item) and patch.review_status in {'confirmed','edited'} and not patch.editor_save and not patch.source_reviewed:
            raise HTTPException(409,'Handwritten items require explicit source acknowledgment or editor Save')
        fields = patch.fields or {}
        if patch.editor_save and patch.review_status == 'rejected':
            raise HTTPException(422, 'Use either editor Save or Reject, not both')
        editable = {"name", "strength", "dose_form", "schema", "units_per_intake", "route", "med_status"} if item.type == "medication" else {"text", "certainty", "icd10gm_suggestion", "icd"}
        editable.update({'flags','date_text'})
        if fields.keys() - editable:
            raise HTTPException(422, "Only clinical fields and review flags may be edited; source evidence is immutable")
        if 'icd' in fields:
            choice=fields['icd']
            if not isinstance(choice,dict):raise HTTPException(422,'Invalid document code')
            code=choice.get('code')
            if code is not None and (not isinstance(code,str) or code not in item.source.quote):
                raise HTTPException(422,'Capture only copies codes stated in the source. Coding happens in KIS.')
            fields['icd']=ICDSelection(code=code,display=item.text.value if code else None,source='document' if code else 'none').model_dump()
        manual_blocks = {'block:handwritten_needs_manual_review', 'block:handwritten_unclear', 'block:quote_not_found', 'block:unresolved', 'block:marker_not_in_quote'}
        if 'icd' in fields: manual_blocks.add('block:invalid_icd_code')
        blocks = {flag for flag in item.flags if flag.startswith('block:')}
        if blocks and patch.review_status != 'rejected' and not patch.editor_save and not patch.source_reviewed:
            raise HTTPException(409, 'This item requires an explicit editor Save or Reject')
        try:
            updated = type(item).model_validate({**item.model_dump(), **fields})
        except ValidationError:
            raise HTTPException(422, "Invalid clinical field values") from None
        from .pipeline.dates import ground_date
        ground_date(updated,case.ocr_pages,reset_warning='date_text' in fields)
        if item.type=='medication' and 'schema' in fields and updated.schema!=item.schema:updated.table_dosage=None
        if handwritten(item) and 'handwritten' not in updated.flags:
            raise HTTPException(409,'The handwriting detection flag is source evidence and cannot be removed')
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
                updated.icd=ICDSelection(code=legacy.code,display=legacy.display,source='document')
            else:updated.icd=ICDSelection()
            fields['icd'] = updated.icd.model_dump()
        changed = any(item.model_dump()[name] != updated.model_dump()[name] for name in fields)
        if patch.editor_save:
            if handwritten(item):acknowledge(updated)
            updated.review_status = 'edited' if changed else 'confirmed'
            updated.flags = [flag for flag in updated.flags if flag not in manual_blocks]
        else:
            updated.review_status = 'edited' if changed else patch.review_status
        if patch.source_reviewed:
            # Human acknowledgment does not claim successful machine grounding.
            # Preserve each original concern as a warning and in the audit history.
            if handwritten(item):acknowledge(updated)
            updated.flags=[flag for flag in updated.flags if not flag.startswith('block:')]
            updated.flags=list(dict.fromkeys(updated.flags+['warn:source_reviewed:'+flag[6:] for flag in item.flags if flag.startswith('block:')]+['warn:source_reviewed']))
        # Reject intentionally retains provenance flags; rejection resolves them for approval.
        if patch.review_status == 'rejected' and not patch.editor_save:
            updated.review_status = 'rejected'
        updated.rejection_reason = patch.reason if updated.review_status == 'rejected' else None
        if updated.review_status in {'confirmed','edited'}:confirm_printed_values(updated)
        add_history(item, updated)
        case.items[case.items.index(item)] = updated
        case.validation = None
        update_review_completion(case)
        audit(case,'item_source_acknowledged' if patch.source_reviewed else 'item_reviewed',item_id=item.id)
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


def deliver_intake(case_id):
    started=time.perf_counter()
    with lock:
        current=cases.get(case_id)
        if not current:return
        snapshot=current.model_copy(deep=True);folder=uploads.get(case_id)
    try:
        from .fhir.documents import assemble_pdf
        from .fhir.client import post_transaction
        payload=intake.payload_from_case(snapshot)
        transaction=intake.build_transaction(payload,assemble_pdf(snapshot.pages,folder),get_config())
        result=None
        for attempt in range(3):
            with lock:
                current=cases.get(case_id)
                if current is None:return
                current.delivery_attempts=attempt+1
                outbox.save(current,folder)
            try:
                result=post_transaction(transaction,get_config());break
            except Exception:
                if attempt==2:raise
                time.sleep(float(os.getenv('INTAKE_RETRY_BACKOFF_SECONDS','0.5'))*(2**attempt))
        with lock:
            current=cases.get(case_id)
            if current is None:return
            current.delivery_error=None
            current.transfer_state=None;current.transfer_error=None
            current.metrics['send']=round((time.perf_counter()-started)*1000,2)
            current.version+=1
            current.transfer_ack=TransferAck(transfer_id=payload.intake_id,received_at=result['server_time'],server_time=result['server_time'],created=result['created'],version=current.version,bundle_version=snapshot.version)
            audit(current,'intake_delivered',snapshot.approved_by,intake_id=payload.intake_id)
            current.transfer_audit.extend({'item_id':i.id,'type':i.type,'review_status':i.review_status,'reason':i.rejection_reason,'edit_history':[h.model_dump(mode='json') for h in i.edit_history]} for i in current.items if i.review_status=='rejected')
            receipt=current.model_copy(deep=True)
            receipt.delivery_status='delivered';receipt.status='transferred'
            outbox.save(receipt,folder)  # Persist HAPI acknowledgment before deleting the source.
            current.items=[i for i in current.items if i.review_status in {'confirmed','edited'}]
            page_queue.discard(case_id)
            current.pages=[];current.ocr_pages=[];current.identity_found_text=None;current.section_headings=[]
            fhir_service.forget_source(case_id)
            if folder and folder.exists():
                try:shutil.rmtree(folder);uploads.pop(case_id,None)
                except OSError:current.transfer_audit.append({'cleanup_pending':True})
            current.delivery_status='delivered';current.status='transferred'
            outbox.save(current,uploads.get(case_id))
    except Exception:
        with lock:
            current=cases.get(case_id)
            if current:
                if current.transfer_ack and not current.pages:
                    current.delivery_status='delivered';current.status='transferred';current.transfer_state=None
                    current.transfer_audit.append({'receipt_cleanup_pending':True})
                    return
                current.delivery_status='failed';current.transfer_state='failed'
                current.delivery_error='Intake delivery failed after retrying. Your reviewed pages are kept. Retry sending.'
                current.transfer_error=current.delivery_error
                current.metrics['send']=round((time.perf_counter()-started)*1000,2)
                current.version+=1
                outbox.save(current,uploads.get(case_id))


@app.post('/cases/{case_id}/submit-intake',status_code=202)
def submit_intake(case_id:str):
    began=time.perf_counter()
    with lock:
        case=get_case(case_id);physician()
        if case.intake_id and case.delivery_status in {'sending','delivered'}:
            return {'intake_id':case.intake_id,'delivery_status':case.delivery_status}
        if case.status!='approved':approve(case_id)
        if not identity_resolved(case) or any(f.startswith('block:') for f in case.flags) or any(i.review_status=='pending' or (i.review_status!='rejected' and any(f.startswith('block:') for f in i.flags)) for i in case.items):
            raise HTTPException(409,'Resolve identity and every pending or blocked item before sending intake')
        intake.payload_from_case(case)  # Pydantic-only pre-send check; no I/O or PDF/FHIR building.
        if not case.pages or not uploads.get(case_id):raise HTTPException(409,'At least one original page is required for intake delivery')
        case.intake_id=intake.identity(case.id);case.delivery_status='sending';case.delivery_error=None
        case.transfer_state='sending';case.transfer_error=None;case.delivery_attempts=0;case.version+=1
        case.metrics['submit_intake']=round((time.perf_counter()-began)*1000,2)
        audit(case,'intake_queued',intake_id=case.intake_id)
        try:outbox.save(case,uploads.get(case_id))
        except OSError:
            case.delivery_status='failed';case.transfer_state='failed';case.delivery_error='The intake could not be queued durably. Retry sending.'
            raise HTTPException(503,case.delivery_error) from None
        case.metrics['submit_intake']=round((time.perf_counter()-began)*1000,2)
        Thread(target=deliver_intake,args=(case_id,),daemon=True).start()
        return {'intake_id':case.intake_id,'delivery_status':'sending'}


@app.post('/cases/{case_id}/send',response_model=Case,status_code=202)
def send_in_background(case_id:str):
    submit_intake(case_id)
    with lock:return get_case(case_id).model_copy(deep=True)


@app.post('/cases/{case_id}/transfer',status_code=202)
def transfer(case_id:str):
    return submit_intake(case_id)


@app.get('/cases/{case_id}/metrics')
def case_metrics(case_id:str):
    with lock:
        case=get_case(case_id)
        return {'case_id':case.id,'units':'milliseconds','steps':case.metrics.copy(),'pages':case.page_metrics.copy()}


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
    get_case(case_id)
    raise HTTPException(409,'ISiK output is prepared in the KIS coding worklist after intake delivery.')

@app.post('/cases/{case_id}/fhir/validate')
def validate_fhir(case_id:str):
    get_case(case_id)
    raise HTTPException(409,'Compatibility validation runs in the KIS coding worklist.')



from .workstation import router as workstation_router
app.include_router(workstation_router)

from .patients import router as patients_router
app.include_router(patients_router)
app.include_router(auth.router)
