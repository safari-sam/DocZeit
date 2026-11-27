from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app import auth, patients
from app.main import app, cases
from app.demo import PATIENTS, USERS, seed_all
from app.fhir.client import seed_bundle
from app.fhir.settings import get_config
from app.models import SelectedPatient


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK', 'true')
    cases.clear()
    auth.sessions.clear()
    with TestClient(app) as test_client:
        yield test_client
    cases.clear()
    auth.sessions.clear()


@pytest.fixture
def selected_patient(monkeypatch):
    monkeypatch.setattr(patients, 'selected_patient', lambda patient_id, encounter_id: SelectedPatient(
        id=patient_id, encounter_id=encounter_id, patient_number='PN-1001',
        name='Erika Mustermann', birthDate='1958-03-14',
        case_number='FALL-26-0001', ward='Internal Medicine A',
    ))


def sign_in(client, username='mfa.demo', pin='1111'):
    response = client.post('/auth/login', json={'username': username, 'pin': pin})
    assert response.status_code == 200
    return response.json()


def new_case(client):
    response = client.post('/cases', json={'patient_id': 'pat-demo-1', 'encounter_id': 'enc-demo-1'})
    assert response.status_code == 201
    return response.json()


def test_case_requires_selected_patient_and_context_is_user_only(client, selected_patient):
    sign_in(client)
    assert client.post('/cases', json={}).status_code == 422
    user = client.get('/context').json()
    assert user == {'username': 'mfa.demo', 'display_name': 'Maria Schmidt', 'role': 'mfa', 'practitioner_id': 'prac-mfa-demo'}
    case = new_case(client)
    assert case['patient']['name'] == 'Erika Mustermann'
    assert case['patient_id'] == 'pat-demo-1' and case['encounter_id'] == 'enc-demo-1'


def test_medical_assistant_can_submit_but_cannot_review_or_transfer(client, selected_patient):
    sign_in(client)
    case = new_case(client)
    case_id = case['id']
    assert client.post(f'/cases/{case_id}/process').json()['status'] == 'review'
    item_id = cases[case_id].items[0].id
    assert client.post(f'/cases/{case_id}/identity/confirm').status_code == 403
    assert client.post(f'/cases/{case_id}/confirm-all', json={'item_ids': [item_id]}).status_code == 403
    assert client.patch(f'/cases/{case_id}/items/{item_id}', json={'review_status': 'rejected'}).status_code == 403
    assert client.post(f'/cases/{case_id}/approve').status_code == 403
    assert client.post(f'/cases/{case_id}/transfer').status_code == 403
    assert client.get('/queue').status_code == 403
    assert client.get('/workstation/patients').status_code == 403
    submitted = client.post(f'/cases/{case_id}/submit')
    assert submitted.status_code == 200
    assert submitted.json()['status'] == 'awaiting_review'
    assert submitted.json()['submitted_by']['username'] == 'mfa.demo'
    assert submitted.json()['audit_log'][-1]['by'] == 'mfa.demo'


def test_submitted_case_enters_queue_and_other_physician_is_read_only(client, selected_patient):
    sign_in(client)
    case_id = new_case(client)['id']
    client.post(f'/cases/{case_id}/process')
    assert client.post(f'/cases/{case_id}/submit').status_code == 200

    sign_in(client, 'dr.demo', '2222')
    queue = client.get('/queue')
    assert queue.status_code == 200
    assert [item['id'] for item in queue.json()] == [case_id]
    claimed = client.post(f'/cases/{case_id}/review/claim')
    assert claimed.status_code == 200 and claimed.json()['status'] == 'in_review'
    assert claimed.json()['reviewed_by']['username'] == 'dr.demo'

    sign_in(client, 'dr.second', '3333')
    assert client.get(f'/cases/{case_id}').status_code == 200
    assert client.post(f'/cases/{case_id}/review/claim').status_code == 409
    assert client.patch(f'/cases/{case_id}/items/med-1', json={'review_status': 'confirmed'}).status_code == 409


def test_invalid_status_transitions_return_clear_conflicts(client, selected_patient):
    sign_in(client, 'dr.demo', '2222')
    case_id = new_case(client)['id']
    response = client.post(f'/cases/{case_id}/submit')
    assert response.status_code == 409
    assert 'Expected: review' in response.json()['detail']
    response = client.post(f'/cases/{case_id}/approve')
    assert response.status_code == 409
    assert 'Expected: review, in_review' in response.json()['detail']
    response = client.post(f'/cases/{case_id}/transfer')
    assert response.status_code == 409
    assert 'Expected: approved, transferred' in response.json()['detail']


class PatientDirectory:
    def __init__(self):
        config = get_config()
        patients_data = [
            ('101', 'Erika', 'Mustermann', '1958-03-14', 'PN-1001', 'FALL-26-0001', 'Internal Medicine A'),
            ('102', 'Max', 'Mustermann', '1961-07-02', 'PN-1002', 'FALL-26-0002', 'Cardiology'),
            ('103', 'Erika', 'Musterfrau', '1960-11-21', 'PN-1003', 'FALL-26-0003', 'Internal Medicine B'),
        ]
        self.resources = {}
        self.patient_resources = []
        self.encounter_resources = []
        for pid, given, family, dob, number, case_number, ward in patients_data:
            patient = {'resourceType': 'Patient', 'id': pid, 'name': [{'use': 'official', 'given': [given], 'family': family}],
                       'birthDate': dob, 'identifier': [{'system': config['identifiers']['patient'], 'value': number}]}
            encounter = {'resourceType': 'Encounter', 'id': 'enc-' + pid, 'status': 'in-progress',
                         'subject': {'reference': 'Patient/' + pid},
                         'identifier': [{'system': config['identifiers']['encounter'], 'value': case_number}],
                         'location': [{'location': {'display': ward}}]}
            self.patient_resources.append(patient)
            self.encounter_resources.append(encounter)
            self.resources['Patient/' + pid] = patient
            self.resources['Encounter/enc-' + pid] = encounter

    def read(self, kind, resource_id):
        return self.resources[f'{kind}/{resource_id}']

    @staticmethod
    def reference(value, kind):
        ref = value.get('reference', '') if isinstance(value, dict) else value
        prefix = kind + '/'
        return ref[len(prefix):] if ref.startswith(prefix) else None

    def search(self, kind, **params):
        if kind == 'Patient':
            rows = self.patient_resources
            if params.get('name'):
                queries = params['name'] if isinstance(params['name'],list) else [params['name']]
                rows = [p for p in rows if all(query.casefold() in ' '.join(p['name'][0]['given'] + [p['name'][0]['family']]).casefold() for query in queries)]
            if params.get('birthdate'):
                rows = [p for p in rows if p['birthDate'] == params['birthdate']]
            if params.get('identifier'):
                _, value = params['identifier'].split('|', 1)
                rows = [p for p in rows if p['identifier'][0]['value'] == value]
            return rows
        rows = self.encounter_resources
        if params.get('patient'):
            rows = [e for e in rows if e['subject']['reference'] == 'Patient/' + params['patient']]
        if params.get('identifier'):
            _, value = params['identifier'].split('|', 1)
            rows = [e for e in rows if e['identifier'][0]['value'] == value]
        return rows


def test_patient_search_matches_name_birth_date_patient_and_case_number(client, monkeypatch):
    sign_in(client)
    directory = PatientDirectory()
    monkeypatch.setitem(app.dependency_overrides, patients.reader, lambda: directory)
    result = client.get('/patients/search', params={'q': 'Mustermann'}).json()
    assert {row['name'] for row in result} == {'Erika Mustermann', 'Max Mustermann'}
    for name in ('Erika Mustermann','Mustermann, Erika'):
        result=client.get('/patients/search',params={'q':name}).json()
        assert [row['name'] for row in result]==['Erika Mustermann']
    result = client.get('/patients/search', params={'q': '14.03.1958'}).json()
    assert [(row['name'], row['birthDate']) for row in result] == [('Erika Mustermann', '1958-03-14')]
    result = client.get('/patients/search', params={'q': 'PN-1003'}).json()
    assert [row['name'] for row in result] == ['Erika Musterfrau']
    result = client.get('/patients/search', params={'q': 'FALL-26-0002'}).json()
    assert [(row['name'], row['case_number'], row['ward']) for row in result] == [('Max Mustermann', 'FALL-26-0002', 'Cardiology')]


def test_session_expiration_invalidates_auth_me(client):
    sign_in(client)
    token = client.cookies.get(auth.COOKIE)
    auth.sessions[token]['expires'] = datetime.now(timezone.utc) - timedelta(seconds=1)
    assert client.get('/auth/me').status_code == 401


def test_passive_reads_do_not_extend_idle_time_but_activity_does(client,monkeypatch):
    clock=[datetime(2026,11,27,10,tzinfo=timezone.utc)]
    monkeypatch.setattr(auth,'utcnow',lambda:clock[0])
    initial=sign_in(client)
    original=datetime.fromisoformat(initial['expires_at'])
    assert original-clock[0]==timedelta(minutes=30)
    clock[0]+=timedelta(minutes=29)
    assert client.get('/auth/me').json()['expires_at']==initial['expires_at']
    assert client.get('/cases?view=drafts').status_code==200
    assert client.get('/auth/me').json()['expires_at']==initial['expires_at']
    renewed=client.post('/auth/activity').json()
    assert datetime.fromisoformat(renewed['expires_at'])==clock[0]+timedelta(minutes=30)
    clock[0]+=timedelta(minutes=30)
    assert client.get('/auth/me').status_code==401


def test_review_reads_renew_the_lease_and_previous_owner_cannot_edit_after_takeover(client,selected_patient,monkeypatch):
    import importlib
    main=importlib.import_module('app.main')
    clock=[datetime(2026,11,27,10,tzinfo=timezone.utc)]
    monkeypatch.setattr(main,'now',lambda:clock[0])
    sign_in(client)
    cid=new_case(client)['id']
    client.post(f'/cases/{cid}/process')
    client.post(f'/cases/{cid}/submit')
    sign_in(client,'dr.demo','2222')
    assert client.post(f'/cases/{cid}/review/claim').status_code==200
    clock[0]+=timedelta(seconds=60)
    renewed=client.get(f'/cases/{cid}').json()
    deadline=datetime.fromisoformat(renewed['review_lock_expires_at'])
    assert deadline==clock[0]+timedelta(minutes=2)
    sign_in(client,'dr.second','3333')
    clock[0]=deadline-timedelta(seconds=1)
    assert client.post(f'/cases/{cid}/review/claim').status_code==409
    clock[0]=deadline+timedelta(seconds=1)
    assert client.post(f'/cases/{cid}/review/claim').status_code==200
    sign_in(client,'dr.demo','2222')
    assert client.patch(f'/cases/{cid}/items/med-1',json={'review_status':'confirmed'}).status_code==409


def test_demo_seed_sends_six_patients_and_all_three_practitioners(monkeypatch):
    sent = []
    monkeypatch.setattr('app.fhir.client.seed_context', lambda context, config: sent.append(context))
    seed_all(get_config())
    assert {context['patient']['id'] for context in sent} == {patient['id'] for patient in PATIENTS}
    assert {context['practitioner']['id'] for context in sent} == {user['practitioner_id'] for user in USERS.values()}
    for patient in PATIENTS:
        bundle = seed_bundle({'patient': patient, 'practitioner': {'id': 'prac-demo-1', 'name': 'Dr. Demo Clinician'}}, get_config())
        resources = [entry['resource'] for entry in bundle['entry']]
        seeded_patient = next(resource for resource in resources if resource['resourceType'] == 'Patient')
        encounter = next(resource for resource in resources if resource['resourceType'] == 'Encounter')
        practitioner = next(resource for resource in resources if resource['resourceType'] == 'Practitioner')
        assert seeded_patient['birthDate'] == patient['birthDate']
        assert seeded_patient['identifier'][0]['value'] == patient['id']
        assert encounter['status'] == 'in-progress'
        assert encounter['identifier'][0]['value'] == patient['case_number']
        assert encounter['location'][0]['location']['display'] == patient['ward']
        assert practitioner['identifier'][0]['value'] == 'prac-demo-1'
