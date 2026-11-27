import base64
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
import httpx
import pytest
from fastapi.testclient import TestClient
from fastapi import HTTPException
from app.main import app, cases
from app import workstation as ws
from app.fhir.scan_metadata import PREFIX, transfer_system
from app.fhir.settings import get_config


@pytest.fixture
def hospital(monkeypatch):
    config = get_config()
    resources = [
        {'resourceType':'Patient','id':'101','name':[{'family':'FHIR Only','given':['Patient']}],'birthDate':'1958-03-14','identifier':[{'system':config['identifiers']['patient'],'value':'FHIR-123'}]},
        {'resourceType':'Practitioner','id':'201','name':[{'text':'Dr. FHIR Clinician'}]},
        {'resourceType':'Practitioner','id':'202','name':[{'text':'Maria Schmidt'}]},
        {'resourceType':'Encounter','id':'301','identifier':[{'system':config['identifiers']['encounter'],'value':'VISIT-FHIR'}]},
        {'resourceType':'Binary','id':'401','contentType':'application/pdf','data':base64.b64encode(b'%PDF-1.4\nfictional').decode()},
        {'resourceType':'DocumentReference','id':'501','status':'current','date':'2026-11-27T12:00:00Z','content':[{'attachment':{'contentType':'application/pdf','url':'Binary/401','title':'Original letter'}}]},
        {'resourceType':'Condition','id':'601','code':{'text':'V.a. Diabetes mellitus Typ 2','coding':[{'system':config['terminology']['icd_system'],'code':'E11.90','display':'German catalogue title','extension':[{'url':config['extensions']['diagnosis_certainty'],'valueCoding':{'code':'V'}}]}]},'note':[{'text':PREFIX+json.dumps({'page':2,'quote':'V.a. Diabetes mellitus Typ 2','certainty':'V'})}]},
        {'resourceType':'Medication','id':'701','code':{'text':'Ramipril 5 mg','coding':[{'system':config['terminology']['atc_system'],'code':'C09AA05'}]}},
        {'resourceType':'MedicationStatement','id':'801','status':'active','medicationReference':{'reference':'Medication/701'},'dosage':[{'text':'1-0-0','timing':{'repeat':{'when':['MORN']}},'doseAndRate':[{'doseQuantity':{'value':1,'unit':'Tablette'}}]}],'note':[{'text':PREFIX+json.dumps({'page':2,'quote':'Ramipril 5 mg 1-0-0','name':'Ramipril','strength':'5 mg'})}]},
        {'resourceType':'Provenance','id':'901','recorded':'2026-11-27T12:00:00Z','agent':[{'type':{'coding':[{'code':'enterer'}]},'who':{'reference':'Practitioner/202'}},{'type':{'coding':[{'code':'verifier'}]},'who':{'reference':'Practitioner/201'}}],'target':[{'reference':f'{kind}/{rid}'} for kind,rid in [('Binary','401'),('DocumentReference','501'),('Condition','601'),('Medication','701'),('MedicationStatement','801')]],'entity':[{'role':'source','what':{'reference':'DocumentReference/501'}}],'meta':{'tag':[{'system':transfer_system(config),'code':'transfer-fhir-only'}]}},
    ]
    store = {r['resourceType']+'/'+r['id']:r for r in resources}
    calls = []
    def handle(request):
        calls.append(request)
        path = request.url.path.removeprefix('/fhir/')
        if '/' in path:
            return httpx.Response(200,json=store[path]) if path in store else httpx.Response(404,json={'resourceType':'OperationOutcome'})
        matches = [deepcopy(r) for r in resources if r['resourceType']==path]
        if path=='MedicationStatement' and request.url.params.get('_include'):
            matches += [deepcopy(store['Medication/701'])]
        return httpx.Response(200,json={'resourceType':'Bundle','type':'searchset','entry':[{'resource':r} for r in matches]})
    def init(self):
        self.base = 'http://test-fhir/fhir'
        self.client = httpx.Client(transport=httpx.MockTransport(handle)); self.cache={}
    monkeypatch.setattr(ws.FhirReader,'__init__',init)
    ws.sessions.clear()
    client = TestClient(app,raise_server_exceptions=True)
    yield client, calls, store
    client.close()
    ws.sessions.clear()


@pytest.mark.parametrize('path',['/patients','/patients/101','/patients/101/conditions','/patients/101/medications','/patients/101/documents','/patients/101/imports','/documents/501/content','/resources/Condition/601','/patients/101/imports/901/bundle','/cases','/session'])
def test_every_receiving_read_requires_session(hospital,path):
    client,calls,_ = hospital
    calls.clear()
    assert client.get('/workstation'+path).status_code==401
    assert not calls


def test_demo_session_cookie_and_sign_out(hospital):
    client,_,_ = hospital
    assert client.get('/workstation/login').json()=={'login_url':'/login','shared_session':True}
    response=client.post('/auth/login',json={'username':'dr.demo','pin':'2222'})
    cookie=response.headers['set-cookie'].lower()
    assert 'httponly' in cookie and 'samesite=lax' in cookie
    assert client.get('/workstation/session').json()['practitioner']['name']=='Dr. Demo Clinician'
    assert client.post('/workstation/logout').status_code==200
    assert client.get('/auth/me').status_code==401


def test_session_expires(hospital):
    client,_,_ = hospital
    client.post('/auth/login',json={'username':'dr.demo','pin':'2222'})
    for entry in ws.sessions.values(): entry['expires']=datetime.now(timezone.utc)-timedelta(seconds=1)
    assert client.get('/workstation/patients').status_code==401


def test_patient_search_and_counts_come_from_fhir(hospital):
    client,calls,_ = hospital
    client.post('/auth/login',json={'username':'dr.demo','pin':'2222'}); cases.clear(); calls.clear()
    response=client.get('/workstation/patients',params={'q':'Patient','birth_date':'1958-03-14','patient_number':'FHIR-123'})
    assert response.status_code==200 and response.headers['cache-control']=='no-store'
    assert response.json()[0]['name']=='Patient FHIR Only'
    search=next(r for r in calls if r.url.path=='/fhir/Patient')
    assert search.url.params['name']=='Patient' and search.url.params['birthdate']=='1958-03-14'
    assert search.url.params['identifier'].endswith('|FHIR-123')
    data=client.get('/workstation/patients/101').json()
    assert data['case_numbers']==['VISIT-FHIR'] and data['counts']=={'Condition':1,'MedicationStatement':1,'DocumentReference':1}


def test_provenance_and_source_page_resolved_without_capture_memory(hospital):
    client,calls,_ = hospital
    client.post('/auth/login',json={'username':'dr.demo','pin':'2222'}); cases.clear(); calls.clear()
    condition=client.get('/workstation/patients/101/conditions').json()[0]
    assert condition['text']=='V.a. Diabetes mellitus Typ 2' and condition['certainty']=='V'
    assert condition['source']=={'captured_by':'Maria Schmidt','approved_by':'Dr. FHIR Clinician','confirmed_by':'Dr. FHIR Clinician','confirmed_at':'2026-11-27T12:00:00Z','received_at':'2026-11-27T12:00:00Z','transfer_id':'transfer-fhir-only','document_id':'501','page':2,'quote':'V.a. Diabetes mellitus Typ 2','imported':True}
    provenance=next(r for r in calls if r.url.path=='/fhir/Provenance')
    assert provenance.url.params['target']=='DocumentReference/501'
    medication=client.get('/workstation/patients/101/medications').json()[0]
    assert (medication['name'],medication['strength'],medication['schema'],medication['route'])==('Ramipril','5 mg','1-0-0',None)
    assert medication['timing']==[{'when':'MORN','value':1,'unit':'Tablette'}]
    assert medication['source']['page']==2 and medication['source']['quote']=='Ramipril 5 mg 1-0-0'
    search=next(r for r in calls if r.url.path=='/fhir/MedicationStatement')
    assert search.url.params['_include']=='MedicationStatement:medication'


def test_pdf_raw_json_and_bundle_are_read_from_fhir(hospital):
    client,_,_ = hospital
    client.post('/auth/login',json={'username':'dr.demo','pin':'2222'})
    response=client.get('/workstation/documents/501/content')
    assert response.content.startswith(b'%PDF-') and response.headers['content-type']=='application/pdf'
    assert response.headers['cache-control']=='no-store'
    assert client.get('/workstation/resources/Condition/601').json()['id']=='601'
    response=client.get('/workstation/patients/101/imports/901/bundle')
    assert response.status_code==200
    assert response.json()['identifier']['value']=='transfer-fhir-only'
    assert len(response.json()['entry'])==6
    assert client.get('/workstation/patients/101/imports/999/bundle').status_code==404


def test_no_source_is_fabricated_for_legacy_imports(hospital):
    client,_,store = hospital
    client.post('/auth/login',json={'username':'dr.demo','pin':'2222'})
    store['MedicationStatement/801']['note']=[]
    data=client.get('/workstation/patients/101/medications').json()[0]
    assert data['source']['quote'] is None and data['source']['page'] is None


def test_external_attachment_url_is_never_fetched(hospital):
    client,calls,store=hospital
    client.post('/auth/login',json={'username':'dr.demo','pin':'2222'});calls.clear()
    store['DocumentReference/501']['content'][0]['attachment']['url']='https://external.invalid/private.pdf'
    assert client.get('/workstation/documents/501/content').status_code==404
    assert all(r.url.host=='test-fhir' for r in calls)


def test_pagination_follows_same_server_and_deduplicates():
    calls=[]
    def handle(request):
        calls.append(request)
        if '_getpages' in request.url.params:
            return httpx.Response(200,json={'resourceType':'Bundle','entry':[{'resource':{'resourceType':'Patient','id':'2'}}]})
        return httpx.Response(200,json={'resourceType':'Bundle','entry':[{'resource':{'resourceType':'Patient','id':'1'}}],'link':[{'relation':'next','url':'http://test-fhir/fhir?_getpages=next'}]})
    reader=ws.FhirReader.__new__(ws.FhirReader);reader.base='http://test-fhir/fhir';reader.cache={};reader.client=httpx.Client(transport=httpx.MockTransport(handle))
    assert [r['id'] for r in reader.search('Patient')]==['1','2']
    reader.close()


def test_fhir_search_outcome_error_cannot_become_an_empty_chart():
    reader=ws.FhirReader.__new__(ws.FhirReader);reader.base='http://test-fhir/fhir';reader.cache={}
    reader.client=httpx.Client(transport=httpx.MockTransport(lambda request:httpx.Response(200,json={'resourceType':'Bundle','entry':[{'resource':{'resourceType':'OperationOutcome','issue':[{'severity':'error','code':'processing'}]}}]})))
    with pytest.raises(HTTPException) as error: reader.search('Condition')
    assert error.value.status_code==502
    reader.close()
