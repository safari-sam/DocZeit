from types import SimpleNamespace as NS
from threading import Event
import time
import httpx
from app.models import MedicationItem,DiagnosisItem,FieldValue,SourceRef
from app.pipeline.reader_compare import compare
from app.pipeline.second_reader import ReaderSettings,ReaderJob,read_page,start


def field(value):return FieldValue(value=value,state='stated' if value else 'not_stated')
def med(page=1):
    return MedicationItem(id='m1',name=field('Ramipril'),strength=field('5 mg'),schema=field('1-0-0'),dose_form=field(None),route=field(None),units_per_intake=field(None),med_status='unchanged',source=SourceRef(page=page,quote='Ramipril 5 mg 1-0-0',bbox=[.1,.2,.4,.3]),confidence=.9,grounded=True,flags=[])

def test_same_row_strength_and_schedule_disagreement_never_overwrites_source():
    item=med();before=item.model_dump()
    findings,checked=compare([item],{1:'Ramipril | 50 mg | 0-0-1'})
    assert [(f.field,f.first,f.second) for f in findings]==[('strength','5 mg','50 mg'),('schema','1-0-0','0-0-1')]
    assert not checked and item.model_dump()==before

def test_value_elsewhere_on_page_cannot_verify_the_matched_row():
    findings,_=compare([med()],{1:'Ramipril 50 mg 1-0-0\nAtorvastatin 5 mg 0-0-1'})
    assert any(f.kind=='disagreement' and f.field=='strength' for f in findings)
    assert any(f.kind=='possible_missed' and 'Atorvastatin' in f.quote for f in findings)

def test_absence_or_ambiguous_duplicate_rows_is_unverified_not_disagreement():
    for text in ('Other notes','Ramipril 5 mg 1-0-0\nRamipril 50 mg 0-0-1'):
        findings,checked=compare([med()],{1:text})
        assert findings and all(f.kind!='disagreement' for f in findings) and not checked

def test_pages_are_not_mixed_and_comparison_preserves_decimal_source_values():
    findings,checked=compare([med()],{2:'Ramipril 5 mg 1-0-0'})
    assert not checked and not any(f.item_id=='m1' for f in findings)
    item=med();item.strength=field('0,5 mg');before=item.model_dump()
    findings,checked=compare([item],{1:'Ramipril 0.5 mg 1-0-0'})
    assert not findings and checked==['m1'] and item.model_dump()==before


def test_explicit_table_headers_support_schedule_cross_check():
    text='| Wirkstoff | Strength | mo | mi | ab | nachts |\n|---|---|---|---|---|---|\n| Ramipril | 5 mg | 1 | 0 | 0 | 0 |'
    findings,checked=compare([med()],{1:text})
    assert not findings and checked==['m1']

def test_diagnosis_marker_mismatch_and_absent_marker_are_distinct():
    item=DiagnosisItem(id='d1',text=field('V.a. Hypertonie'),certainty='V',source=SourceRef(page=1,quote='V.a. Hypertonie'),confidence=.9,grounded=True,flags=[])
    findings,_=compare([item],{1:'Z.n. Hypertonie'})
    assert findings[0].kind=='disagreement' and findings[0].first=='V.a.' and findings[0].second=='Z.n.'
    findings,_=compare([item],{1:'Hypertonie'})
    assert findings[0].kind=='unverified'

def test_disabled_feature_never_starts_ocr(monkeypatch,tmp_path):
    monkeypatch.setenv('SECOND_READER_ENABLED','false')
    assert start([],tmp_path) is None


def test_azure_root_endpoint_resolves_to_ocr_without_changing_explicit_custom_urls():
    for host in ('resource.services.ai.azure.com','resource.cognitiveservices.azure.com'):
        settings=ReaderSettings(True,'https://'+host+'/','key','ocr')
        assert settings.request_endpoint()=='https://'+host+'/providers/mistral/azure/ocr'
    for url in ('https://custom.example/','https://example.services.ai.azure.com/custom/ocr'):
        assert ReaderSettings(endpoint=url).request_endpoint()==url


def test_pages_are_read_concurrently_and_failures_are_sanitized(monkeypatch,tmp_path):
    from app.pipeline import second_reader
    from threading import Barrier
    barrier=Barrier(3)
    def read(content,*args):
        barrier.wait(timeout=3)
        if content==b'fail':raise ValueError('sensitive provider text must not escape')
        return 'fictional OCR'
    monkeypatch.setattr(second_reader,'read_page',read)
    pages=[]
    for n in range(3):
        filename=str(n)+'.png';(tmp_path/filename).write_bytes(b'fail' if n==2 else b'ok')
        pages.append(NS(filename=filename,content_type='image/png',page_no=n+1))
    job=ReaderJob(pages,tmp_path,ReaderSettings(True,'https://example/ocr','key','model',5))
    assert job.done.wait(4)
    assert set(job.collect())=={1,2}
    assert 'request_failed' in job.failure_message() and 'sensitive' not in job.failure_message()

def test_azure_request_uses_exact_url_deployment_bearer_key_and_inline_image(monkeypatch):
    seen=[];original=httpx.Client
    def handle(request):
        import json
        body=json.loads(request.content)
        assert str(request.url)=='https://example.services.ai.azure.com/providers/mistral/azure/ocr'
        assert request.headers['authorization']=='Bearer test-key'
        assert body['model']=='my-ocr' and body['document']['type']=='image_url'
        assert body['document']['image_url'].startswith('data:image/jpeg;base64,')
        seen.append(1)
        return httpx.Response(200,json={'pages':[{'index':0,'markdown':'Ramipril 5 mg'}]})
    monkeypatch.setattr(httpx,'Client',lambda **kwargs:original(transport=httpx.MockTransport(handle),**kwargs))
    settings=ReaderSettings(True,'https://example.services.ai.azure.com/providers/mistral/azure/ocr','test-key','my-ocr',1)
    assert read_page(b'fictional image','image/jpeg',settings)=='Ramipril 5 mg' and seen

def test_deadline_does_not_wait_for_a_slow_provider_or_accept_late_text(monkeypatch,tmp_path):
    from app.pipeline import second_reader
    entered,release=Event(),Event()
    def slow(*args):entered.set();release.wait(5);return 'late text'
    monkeypatch.setattr(second_reader,'read_page',slow)
    (tmp_path/'test.jpg').write_bytes(b'fictional')
    settings=ReaderSettings(True,'https://example/ocr','key','model',3)
    job=ReaderJob([NS(filename='test.jpg',content_type='image/jpeg',page_no=1)],tmp_path,settings)
    assert entered.wait(3)
    job.deadline=time.monotonic()-.001
    before=time.monotonic()
    try:assert job.collect()=={} and time.monotonic()-before<.5
    finally:release.set()
    assert job.done.wait(1) and not job.texts


def test_main_pipeline_opens_review_before_the_second_reader_finishes(monkeypatch,tmp_path):
    from app.pipeline import runner
    from app.models import OcrLine,OcrPage
    release,finished=Event(),Event();reports=[];changes=[]
    class Job:
        expected=1
        def collect(self):
            release.wait(2)
            return {1:'Ramipril 5 mg 1-0-0'}
    monkeypatch.setattr(runner,'start',lambda *args:Job())
    monkeypatch.setattr(runner,'expand_pdfs',lambda pages,folder:(pages,[]))
    monkeypatch.setattr(runner,'prepare_displays',lambda *args:None)
    page=OcrPage(page_no=1,width=1,height=1,unit='inch',lines=[OcrLine(id='p1-l1',text='Ramipril 5 mg 1-0-0',polygon=[0,0,1,0,1,1,0,1],min_word_confidence=.99,handwritten=False)])
    monkeypatch.setattr(runner,'read_pages',lambda *args:[page])
    raw=NS(type='medication',line_ids=['p1-l1'],quote=page.lines[0].text,name='Ramipril',strength='5 mg',schema='1-0-0',dose_form=None,route=None,med_status_text=None)
    monkeypatch.setattr(runner,'extract',lambda *args:NS(items=[raw],section_headings=[]))
    def receive(report):reports.append(report);finished.set()
    try:
        runner.run([NS()],tmp_path,{'name':'Demo Patient','birthDate':'1958-03-14','id':'demo'},NS(),lambda **data:changes.append(data),finish_reader=receive)
        assert any(c.get('status')=='review' for c in changes)
        assert not finished.is_set()
    finally:release.set()
    assert finished.wait(1) and reports[0].status=='complete'
    assert reports[0].checked_item_ids==['item-1']


def test_invalid_configuration_and_provider_failure_do_not_raise_into_main_pipeline(monkeypatch,tmp_path):
    from app.pipeline import second_reader
    assert not ReaderSettings(True,'https://[invalid','key','model').configured()
    monkeypatch.setattr(second_reader,'read_page',lambda *args:(_ for _ in ()).throw(RuntimeError('private provider response')))
    (tmp_path/'test.pdf').write_bytes(b'fictional')
    job=ReaderJob([NS(filename='test.pdf',content_type='application/pdf',page_no=1)],tmp_path,ReaderSettings(True,'https://example/ocr','key','model',.5))
    assert job.collect()=={}
