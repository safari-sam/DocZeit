from types import SimpleNamespace as NS
from datetime import datetime,timezone
import pytest
from app.models import OcrPage,OcrLine,FieldValue
from app.pipeline.contracts import RawDiagnosis,RawMedication
from app.pipeline.postprocess import postprocess
from app.pipeline.grounding import ground
from app.pipeline.dates import parse_date_text,date_iso,document_metadata,ground_date
from app.pipeline.extract import strict_schema
from app.fhir.r4_base import apply_item_date


@pytest.mark.parametrize('text,iso,kind',[
    ('seit 2019','2019','since'),('ab 12.10.2025','2025-10-12','since'),
    ('abgesetzt am 14.11.2025','2025-11-14','stopped'),('beendet 10/2025','2025-10','stopped'),
    ('1990','1990','event'),('Z.n. 1990','1990','event'),('03/2024','2024-03','event'),
    ('seit 01/2025','2025-01','since'),('12.10.2025','2025-10-12','event'),
    ('2025-02','2025-02','event'),('29.02.2024','2024-02-29','event')])
def test_partial_date_parsing_preserves_precision(text,iso,kind):
    parsed,found=parse_date_text(text);assert date_iso(parsed)==iso and found==kind
    if iso=='2019':assert parsed.month is None and parsed.day is None
    if iso=='2025-01':assert parsed.day is None


@pytest.mark.parametrize('text',['31.02.2025','2025-13','0000','seit ca. 2019','2019 bis 2020','gestern',None])
def test_unparseable_dates_have_no_fabricated_partial_date(text):
    assert parse_date_text(text)==(None,None)


def dx(date_text='seit 2019',quote='Arterielle Hypertonie seit 2019',ids=None):
    raw=RawDiagnosis(type='diagnosis',line_ids=ids or ['p1-l1'],quote=quote,text='Arterielle Hypertonie',certainty_text=None,icd_code_in_document=None,date_text=date_text)
    return raw


def page(texts):
    return OcrPage(page_no=1,width=1,height=1,unit='inch',lines=[OcrLine(id=f'p1-l{n}',text=text,polygon=[0,0,1,0,1,1,0,1],min_word_confidence=.99) for n,text in enumerate(texts,1)])


def test_item_dates_are_grounded_only_to_their_own_quote_or_referenced_lines():
    p=page(['Arterielle Hypertonie','seit 2019'])
    raw=dx(quote='Arterielle Hypertonie',ids=['p1-l1','p1-l2'])
    item=ground(postprocess(raw,p.lines,1),raw,[p])
    assert item.date_text.value=='seit 2019' and date_iso(item.parsed_date)=='2019'
    raw.line_ids=['p1-l1'];item=ground(postprocess(raw,[p.lines[0]],1),raw,[p])
    assert item.date_text.value is None and item.parsed_date is None
    assert 'warn:date_not_grounded' in item.flags
    assert item.grounded and not any(f.startswith('block:') for f in item.flags)


def test_unparseable_but_grounded_date_keeps_exact_text_without_blocking():
    raw=dx('seit ca. 2019','Arterielle Hypertonie seit ca. 2019');p=page([raw.quote])
    item=ground(postprocess(raw,p.lines,1),raw,[p])
    assert item.date_text.value=='seit ca. 2019' and item.parsed_date is None
    assert not any(f.startswith('block:') for f in item.flags)


def test_document_dates_and_stay_are_source_grounded_and_conflicts_not_chosen():
    p=page(['Entlassungsbericht vom 14.11.2025','Stationärer Aufenthalt vom 02.11. bis 14.11.2025'])
    result=document_metadata([p],[NS(document_date_text='14.11.2025',stay_text='vom 02.11. bis 14.11.2025')])
    assert result['document_date']=='2025-11-14' and result['document_date_text']=='14.11.2025'
    assert result['stay_text']=='vom 02.11. bis 14.11.2025' and result['date_flags']==[]
    result=document_metadata([p],[NS(document_date_text='Entlassungsbericht vom 14.11.2025',stay_text=None)])
    assert result['document_date']=='2025-11-14'
    assert result['document_date_text']=='Entlassungsbericht vom 14.11.2025'
    result=document_metadata([page(['Other text'])],[NS(document_date_text='03/2024',stay_text=None)])
    assert result['document_date'] is None and 'warn:date_not_grounded' in result['date_flags']
    result=document_metadata([page(['Letter date: 2025-01-01','Letter date: 2025-02-01'])])
    assert result['document_date'] is None and 'warn:document_date_ambiguous' in result['date_flags']


def test_nullable_extraction_fields_are_required_for_strict_azure_schema():
    schema=strict_schema()
    assert {'document_date_text','stay_text'}<=set(schema['required'])
    for model in ('RawMedication','RawDiagnosis'):
        assert 'date_text' in schema['$defs'][model]['required']
        assert 'default' not in schema['$defs'][model]['properties']['date_text']


def test_fhir_dates_use_only_explicit_item_dates_with_no_document_inheritance():
    raw=dx(date_text='1990',quote='Arterielle Hypertonie 1990');p=page([raw.quote]);item=ground(postprocess(raw,p.lines,1),raw,[p])
    resource={};apply_item_date(resource,item);assert resource=={'onsetDateTime':'1990'}
    for text,key,expected in [('seit 10/2025','start','2025-10'),('abgesetzt am 14.11.2025','end','2025-11-14')]:
        quote='Metformin 500 mg 1-0-1 '+text;p=page([quote])
        med=RawMedication(type='medication',line_ids=['p1-l1'],quote=quote,name='Metformin',strength='500 mg',schema='1-0-1',dose_form=None,route=None,med_status_text=None,date_text=text)
        item=ground(postprocess(med,p.lines,1),med,[p]);resource={'_effectiveDateTime':{'extension':[]}}
        apply_item_date(resource,item);assert resource=={'effectivePeriod':{key:expected}}
        item.date_text=FieldValue(value=None,state='not_stated');ground_date(item,[p]);resource={};apply_item_date(resource,item);assert resource=={}


def test_date_editor_records_history_reparses_and_allows_not_stated(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app,cases
    from app import patients
    from app.models import SelectedPatient
    monkeypatch.setenv('DEMO_FALLBACK','true')
    monkeypatch.setattr(patients,'selected_patient',lambda *args:SelectedPatient(id='test',encounter_id='enc',patient_number='test',name='Fictional Patient',birthDate='1958-03-14',case_number='test'))
    c=TestClient(app);c.post('/auth/login',json={'username':'dr.demo','pin':'2222'})
    cid=c.post('/cases',json={'patient_id':'test','encounter_id':'enc'}).json()['id'];c.post(f'/cases/{cid}/process')
    raw=dx();p=page([raw.quote]);item=ground(postprocess(raw,p.lines,1),raw,[p]);cases[cid].items=[item];cases[cid].ocr_pages=[p];cases[cid].identity_check='match'
    def edit(value):return c.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed','editor_save':True,'fields':{'date_text':{'value':value,'state':'stated' if value else 'not_stated'}}})
    try:
        r=edit('2019');assert r.status_code==200
        changed=r.json()['items'][0];assert changed['parsed_date']['year']==2019 and changed['date_kind']=='event'
        assert any(h['field']=='date_text' and h['old_value']['value']=='seit 2019' and h['new_value']['value']=='2019' for h in changed['edit_history'])
        r=edit(None);assert r.status_code==200 and r.json()['items'][0]['parsed_date'] is None
        r=edit('2030');assert r.status_code==200 and r.json()['items'][0]['date_text']['value'] is None
        assert 'warn:date_not_grounded' in r.json()['items'][0]['flags']
    finally:cases.pop(cid,None);c.post('/auth/logout')
