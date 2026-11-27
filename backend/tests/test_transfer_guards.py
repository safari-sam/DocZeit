from datetime import datetime, timezone
from pathlib import Path
import shutil
import pytest
from fastapi.testclient import TestClient
from app.main import app, cases, uploads, fhir_service
from app.pipeline.clients import PipelineError
from app.fhir import client as fhir_client
import time

client = TestClient(app)


@pytest.fixture
def approved(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK','true')
    monkeypatch.setenv('INTAKE_RETRY_BACKOFF_SECONDS','0')
    cases.clear()
    case_id = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    pdf = Path(__file__).resolve().parents[2] / 'fixtures/letters/letter_clean.pdf'
    client.post(f'/cases/{case_id}/pages', files={'file': ('letter.pdf',pdf.read_bytes(),'application/pdf')})
    data = client.post(f'/cases/{case_id}/process').json()
    client.post(f'/cases/{case_id}/identity/confirm')
    for item in data['items']:
        status = 'rejected' if any(f.startswith('block:') for f in item['flags']) else 'confirmed'
        client.patch(f"/cases/{case_id}/items/{item['id']}",json={'review_status':status})
    assert client.post(f'/cases/{case_id}/approve').status_code == 200
    yield case_id
    for folder in list(uploads.values()): shutil.rmtree(folder,ignore_errors=True)
    uploads.clear(); cases.clear()
    fhir_service.forget_source(case_id)


def test_send_skips_optional_validator(monkeypatch, approved):
    def unexpected(_): raise AssertionError('Automatic compatibility validation was removed')
    monkeypatch.setattr(fhir_service,'validate',unexpected)
    monkeypatch.setattr(fhir_client,'post_transaction',lambda *_: {'server_time':datetime.now(timezone.utc),'created':[]})
    response=client.post(f'/cases/{approved}/transfer')
    assert response.status_code==202
    for _ in range(100):
        if cases[approved].status=='transferred':break
        time.sleep(.01)
    assert cases[approved].status=='transferred'


def test_background_send_returns_before_completion_and_retry_keeps_source(monkeypatch, approved):
    from threading import Event
    import time
    entered,release=Event(),Event()
    calls=[]
    def delayed(*_):
        calls.append(1);entered.set();release.wait(5)
        raise PipelineError('Unavailable')
    monkeypatch.setattr(fhir_client,'post_transaction',delayed)
    try:
        response=client.post(f'/cases/{approved}/send')
        assert response.status_code==202 and response.json()['transfer_state']=='sending'
        assert entered.wait(2)
        assert client.post(f'/cases/{approved}/send').status_code==202
        assert len(calls)==1
    finally: release.set()
    for _ in range(100):
        if cases[approved].transfer_state=='failed':break
        time.sleep(.01)
    assert cases[approved].transfer_state=='failed' and cases[approved].transfer_ack is None
    assert uploads[approved].exists() and cases[approved].pages
    monkeypatch.setattr(fhir_client,'post_transaction',lambda *_: {'server_time':datetime.now(timezone.utc),'created':[]})
    assert client.post(f'/cases/{approved}/send').status_code==202
    for _ in range(100):
        if cases[approved].status=='transferred':break
        time.sleep(.01)
    assert cases[approved].status=='transferred' and cases[approved].transfer_state is None


def test_kis_failure_retains_approved_case_and_source(monkeypatch, approved):
    monkeypatch.setattr(fhir_service,'validate',lambda _: {'errors':{'count':0},'complete':True})
    def failure(*_): raise PipelineError('KIS could not be reached. Retry is safe.')
    monkeypatch.setattr(fhir_client,'post_transaction',failure)
    response = client.post(f'/cases/{approved}/transfer')
    assert response.status_code == 202
    for _ in range(100):
        if cases[approved].delivery_status=='failed':break
        time.sleep(.01)
    assert cases[approved].delivery_status=='failed'
    assert cases[approved].status == 'approved' and cases[approved].transfer_ack is None
    assert uploads[approved].exists()


def test_capture_refuses_catalogue_codes_that_are_not_stated_in_source(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK','true')
    case_id = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    client.post(f'/cases/{case_id}/process')
    client.post(f'/cases/{case_id}/identity/confirm')
    item = next(i for i in cases[case_id].items if i.type == 'diagnosis')
    response = client.patch(f'/cases/{case_id}/items/{item.id}',json={'review_status':'confirmed','editor_save':True,'fields':{'icd':{'code':'E11.90','display':'forged','source':'document'}}})
    assert response.status_code == 422
    assert 'Coding happens in KIS' in response.json()['detail']
    response = client.patch(f'/cases/{case_id}/items/{item.id}',json={'review_status':'confirmed','editor_save':True,'fields':{'icd':{'code':None}}})
    updated = next(i for i in response.json()['items'] if i['id'] == item.id)
    assert updated['icd']['source'] == 'none' and updated['icd']['code'] is None
    cases.pop(case_id)
