"""Opt in: RUN_HAPI_INTEGRATION=1 python -m pytest backend/tests/test_hapi_integration.py."""
from copy import deepcopy
from datetime import datetime, timezone
import os
from pathlib import Path
from uuid import uuid4
import httpx
import pytest
from app.config import DEMO_CONTEXT
from app.demo import seed_all
from app.fhir.approved import ApprovedCase
from app.fhir.adapters.isik_r4 import build_bundle
from app.fhir.client import post_transaction, seed_context
from app.fhir.settings import get_config
from app.models import DiagnosisItem, ICDSelection, FieldValue, SourceRef


@pytest.mark.skipif(os.getenv('RUN_HAPI_INTEGRATION') != '1', reason='Requires the local HAPI service; opt in explicitly')
def test_same_transaction_twice_creates_one_set_in_hapi(monkeypatch):
    config = deepcopy(get_config())
    config['fhir_base_url'] = os.getenv('HAPI_TEST_URL','http://localhost:8080/fhir')
    seed_all(config)
    item = DiagnosisItem(id='dx-1', source=SourceRef(page=1,quote='Arterielle Hypertonie'), confidence=1,grounded=True,flags=[],review_status='confirmed',text=FieldValue(value='Arterielle Hypertonie',state='stated'),certainty='G',icd=ICDSelection(code='I10.90',display='Essentielle Hypertonie',source='doctor_selected'))
    pdf = (Path(__file__).resolve().parents[2] / 'fixtures/letters/letter_clean.pdf').read_bytes()
    approved = ApprovedCase('CASE-INTEGRATION-' + uuid4().hex, 1, DEMO_CONTEXT['patient'], DEMO_CONTEXT['practitioner'], (item,), datetime.now(timezone.utc), pdf, 1)
    bundle = build_bundle(approved, config)
    first, repeat = post_transaction(bundle, config), post_transaction(bundle, config)
    assert first['created'] == repeat['created']
    with httpx.Client(base_url=config['fhir_base_url'], timeout=30,trust_env=False) as client:
        for entry in bundle['entry']:
            resource = entry['resource']
            if resource['resourceType'] in {'Binary','Provenance'}:
                value = resource['meta']['tag'][0]
                params = {'_tag':value['system'] + '|' + value['code']}
            else:
                value = resource['identifier'][0]
                params = {'identifier':value['system'] + '|' + value['value']}
            response = client.get('/' + resource['resourceType'],params={**params,'_summary':'count'})
            response.raise_for_status()
            assert response.json()['total'] == 1
    # Workstation proves reception independently of the capture process's case store.
    from fastapi.testclient import TestClient
    from app.main import app, cases
    from app import workstation
    monkeypatch.setattr(workstation,'get_config',lambda:config)
    cases.clear()
    client = TestClient(app)
    assert client.get('/workstation/patients').status_code == 401
    assert client.post('/auth/login',json={'username':'dr.demo','pin':'2222'}).status_code == 200
    patients = client.get('/workstation/patients').json()
    patient_id = next(p['id'] for p in patients if p['patient_number'] == DEMO_CONTEXT['patient']['id'])
    condition_id = next(r['id'] for r in first['created'] if r['resourceType'] == 'Condition')
    received = next(r for r in client.get(f'/workstation/patients/{patient_id}/conditions').json() if r['id'] == condition_id)
    assert received['source']['confirmed_by'] == DEMO_CONTEXT['practitioner']['name']
    assert received['source']['page'] == 1 and received['source']['quote'] == item.source.quote
    imports = client.get(f'/workstation/patients/{patient_id}/imports').json()
    imported = next(i for i in imports if i['transfer_id'] == received['source']['transfer_id'])
    assert imported['resource_count'] == len(bundle['entry'])
    response = client.get(f"/workstation/documents/{received['source']['document_id']}/content")
    assert response.status_code == 200 and response.content.startswith(b'%PDF-')
    assert client.post('/workstation/logout').status_code == 200
