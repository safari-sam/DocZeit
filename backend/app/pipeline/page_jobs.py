"""Bounded page queue. Generation checks fence every publish after cancellation.

Provider calls already in flight may finish, but cancelled generations cannot publish
OCR, identity feedback or extracted items. Nothing is stored in browser persistence.
"""
import os,time,re
from dataclasses import dataclass,field
from concurrent.futures import ThreadPoolExecutor
from threading import Event
from datetime import datetime,timezone
from .ocr import read_pages
from .extract import extract
from .identity import check_identity,DOB,page_identity_notices
from .masking import Masker
from .postprocess import postprocess
from .grounding import ground
from .second_reader import start,ReaderSettings
from .reader_compare import compare
from .reconcile import context_after,carry_headers,section_for,reconcile
from .document_date import document_date
from .dates import document_metadata
from ..models import SecondReader,ProcessingState
from ..imaging import prepare_displays
from .clients import PipelineError


def concurrency():
    try:return max(1,min(12,int(os.getenv('PAGE_PIPELINE_CONCURRENCY','3'))))
    except ValueError:return 3


def confidence_threshold():
    try:return max(0,min(1,float(os.getenv('PAGE_OCR_CONFIDENCE_THRESHOLD','0.8'))))
    except ValueError:return .8


@dataclass
class Job:
    case_id:str
    page:object
    predecessor:object=None
    cancelled:Event=field(default_factory=Event)
    ocr_ready:Event=field(default_factory=Event)
    context_ready:Event=field(default_factory=Event)
    done:Event=field(default_factory=Event)
    ocr:object=None
    context:dict=field(default_factory=dict)
    incoming:dict=field(default_factory=dict)
    items:list=field(default_factory=list)
    headings:list=field(default_factory=list)
    names:list=field(default_factory=list)
    texts:dict=field(default_factory=dict)
    reader_message:str|None=None
    metrics:dict=field(default_factory=dict)
    failed:bool=False
    future:object=None
    reader:object=None
    document_date_text:str|None=None
    stay_text:str|None=None


class PageQueue:
    def __init__(self,cases,lock):
        self.cases=cases;self.lock=lock;self.jobs={}
        self.executor=ThreadPoolExecutor(max_workers=concurrency(),thread_name_prefix='capture-page')

    def valid(self,job):
        case=self.cases.get(job.case_id)
        return not job.cancelled.is_set() and self.jobs.get((job.case_id,job.page.id)) is job and case is not None and any(p.id==job.page.id for p in case.pages)

    def publish(self,job,**values):
        with self.lock:
            if not self.valid(job):return False
            case=self.cases[job.case_id];page=next(p for p in case.pages if p.id==job.page.id)
            for key,value in values.items():setattr(page,key,value)
            self.refresh_identity_notices(case)
            case.page_metrics={f'Page {p.page_no}':p.upload_to_done_ms for p in case.pages}
            case.version+=1
            return True

    def refresh_identity_notices(self,case):
        # Run under the case lock. Recompute adjacent ready pages regardless of OCR
        # completion order; cancelled/retaken generations cannot contribute.
        for index,page in enumerate(case.pages):
            page.identity_notices=[]
            current=self.jobs.get((case.id,page.id))
            if not current or not self.valid(current) or not current.ocr_ready.is_set() or current.ocr is None:continue
            text='\n'.join(line.text for line in current.ocr.lines)
            previous=None
            if index:
                prior=self.jobs.get((case.id,case.pages[index-1].id))
                if prior and self.valid(prior) and prior.ocr_ready.is_set() and prior.ocr is not None:
                    previous='\n'.join(line.text for line in prior.ocr.lines)
            page.identity_notices=page_identity_notices(text,previous,case.patient.model_dump()) if case.patient else []

    def sync(self,case,folder,settings,patient,force=None,retry_failed=False):
        """Called with case lock. Reuse immutable OCR; invalidate changed dependencies."""
        active={p.id for p in case.pages}
        for key,job in list(self.jobs.items()):
            if key[0]==case.id and key[1] not in active:
                self.cancel(job);del self.jobs[key]
        previous=None
        for page in case.pages:
            key=(case.id,page.id);old=self.jobs.get(key)
            changed=old is None or old.page.page_no!=page.page_no or old.predecessor is not previous or page.id==force or (retry_failed and old.failed)
            if changed:
                cached=old.ocr.model_copy(deep=True) if old and old.ocr is not None else None
                if old:self.cancel(old)
                cached_metrics={'ocr':old.metrics.get('ocr',0)} if cached is not None and old else {}
                job=Job(case.id,page.model_copy(deep=True),previous,ocr=cached,metrics=cached_metrics)
                self.jobs[key]=job
                page.job_status='queued';page.item_count=0;page.job_error=None;page.upload_to_done_ms=None
                page.identity_check=None;page.identity_display=None;page.ocr_confidence=None
                page.identity_notices=[]
                page.needs_retake=False
                job.future=self.executor.submit(self.work,job,folder,settings,dict(patient))
            else:job=old
            previous=job
        case.final_check='outdated';case.items=[]
        case.page_metrics={f'Page {p.page_no}':p.upload_to_done_ms for p in case.pages}

    def cancel(self,job):
        job.page.job_status='outdated'
        job.cancelled.set();job.ocr_ready.set();job.context_ready.set();job.done.set()
        if job.future:job.future.cancel()
        if job.reader:job.reader.cancel()

    def wait(self,event,job):
        while not event.wait(.1):
            if job.cancelled.is_set():return False
        return not job.cancelled.is_set()

    def work(self,job,folder,settings,patient):
        reader=None
        try:
            if not self.publish(job,job_status='reading'):return
            started=time.perf_counter()
            if job.ocr is None:
                prepare_displays([job.page],folder)
                reader=start([job.page],folder)
                job.reader=reader
                job.ocr=read_pages([job.page],folder,settings)[0]
                job.metrics['ocr']=(time.perf_counter()-started)*1000
            else:
                job.ocr.page_no=job.page.page_no
                for line in job.ocr.lines:
                    line.id=re.sub(r'^p\d+-',f'p{job.page.page_no}-',line.id)
                    if line.context_headers:line.table_headers=None;line.context_headers=False
                reader=start([job.page],folder)
                job.reader=reader
                job.metrics.setdefault('ocr',0)
            if job.cancelled.is_set():return
            job.ocr_ready.set()
            began=time.perf_counter()
            state,found,flags,names=check_identity('\n'.join(l.text for l in job.ocr.lines),patient)
            job.names=list(names)
            dob=DOB.search('\n'.join(l.text for l in job.ocr.lines))
            display=', '.join(([names[0][:120]] if names else [])+([f'{dob[1]}.{dob[2]}.{dob[3]}'] if dob else [])) or 'a different patient'
            job.metrics['identity']=(time.perf_counter()-began)*1000
            average=job.ocr.average_confidence
            if average is None:average=sum(l.min_word_confidence for l in job.ocr.lines)/max(1,len(job.ocr.lines))
            if not self.publish(job,identity_check=state,identity_display=display if state=='mismatch' else None,ocr_confidence=average,needs_retake=average<confidence_threshold()):return
            if job.predecessor:
                if not self.wait(job.predecessor.context_ready,job):return
                if job.predecessor.ocr is None or job.predecessor.cancelled.is_set():raise PipelineError('Previous page OCR is unavailable')
                job.incoming=dict(job.predecessor.context)
                job.names=list(dict.fromkeys(job.predecessor.names+job.names))
            carry_headers(job.ocr,job.incoming)
            job.context=context_after(job.ocr,job.incoming)
            job.context_ready.set()  # Released before extraction, so later OCR never waits for the model.
            if not self.publish(job,job_status='extracting'):return
            masker=Masker(patient,job.names)
            began=time.perf_counter();result=extract([job.ocr],masker,settings,context=job.incoming)
            masking=getattr(masker,'masking_ms',0);job.metrics['masking']=masking
            job.metrics['extraction']=max(0,(time.perf_counter()-began)*1000-masking)
            if job.cancelled.is_set():return
            began=time.perf_counter();by_id={l.id:l for l in job.ocr.lines}
            for n,raw in enumerate(result.items,1):
                item=ground(postprocess(raw,[by_id[k] for k in raw.line_ids if k in by_id],n),raw,[job.ocr])
                item.id=f'{job.page.id}-{n}';item.section=section_for(item,job.ocr,job.incoming,raw.line_ids)
                job.items.append(item)
            job.headings=[h for h in result.section_headings if h in '\n'.join(l.text for l in job.ocr.lines)]
            job.document_date_text=getattr(result,'document_date_text',None);job.stay_text=getattr(result,'stay_text',None)
            job.metrics['grounding']=(time.perf_counter()-began)*1000
            if reader:
                job.texts=reader.collect()
                job.metrics['second_reader']=max(0,((reader.finished or time.perf_counter())-reader.started)*1000)
                if not job.texts:job.reader_message=reader.failure_message()
            else:
                job.metrics['second_reader']=0
                if ReaderSettings.from_env().enabled:job.reader_message='Second reader could not start. Check its configuration; review can continue using the source.'
            if job.cancelled.is_set():return
            elapsed=max(0,(datetime.now(timezone.utc)-job.page.uploaded_at).total_seconds()*1000)
            self.publish(job,job_status='done',item_count=len(job.items),upload_to_done_ms=round(elapsed,2))
        except Exception as exc:
            job.failed=True
            message=str(exc) if isinstance(exc,PipelineError) else 'Page processing failed.'
            self.publish(job,job_status='failed',item_count=0,job_error=message+' Retry or retake this page; it will not be skipped.')
        finally:
            if job.cancelled.is_set() and reader:reader.cancel()
            job.ocr_ready.set();job.context_ready.set();job.done.set()

    def finalise(self,case_id,publish):
        began=time.perf_counter()
        with self.lock:
            case=self.cases[case_id];jobs=[self.jobs.get((case_id,p.id)) for p in case.pages]
            patient=case.patient.model_dump()
        if not jobs or any(j is None for j in jobs):raise PipelineError('Upload at least one page before processing.')
        for job in jobs:
            if not self.wait(job.done,job):raise PipelineError('Pages changed. Check the current pages and process again.')
        with self.lock:
            if any(not self.valid(j) for j in jobs):raise PipelineError('Pages changed. Check the current pages and process again.')
            if any(j.failed for j in jobs):
                partial=[j.ocr.model_copy(deep=True) for j in jobs if j.ocr is not None]
                state,found,flags,_=check_identity('\n'.join(l.text for p in partial for l in p.lines),patient)
                publish(ocr_pages=partial,identity_check=state,identity_found_text=found,flags=flags)
                errors=[p.job_error for p in self.cases[case_id].pages if p.job_error]
                raise PipelineError(errors[0] if errors else 'A page needs attention. Retry or retake every failed page before processing.')
        pages=[j.ocr.model_copy(deep=True) for j in jobs]
        publish(processing=ProcessingState(step='checking',message='Reconciling completed pages and rechecking every source.'))
        started=time.perf_counter();items=reconcile([i for j in jobs for i in j.items],pages)
        text='\n'.join(l.text for p in pages for l in p.lines)
        state,found,flags,names=check_identity(text,patient)
        metadata=document_metadata(pages,jobs);flags+=metadata.pop('date_flags')
        texts={k:v for j in jobs for k,v in j.texts.items()}
        findings,checked=compare(items,texts) if texts else ([],[])
        enabled=ReaderSettings.from_env().enabled
        report=SecondReader(status='disabled' if not enabled else 'complete' if len(texts)==len(pages) else 'partial' if texts else 'unavailable',
                            findings=findings,checked_item_ids=checked,completed_at=datetime.now(timezone.utc),
                            message=next((j.reader_message for j in jobs if j.reader_message),None))
        metrics={k:round(sum(j.metrics.get(k,0) for j in jobs),2) for k in ('ocr','identity','masking','extraction','grounding','second_reader')}
        metrics['reconciliation']=round((time.perf_counter()-started)*1000,2)
        metrics['wait_after_process']=round((time.perf_counter()-began)*1000,2)
        metrics['send']=None
        report.duration_ms=metrics['second_reader']
        publish(items=items,ocr_pages=pages,identity_check=state,identity_found_text=found,flags=flags,
                second_reader=report,section_headings=list(dict.fromkeys(h for j in jobs for h in j.headings)),
                **metadata,metrics=metrics,final_check='current',status='review',
                processing=ProcessingState(step='done',message='Document source checks complete. Review every extracted item.'))

    def discard(self,case_id):
        with self.lock:
            for key,job in list(self.jobs.items()):
                if key[0]==case_id:self.cancel(job);del self.jobs[key]
