from datetime import datetime,timezone
from threading import RLock,Event,Lock
from types import SimpleNamespace as NS
import time
import pytest
from app.models import Case,Page,SelectedPatient,OcrPage,OcrLine,FieldValue,MedicationItem,SourceRef
from app.pipeline import page_jobs as module
from app.pipeline.page_jobs import PageQueue
from app.pipeline.contracts import RawMedication
from app.pipeline.reconcile import reconcile


def line(number,text,**kwargs):
    return OcrLine(id=f'p{number}-l1',text=text,polygon=[0,0,1,0,1,1,0,1],min_word_confidence=.99,**kwargs)


def ocr(number,text='Ramipril 5 mg 1-0-0',heading=None):
    lines=[line(number,heading)] if heading else []
    row=line(number,text);row.id=f'p{number}-l{len(lines)+1}';lines.append(row)
    return OcrPage(page_no=number,width=1,height=1,unit='inch',lines=lines,average_confidence=.99)


def raw(page):
    row=page.lines[-1]
    return RawMedication(type='medication',line_ids=[row.id],quote=row.text,name=row.text.split()[0],strength='5 mg',schema='1-0-0',dose_form=None,route=None,med_status_text=None)


@pytest.fixture
def setup(monkeypatch,tmp_path):
    monkeypatch.setenv('PAGE_PIPELINE_CONCURRENCY','3');monkeypatch.setenv('SECOND_READER_ENABLED','false')
    monkeypatch.setattr(module,'prepare_displays',lambda *args:None)
    monkeypatch.setattr(module,'start',lambda *args:None)
    monkeypatch.setattr(module,'read_pages',lambda pages,*args:[ocr(pages[0].page_no)])
    monkeypatch.setattr(module,'extract',lambda pages,*args,**kwargs:NS(items=[raw(pages[0])],section_headings=[]))
    patient=SelectedPatient(id='test',encounter_id='enc',patient_number='test',name='Erika Mustermann',birthDate='1958-03-14',case_number='test')
    case=Case(id='CASE-PAGES',patient_id='test',practitioner_id='doctor',created_at=datetime.now(timezone.utc),started_at=datetime.now(timezone.utc),patient=patient)
    cases={case.id:case};queue=PageQueue(cases,RLock())
    def add(name):
        page=Page(page_no=len(case.pages)+1,filename=name,content_type='image/png',uploaded_at=datetime.now(timezone.utc))
        case.pages.append(page);(tmp_path/name).write_bytes(b'fictional')
        return page
    def sync(force=None):
        with queue.lock:queue.sync(case,tmp_path,None,patient.model_dump(),force)
    yield case,queue,add,sync
    queue.discard(case.id);queue.executor.shutdown(wait=True,cancel_futures=True)


def settled(case,queue):
    jobs=[queue.jobs[(case.id,p.id)] for p in case.pages]
    assert all(j.done.wait(4) for j in jobs)
    assert all(not j.failed and not j.cancelled.is_set() for j in jobs)
    assert all(p.job_status=='done' for p in case.pages)


def test_next_page_waits_for_ocr_context_but_not_previous_extraction(setup,monkeypatch):
    case,queue,add,sync=setup
    ocr_release=Event();second_ocr=Event();extract_release=Event();second_extract=Event();seen={}
    def read(pages,*args):
        n=pages[0].page_no
        if n==1:assert ocr_release.wait(3)
        else:second_ocr.set()
        page=ocr(n,heading='Aufnahmemedikation' if n==1 else None)
        if n==1:page.lines[-1].table_headers=['Wirkstoff','Stärke','Dosierung']
        return [page]
    def extract(pages,*args,context=None):
        n=pages[0].page_no;seen[n]=context
        if n==1:assert extract_release.wait(3)
        else:second_extract.set()
        return NS(items=[raw(pages[0])],section_headings=[])
    monkeypatch.setattr(module,'read_pages',read);monkeypatch.setattr(module,'extract',extract)
    add('one.png');add('two.png');sync()
    try:
        assert second_ocr.wait(2) and not second_extract.is_set()
        ocr_release.set();assert second_extract.wait(2)
        assert not extract_release.is_set()
        assert seen[2]['heading']=='Aufnahmemedikation'
        assert seen[2]['table_headers']==['Wirkstoff','Stärke','Dosierung']
    finally:ocr_release.set();extract_release.set()
    settled(case,queue)


def test_sections_and_duplicate_sources_survive_final_check_without_new_ocr(setup,monkeypatch):
    case,queue,add,sync=setup;calls=[]
    def read(pages,*args):
        n=pages[0].page_no;calls.append(n)
        return [ocr(n,heading={1:'Aufnahmemedikation',3:'Entlassungsmedikation'}.get(n))]
    monkeypatch.setattr(module,'read_pages',read)
    for n in range(3):add(str(n)+'.png')
    sync();settled(case,queue);changes={}
    queue.finalise(case.id,lambda **values:changes.update(values))
    assert len(calls)==3 and len(changes['items'])==2
    admission=next(i for i in changes['items'] if i.section=='Aufnahmemedikation')
    assert {s.page for s in admission.sources}=={1,2} and admission.grounded
    assert changes['items'][1].section=='Entlassungsmedikation'
    assert changes['metrics']['wait_after_process']>=0
    assert all(p.upload_to_done_ms is not None for p in case.pages)


def test_retake_cancels_old_generation_and_never_publishes_old_items(setup,monkeypatch):
    case,queue,add,sync=setup;entered=Event();release=Event()
    def read(pages,*args):return [ocr(pages[0].page_no,text=('OldDrug' if pages[0].filename=='old.png' else 'NewDrug')+' 5 mg 1-0-0')]
    def extract(pages,*args,**kwargs):
        if pages[0].lines[-1].text.startswith('OldDrug'):entered.set();assert release.wait(3)
        return NS(items=[raw(pages[0])],section_headings=[])
    monkeypatch.setattr(module,'read_pages',read);monkeypatch.setattr(module,'extract',extract)
    old=add('old.png');sync();assert entered.wait(2);old_job=queue.jobs[(case.id,old.id)]
    try:
        case.pages=[];new=add('new.png');sync();assert old_job.cancelled.is_set()
        settled(case,queue);changes={};queue.finalise(case.id,lambda **v:changes.update(v))
        assert [i.name.value for i in changes['items']]==['NewDrug']
        assert not case.items and new.item_count==1
    finally:release.set()
    old_job.future.result(timeout=2)
    assert old_job.cancelled.is_set() and new.job_status=='done'


def test_reorder_invalidates_extraction_context_and_reuses_ocr(setup,monkeypatch):
    case,queue,add,sync=setup;calls=[];contexts=[]
    def read(pages,*args):
        p=pages[0];calls.append(p.filename)
        return [ocr(p.page_no,heading='Aufnahmemedikation' if p.filename=='a.png' else 'Entlassungsmedikation')]
    monkeypatch.setattr(module,'read_pages',read)
    def extract(pages,*args,context=None):
        contexts.append((pages[0].lines[0].text,context.get('heading')))
        return NS(items=[raw(pages[0])],section_headings=[])
    monkeypatch.setattr(module,'extract',extract)
    add('a.png');add('b.png');sync();settled(case,queue);case.final_check='current'
    measured_ocr=sum(j.metrics['ocr'] for j in queue.jobs.values())
    case.pages.reverse()
    for n,p in enumerate(case.pages,1):p.page_no=n
    sync();assert case.final_check=='outdated';settled(case,queue)
    assert len(calls)==2 and len(contexts)==4
    assert sum(j.metrics['ocr'] for j in queue.jobs.values())==measured_ocr
    assert ('Aufnahmemedikation','Entlassungsmedikation') in contexts
    changes={};queue.finalise(case.id,lambda **v:changes.update(v));assert changes['final_check']=='current'
    assert len(calls)==2


def test_delete_invalidates_dependents_and_removes_old_context_without_new_ocr(setup,monkeypatch):
    case,queue,add,sync=setup;calls=[]
    def read(pages,*args):
        p=pages[0];calls.append(p.filename)
        return [ocr(p.page_no,heading='Aufnahmemedikation' if p.page_no==1 else None)]
    monkeypatch.setattr(module,'read_pages',read)
    deleted=add('a.png');remaining=add('b.png');sync();settled(case,queue)
    old=queue.jobs[(case.id,remaining.id)]
    assert old.items[0].section=='Aufnahmemedikation'
    case.pages.remove(deleted);remaining.page_no=1;sync();settled(case,queue)
    assert old.cancelled.is_set() and old.page.job_status=='outdated'
    new=queue.jobs[(case.id,remaining.id)]
    assert new is not old and new.items[0].section is None
    assert new.items[0].source.page==1 and len(calls)==2


def test_early_identity_and_quality_feedback_precedes_extraction(setup,monkeypatch):
    case,queue,add,sync=setup;entered=Event();release=Event()
    def read(pages,*args):
        page=ocr(1,'Patient: Andere Person geb. 01.01.1940\nRamipril 5 mg 1-0-0');page.average_confidence=.4;return [page]
    def extract(*args,**kwargs):entered.set();assert release.wait(3);return NS(items=[],section_headings=[])
    monkeypatch.setattr(module,'read_pages',read);monkeypatch.setattr(module,'extract',extract)
    page=add('one.png');sync()
    try:
        assert entered.wait(2);assert page.identity_check=='mismatch' and page.needs_retake
        assert page.identity_display=='Andere Person, 01.01.1940'
        assert not case.items and page.job_status=='extracting'
    finally:release.set()
    settled(case,queue)


def test_global_concurrency_limit_is_respected(setup,monkeypatch):
    case,queue,add,sync=setup;mutex=Lock();active=0;maximum=0
    def read(pages,*args):
        nonlocal active,maximum
        with mutex:active+=1;maximum=max(maximum,active)
        time.sleep(.03)
        with mutex:active-=1
        return [ocr(pages[0].page_no)]
    monkeypatch.setattr(module,'read_pages',read)
    for n in range(9):add(str(n)+'.png')
    sync();settled(case,queue);assert 1<maximum<=3


def test_split_row_joins_only_nonconflicting_explicit_columns_and_keeps_both_boxes():
    headers=['Wirkstoff','Stärke','Dosierung']
    p1=ocr(1,'Ramipril | 5 mg | ');p2=ocr(2,' | | 1-0-0')
    for page,cells in [(p1,['Ramipril','5 mg','']),(p2,['','','1-0-0'])]:
        page.lines[0].table_headers=headers;page.lines[0].table_cells=cells
    f=lambda v:FieldValue(value=v,state='stated' if v else 'not_stated')
    item=MedicationItem(id='m',source=SourceRef(page=1,quote=p1.lines[0].text,bbox=[0,0,1,1]),name=f('Ramipril'),strength=f('5 mg'),schema=f(None),route=f(None),dose_form=f(None),units_per_intake=f(None),med_status='unknown',confidence=.9,grounded=True,flags=[])
    items=reconcile([item],[p1,p2]);assert len(items)==1
    assert items[0].schema.value=='1-0-0' and items[0].grounded
    assert {s.page for s in items[0].sources}=={1,2} and all(s.bbox for s in items[0].sources)
    assert items[0].source.quote==p1.lines[0].text
    p2.lines[0].table_cells[0]='DifferentDrug'
    assert reconcile([item],[p1,p2])[0].schema.value is None


def test_physical_heading_position_is_used_for_appended_table_rows():
    from app.pipeline.reconcile import section_for
    page=ocr(1,heading='Entlassungsmedikation')
    page.lines[0].polygon=[0,.1,1,.1,1,.15,0,.15]
    row=page.lines.pop();row.polygon=[0,.3,1,.3,1,.35,0,.35]
    later=line(1,'Procedere');later.id='p1-l3';later.polygon=[0,.8,1,.8,1,.85,0,.85]
    page.lines.extend([later,row])
    item=NS(source=SourceRef(page=1,quote=row.text))
    assert section_for(item,page,{},[row.id])=='Entlassungsmedikation'


def test_diagnosis_duplicates_keep_sources_but_distinct_certainty_stays_separate():
    from app.models import DiagnosisItem
    f=FieldValue(value='Hypertonie',state='stated')
    pages=[ocr(n,'Hypertonie') for n in (1,2,3)]
    items=[DiagnosisItem(id=str(n),text=f,certainty='V' if n==3 else 'G',source=SourceRef(page=n,quote='Hypertonie',bbox=[0,0,1,1]),confidence=.9,grounded=True,flags=[]) for n in (1,2,3)]
    result=reconcile(items,pages)
    assert len(result)==2
    assert [s.page for s in result[0].sources]==[1,2]
    assert result[1].certainty=='V' and result[1].source.page==3


def test_page_identity_notices_compare_only_explicit_name_and_dob():
    from app.pipeline.identity import page_identity_notices
    patient={'name':'Erika Mustermann','birthDate':'1958-03-14'}
    first='Patientin: Erika Mustermann, geb. 14.03.1958'
    assert page_identity_notices(first,first,patient)==[]
    assert page_identity_notices('Patientin: Andere Person, geb. 15.03.1958',first,patient)==['name_differs','dob_differs']
    assert page_identity_notices('Continuation without a patient header',first,patient)==['name_missing','dob_missing']
    assert page_identity_notices('geb. 14.03.1958',first,patient)==['name_missing']
    assert page_identity_notices('Patientin: Mustermann Erika, geb. 14/03/1958',first,patient)==[]
    assert page_identity_notices(first,'No header',patient)==[]


def test_adjacent_identity_notices_handle_out_of_order_ocr_and_cancelled_jobs(setup):
    from app.pipeline.page_jobs import Job
    case,queue,add,sync=setup
    first=add('first.png');second=add('second.png')
    a=Job(case.id,first,ocr=ocr(1,'Patientin: Erika Mustermann, geb. 14.03.1958'))
    b=Job(case.id,second,ocr=ocr(2,'Patientin: Andere Person, geb. 15.03.1958'))
    queue.jobs[(case.id,first.id)]=a;queue.jobs[(case.id,second.id)]=b
    b.ocr_ready.set()
    with queue.lock:queue.refresh_identity_notices(case)
    assert second.identity_notices==[]
    a.ocr_ready.set()
    with queue.lock:queue.refresh_identity_notices(case)
    assert second.identity_notices==['name_differs','dob_differs']
    queue.cancel(a)
    with queue.lock:queue.refresh_identity_notices(case)
    assert second.identity_notices==[]
    assert case.flags==[] and not case.identity_confirmed
