from datetime import datetime, timezone
from pathlib import Path
import shutil
import pytest
from fastapi.testclient import TestClient
from app.main import app, cases, uploads, fhir_service
from app.pipeline.clients import PipelineError

client = TestClient(app)


@pytest.fixture
def approved(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK','true')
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
    for folder in uploads.values(): shutil.rmtree(folder,ignore_errors=True)
    uploads.clear(); cases.clear()
    fhir_service.forget_source(case_id)


@pytest.mark.parametrize('complete,errors', [(True,1),(False,0)])
def test_invalid_or_unavailable_validator_blocks_send(monkeypatch, approved, complete, errors):
    sent = []
    monkeypatch.setattr(fhir_service,'validate',lambda _: {'errors':{'count':errors},'complete':complete})
    monkeypatch.setattr(fhir_service,'send',lambda bundle:sent.append(bundle))
    response = client.post(f'/cases/{approved}/transfer')
    assert response.status_code == 409
    assert cases[approved].status == 'approved' and not sent
    assert uploads[approved].exists() and cases[approved].pages


def test_kis_failure_retains_approved_case_and_source(monkeypatch, approved):
    monkeypatch.setattr(fhir_service,'validate',lambda _: {'errors':{'count':0},'complete':True})
    def failure(_): raise PipelineError('KIS could not be reached. Retry is safe.')
    monkeypatch.setattr(fhir_service,'send',failure)
    response = client.post(f'/cases/{approved}/transfer')
    assert response.status_code == 502
    assert cases[approved].status == 'approved' and cases[approved].transfer_ack is None
    assert uploads[approved].exists()


def test_doctor_selects_catalogue_code_and_history_is_server_supplied(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK','true')
    case_id = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    client.post(f'/cases/{case_id}/process')
    client.post(f'/cases/{case_id}/identity/confirm')
    item = next(i for i in cases[case_id].items if i.type == 'diagnosis')
    response = client.patch(f'/cases/{case_id}/items/{item.id}',json={'review_status':'confirmed','editor_save':True,'fields':{'icd':{'code':'E11.90','display':'forged','source':'document'}}})
    assert response.status_code == 200
    updated = next(i for i in response.json()['items'] if i['id'] == item.id)
    assert updated['icd']['source'] == 'doctor_selected' and updated['icd']['display'] != 'forged'
    assert any(h['field'] == 'icd' and h['by'] == 'prac-demo-1' for h in updated['edit_history'])
    response = client.patch(f'/cases/{case_id}/items/{item.id}',json={'review_status':'confirmed','editor_save':True,'fields':{'icd':{'code':None}}})
    updated = next(i for i in response.json()['items'] if i['id'] == item.id)
    assert updated['icd']['source'] == 'none' and updated['icd']['code'] is None
    cases.pop(case_id)
