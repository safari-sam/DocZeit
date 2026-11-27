from copy import deepcopy
from datetime import date, timedelta
from uuid import uuid4
import pytest
from fastapi.testclient import TestClient
from app.main import app, cases
from app import auth, patients
from app.fhir.settings import get_config


@pytest.fixture
def registration(monkeypatch):
    class Directory:
        def __init__(self):self.resources={};self.sent=[]
        def close(self):pass
        def read(self,kind,rid):return deepcopy(self.resources[kind+'/'+rid])
        def search(self,kind,**params):
            result=[]
            for r in self.resources.values():
                if r['resourceType']!=kind:continue
                if '_tag' in params and not any(t['system']+'|'+t['code']==params['_tag'] for t in r.get('meta',{}).get('tag',[])):continue
                if 'identifier' in params and not any(i['system']+'|'+i['value']==params['identifier'] for i in r.get('identifier',[])):continue
                result.append(deepcopy(r))
            return result
        def reference(self,value,kind):
            ref=value.get('reference','')
            return ref.split('/')[1] if ref.startswith(kind+'/') else None
        def send(self,bundle,config):
            self.sent.append(deepcopy(bundle));ids={};created=[]
            for entry in bundle['entry']:
                resource=deepcopy(entry['resource']);kind=resource['resourceType'];rid=str(len(self.resources)+1)
                resource['id']=rid
                if kind=='Encounter':resource['subject']={'reference':ids[resource['subject']['reference']]}
                key=kind+'/'+rid;ids[entry['fullUrl']]=key;self.resources[key]=resource;created.append({'resourceType':kind,'id':rid})
            return {'created':created}
    directory=Directory()
    monkeypatch.setitem(app.dependency_overrides,patients.reader,lambda:directory)
    monkeypatch.setattr(patients,'post_transaction',directory.send)
    monkeypatch.setattr(patients,'FhirReader',lambda:directory)
    client=TestClient(app);auth.sessions.clear();cases.clear()
    yield client,directory
    client.close();auth.sessions.clear();cases.clear()


def details(**changes):return {'given_name':'Test Anna','family_name':'Example','birth_date':'1980-03-12','request_id':str(uuid4()),**changes}


@pytest.mark.parametrize('username,pin',[('mfa.demo','1111'),('dr.demo','2222')])
def test_create_patient_encounter_then_confirm_for_capture(registration,username,pin):
    client,directory=registration
    assert client.post('/patients',json=details()).status_code==401
    client.post('/auth/login',json={'username':username,'pin':pin})
    body=details(ward='Test ward')
    response=client.post('/patients',json=body)
    assert response.status_code==201
    selected=response.json()
    assert selected['name']=='Test Anna Example' and selected['birthDate']=='1980-03-12'
    assert selected['patient_number'].startswith('PAT-') and selected['case_number'].startswith('CASE-')
    assert selected['ward']=='Test ward'
    bundle=directory.sent[0]
    assert [e['resource']['resourceType'] for e in bundle['entry']]==['Patient','Encounter']
    assert all(e['request']['method']=='POST' and e['request']['ifNoneExist'] for e in bundle['entry'])
    case=client.post('/cases',json={'patient_id':selected['id'],'encounter_id':selected['encounter_id']})
    assert case.status_code==201 and case.json()['patient']==selected
    assert len(directory.sent)==1
    repeated=client.post('/patients',json=body)
    assert repeated.status_code==201 and repeated.json()==selected
    assert len(directory.sent)==1


def test_duplicate_numbers_are_not_overwritten(registration):
    client,directory=registration;client.post('/auth/login',json={'username':'mfa.demo','pin':'1111'})
    body=details(patient_number='PN-TEST',case_number='CASE-TEST')
    assert client.post('/patients',json=body).status_code==201
    assert client.post('/patients',json=details(patient_number='PN-TEST')).status_code==409
    assert client.post('/patients',json=details(case_number='CASE-TEST')).status_code==409
    assert client.post('/patients',json={**body,'given_name':'Changed'}).status_code==409
    assert len(directory.sent)==1


@pytest.mark.parametrize('changes',[{'given_name':' '},{'family_name':''},{'birth_date':'not-a-date'},{'birth_date':(date.today()+timedelta(days=2)).isoformat()},{'role':'physician'}])
def test_registration_validates_required_details(registration,changes):
    client,_=registration;client.post('/auth/login',json={'username':'mfa.demo','pin':'1111'})
    assert client.post('/patients',json=details(**changes)).status_code==422
