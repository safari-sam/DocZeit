import base64
import shutil
from pathlib import Path
import pytest
from fastapi.testclient import TestClient
from app.main import app, cases, uploads

client = TestClient(app)


@pytest.fixture(autouse=True)
def reset(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK', 'true')
    cases.clear()
    yield
    for path in uploads.values():
        shutil.rmtree(path, ignore_errors=True)
    uploads.clear()
    cases.clear()


def new_case():
    response = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'})
    assert response.status_code == 201
    return response.json()['id']


def processed():
    case_id = new_case()
    response = client.post(f'/cases/{case_id}/process')
    assert response.status_code == 200
    return case_id, response.json()


def review_all(case_id, data):
    assert client.post(f'/cases/{case_id}/identity/confirm').status_code == 200
    for item in data['items']:
        response = client.patch(f"/cases/{case_id}/items/{item['id']}", json={'review_status': 'confirmed'})
        assert response.status_code == (409 if any(flag.startswith('block:') for flag in item['flags']) else 200)


def test_create_case():
    case_id = new_case()
    data = client.get(f'/cases/{case_id}').json()
    assert data['patient_id'] == 'pat-demo-1'
    assert data['practitioner_id'] == 'prac-demo-1'
    assert data['version'] == 1
    assert data['status'] == 'capturing'


def test_process_fixture():
    _, data = processed()
    assert data['status'] == 'review'
    assert data['version'] == 2
    assert len(data['items']) == 6
    assert data['items'][0]['source']['quote'] == 'Ramipril 5 mg 1-0-0'
    assert data['items'][5]['text']['value'] == 'V.a. Diabetes mellitus Typ 2'
    assert all(item['review_status'] == 'pending' for item in data['items'])


def test_pending_blocks_approval():
    case_id, _ = processed()
    response = client.post(f'/cases/{case_id}/approve')
    assert response.status_code == 409
    assert any('pending' in reason for reason in response.json()['detail']['reasons'])


def test_block_flag_blocks_until_item_is_rejected():
    case_id, data = processed()
    review_all(case_id, data)
    response = client.post(f'/cases/{case_id}/approve')
    assert response.status_code == 409
    assert any('block:unresolved' in reason for reason in response.json()['detail']['reasons'])
    client.patch(f'/cases/{case_id}/items/med-4', json={'review_status': 'rejected'})
    assert client.post(f'/cases/{case_id}/approve').status_code == 200


def test_transfer_idempotent_and_deletes_uploads(monkeypatch):
    from app.main import fhir_service
    from app.fhir import client as fhir_client
    from datetime import datetime, timezone
    calls = []
    monkeypatch.setattr(fhir_service, 'validate', lambda bundle: {'errors': {'count': 0}, 'complete': True})
    def send(bundle,config):
        calls.append(bundle)
        return {'server_time': datetime.now(timezone.utc), 'created': [{'resourceType': entry['resource']['resourceType'], 'id': str(i)} for i, entry in enumerate(bundle['entry'])]}
    monkeypatch.setattr(fhir_client, 'post_transaction', send)
    case_id = new_case()
    response = client.post(f'/cases/{case_id}/pages', files={'file': ('letter.pdf', (Path(__file__).parents[2] / 'fixtures/letters/letter_clean.pdf').read_bytes(), 'application/pdf')})
    assert response.status_code == 200
    folder = uploads[case_id]
    data = client.post(f'/cases/{case_id}/process').json()
    review_all(case_id, data)
    response = client.patch(f'/cases/{case_id}/items/med-4', json={'review_status': 'confirmed', 'editor_save': True, 'fields': {'flags': ['handwritten']}})
    assert response.json()['items'][3]['review_status'] == 'edited'
    client.patch(f'/cases/{case_id}/items/med-4', json={'review_status': 'rejected'})
    assert client.post(f'/cases/{case_id}/approve').status_code == 200
    first = client.post(f'/cases/{case_id}/transfer')
    second = client.post(f'/cases/{case_id}/transfer')
    assert first.status_code == 202
    assert first.json()['intake_id'] == second.json()['intake_id']
    import time
    for _ in range(100):
        if client.get(f'/cases/{case_id}').json()['delivery_status']=='delivered':break
        time.sleep(.01)
    assert len(calls) == 1
    assert not folder.exists()
    # The shared physician session sees FHIR imports, never capture-memory cases.
    from app import workstation as ws
    monkeypatch.setattr(ws.FhirReader, '__init__', lambda self: None)
    monkeypatch.setattr(ws.FhirReader, 'search', lambda self, kind, **params: [])
    monkeypatch.setattr(ws.FhirReader, 'close', lambda self: None)
    assert client.get('/workstation/cases').json() == []
    transferred = client.get(f'/cases/{case_id}').json()
    assert transferred['status'] == 'transferred'
    assert transferred['delivery_status']=='delivered'
    assert client.post(f'/cases/{case_id}/submit-intake').json()['delivery_status']=='delivered'
    assert client.get(f'/cases/{case_id}').json()['version']==transferred['version']
    assert client.patch(f'/cases/{case_id}/items/med-1', json={'review_status': 'pending'}).status_code == 409


def test_edit_validation_and_evidence_preservation():
    case_id, data = processed()
    path = f'/cases/{case_id}/items/med-1'
    assert client.patch(path, json={'review_status': 'confirmed', 'fields': {'source': {'quote': 'changed'}}}).status_code == 422
    assert client.patch(path, json={'review_status': 'confirmed', 'fields': {'name': {'value': 'Test', 'state': 'invalid'}}}).status_code == 422
    response = client.patch(path, json={'review_status': 'confirmed', 'fields': {'name': {'value': 'Test', 'state': 'stated'}}})
    assert response.json()['items'][0]['review_status'] == 'edited'
    assert response.json()['items'][0]['source'] == data['items'][0]['source']
    assert response.json()['version'] == data['version'] + 1


def test_guards_and_upload_validation():
    assert client.get('/cases/missing').status_code == 404
    case_id = new_case()
    assert client.post(f'/cases/{case_id}/transfer').status_code == 409
    assert client.post(f'/cases/{case_id}/pages', files={'file': ('bad.png', b'not an image', 'image/png')}).status_code == 415


PNG = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aG1sAAAAASUVORK5CYII=')
JPEG = b'\xff\xd8\xfffictional-image'


def add_page(case_id, data=PNG, content_type='image/png', label=None):
    return client.post(f'/cases/{case_id}/pages', files={'file': ('page', data, content_type)}, data={'label': label} if label else {})


@pytest.mark.parametrize('content,content_type', [(PNG, 'image/png'), (JPEG, 'image/jpeg'), ((Path(__file__).resolve().parents[2] / 'fixtures/letters/letter_clean.pdf').read_bytes(), 'application/pdf')], ids=['png', 'jpeg', 'pdf'])
def test_upload_and_serve_page(content, content_type):
    case_id = new_case()
    response = add_page(case_id, content, content_type, 'Medication list')
    assert response.status_code == 200
    data = response.json()
    assert data['version'] == 2
    page = data['pages'][0]
    assert page['page_no'] == 1
    assert page['content_type'] == content_type
    assert page['label'] == 'Medication list'
    assert page['uploaded_at']
    image = client.get(f'/cases/{case_id}/pages/1/image')
    assert image.status_code == 200
    if content_type == 'application/pdf':
        assert image.content.startswith(b'\x89PNG')
        assert image.headers['content-type'] == 'image/png'
    else:
        assert image.content == content
        assert image.headers['content-type'] == content_type
    assert image.headers['cache-control'] == 'no-store'


def test_reject_wrong_type_and_too_large():
    case_id = new_case()
    assert add_page(case_id, b'GIF89a', 'image/gif').status_code == 415
    assert add_page(case_id, PNG, 'image/jpeg').status_code == 415
    too_large = add_page(case_id, PNG + b'x' * (15 * 1024 * 1024))
    assert too_large.status_code == 413
    assert '15 MB' in too_large.json()['detail']
    assert client.get(f'/cases/{case_id}').json()['version'] == 1
    assert add_page(case_id, label='Invalid').status_code == 422


def test_delete_renumbers_and_new_upload_does_not_overwrite():
    case_id = new_case()
    add_page(case_id, PNG + b'first')
    second = add_page(case_id, PNG + b'second').json()['pages'][1]
    response = client.delete(f'/cases/{case_id}/pages/1')
    assert response.status_code == 200
    assert response.json()['version'] == 4
    assert response.json()['pages'][0]['filename'] == second['filename']
    assert response.json()['pages'][0]['page_no'] == 1
    assert len(list(uploads[case_id].iterdir())) == 1
    add_page(case_id, PNG + b'third')
    assert client.get(f'/cases/{case_id}/pages/1/image').content == PNG + b'second'
    assert client.get(f'/cases/{case_id}/pages/2/image').content == PNG + b'third'


def test_order_and_labels():
    case_id = new_case()
    for suffix in [b'first', b'second', b'third']:
        add_page(case_id, PNG + suffix)
    response = client.put(f'/cases/{case_id}/pages/order', json={'order': [3, 1, 2]})
    assert response.status_code == 200
    assert response.json()['version'] == 5
    assert [p['page_no'] for p in response.json()['pages']] == [1, 2, 3]
    assert client.get(f'/cases/{case_id}/pages/1/image').content == PNG + b'third'
    assert client.get(f'/cases/{case_id}/pages/2/image').content == PNG + b'first'
    assert client.put(f'/cases/{case_id}/pages/order', json={'order': [1, 1, 2]}).status_code == 422
    assert client.put(f'/cases/{case_id}/pages/order', json={'order': [1, 2]}).status_code == 422
    labelled = client.patch(f'/cases/{case_id}/pages/1', json={'label': 'Lab report'})
    assert labelled.status_code == 200
    assert labelled.json()['pages'][0]['label'] == 'Lab report'
    assert labelled.json()['version'] == 6
    assert client.patch(f'/cases/{case_id}/pages/1', json={'label': None}).json()['pages'][0]['label'] is None


def test_page_changes_blocked_after_processing():
    case_id = new_case()
    add_page(case_id)
    client.post(f'/cases/{case_id}/process')
    version = client.get(f'/cases/{case_id}').json()['version']
    assert add_page(case_id).status_code == 409
    assert client.delete(f'/cases/{case_id}/pages/1').status_code == 409
    assert client.put(f'/cases/{case_id}/pages/order', json={'order': [1]}).status_code == 409
    assert client.patch(f'/cases/{case_id}/pages/1', json={'label': 'Other'}).status_code == 409
    assert client.get(f'/cases/{case_id}').json()['version'] == version
    assert client.get(f'/cases/{case_id}/pages/1/image').status_code == 200
