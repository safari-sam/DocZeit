import json,time,base64
from pathlib import Path
from threading import Event
from datetime import datetime,timezone
import pytest
from fastapi.testclient import TestClient
from app.main import app,cases,uploads
from app import intake,outbox
from app.fhir import client as fhir_client
from app.fhir.settings import get_config
from app.models import SelectedPatient

@pytest.fixture
def prepared(monkeypatch,tmp_path):
    from app import patients
    monkeypatch.setenv('DEMO_FALLBACK','true');monkeypatch.setenv('INTAKE_RETRY_BACKOFF_SECONDS','0')
    monkeypatch.setenv('CAPTURE_OUTBOX_DIR',str(tmp_path/'outbox'))
    monkeypatch.setattr(patients,'selected_patient',lambda pid,eid:SelectedPatient(id=pid,encounter_id=eid,patient_number='pat-demo-1',name='Erika Mustermann',birthDate='1958-03-14',case_number='TEST'))
    c=TestClient(app);c.post('/auth/login',json={'username':'dr.demo','pin':'2222'})
    cid=c.post('/cases',json={'patient_id':'p1','encounter_id':'e1'}).json()['id']
    pdf=Path(__file__).resolve().parents[2]/'fixtures/letters/letter_clean.pdf'
    c.post(f'/cases/{cid}/pages',files={'file':('fictional.pdf',pdf.read_bytes(),'application/pdf')})
    c.post(f'/cases/{cid}/process');c.post(f'/cases/{cid}/identity/confirm')
    for item in cases[cid].items:
        c.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'rejected' if any(f.startswith('block:') for f in item.flags) else 'confirmed'})
    yield c,cid
    c.post('/auth/logout');cases.pop(cid,None)
    folder=uploads.pop(cid,None)
    if folder:
        import shutil
        shutil.rmtree(folder,ignore_errors=True)

def wait_case(cid,status):
    for _ in range(200):
        if cases[cid].delivery_status==status:return
        time.sleep(.01)
    raise AssertionError('Delivery did not settle')

def test_submit_intake_returns_under_300_ms_and_retries_idempotently(monkeypatch,prepared):
    c,cid=prepared;entered,release=Event(),Event();sent=[]
    def post(bundle,config):
        sent.append(bundle);entered.set();release.wait(2)
        return {'server_time':datetime.now(timezone.utc),'created':[{'resourceType':e['resource']['resourceType'],'id':str(n)} for n,e in enumerate(bundle['entry'])]}
    monkeypatch.setattr(fhir_client,'post_transaction',post)
    try:
        started=time.perf_counter();response=c.post(f'/cases/{cid}/submit-intake');elapsed=time.perf_counter()-started
        assert response.status_code==202 and elapsed<.3
        assert entered.wait(1)
        assert c.post(f'/cases/{cid}/submit-intake').json()['intake_id']==response.json()['intake_id']
        assert len(sent)==1
        recovered=outbox.recover()
        assert any(case.id==cid and case.delivery_status=='sending' for case,_ in recovered)
    finally:release.set()
    wait_case(cid,'delivered')
    assert not cases[cid].pages and cases[cid].metrics['send'] is not None
    assert c.get(f'/cases/{cid}/metrics').json()['units']=='milliseconds'
    tx=sent[0];top={e['resource']['resourceType'] for e in tx['entry']}
    assert top=={'Binary','DocumentReference','Bundle','Task','Provenance'}
    task=next(e['resource'] for e in tx['entry'] if e['resource']['resourceType']=='Task')
    assert task['status']=='requested' and task['intent']=='order' and task['focus']['reference'].startswith('urn:uuid:')
    assert all(e['request'].get('ifNoneExist') for e in tx['entry'])
    bundle=next(e['resource'] for e in tx['entry'] if e['resource']['resourceType']=='Bundle')
    for entry in bundle['entry']:
        r=entry['resource']
        if r['resourceType']=='Condition':assert not r['code'].get('coding')
        if r['resourceType']=='MedicationStatement':assert not r['medicationCodeableConcept'].get('coding')
    original=intake.payload_from_collection(bundle)
    assert original.confirmed_by.username=='dr.demo'

def test_failed_delivery_three_attempts_keeps_pages_then_manual_retry(monkeypatch,prepared):
    c,cid=prepared;calls=[]
    def fail(*args):calls.append(1);raise RuntimeError('not logged')
    monkeypatch.setattr(fhir_client,'post_transaction',fail)
    assert c.post(f'/cases/{cid}/submit-intake').status_code==202
    wait_case(cid,'failed')
    assert len(calls)==3 and cases[cid].pages and uploads[cid].exists()
    iid=cases[cid].intake_id
    monkeypatch.setattr(fhir_client,'post_transaction',lambda *args:{'server_time':datetime.now(timezone.utc),'created':[]})
    assert c.post(f'/cases/{cid}/submit-intake').json()['intake_id']==iid
    wait_case(cid,'delivered')

def test_intake_copies_only_document_codes_without_catalogue_lookup(prepared):
    c,cid=prepared;case=cases[cid]
    c.post(f'/cases/{cid}/approve')
    item=next(i for i in case.items if i.type=='diagnosis')
    item.source.quote+=' I99.999';item.icd.code='I99.999';item.icd.source='document'
    payload=intake.payload_from_case(case)
    tx=intake.build_transaction(payload,b'%PDF-1.4 test',get_config())
    collection=next(e['resource'] for e in tx['entry'] if e['resource']['resourceType']=='Bundle')
    codes=[coding['code'] for e in collection['entry'] if e['resource']['resourceType']=='Condition' for coding in e['resource']['code'].get('coding',[])]
    assert 'I99.999' in codes  # No stage-1 catalogue lookup or replacement.


def test_unclear_or_unreviewed_intake_and_unauthorised_coding_are_refused(prepared):
    c,cid=prepared
    c.post(f'/cases/{cid}/approve')
    cases[cid].items[0].review_status='pending'
    assert c.post(f'/cases/{cid}/submit-intake').status_code==409
    c.post('/auth/login',json={'username':'mfa.demo','pin':'1111'})
    assert c.post('/workstation/intake/task1/finalise',json={}).status_code==403
    assert c.get('/workstation/intake').status_code==403
    assert TestClient(app).get('/workstation/intake').status_code==401
