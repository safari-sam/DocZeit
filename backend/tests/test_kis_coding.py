from copy import deepcopy
from datetime import datetime,timezone
import base64,json
from types import SimpleNamespace as NS
import pytest
from fastapi import HTTPException
from app import kis_coding as coding,intake
from app.models import User,SelectedPatient,SecondReader
from app.fhir.settings import get_config
from pydantic import TypeAdapter,ValidationError
from app.models import Item
from pathlib import Path

@pytest.fixture
def stored(monkeypatch):
    items=TypeAdapter(list[Item]).validate_python(json.loads((Path(__file__).resolve().parents[2]/'fixtures/sample_extraction.json').read_text(encoding='utf-8')))
    for i in items:i.review_status='rejected' if any(f.startswith('block:') for f in i.flags) else 'confirmed'
    user=User(username='dr.demo',display_name='Dr Demo',role='physician',practitioner_id='prac-demo-1')
    payload=intake.IntakePayload(intake_id='test-intake',case_id='case',patient=SelectedPatient(id='p1',encounter_id='e1',patient_number='number1',name='Fictional Patient',birthDate='1958-03-14',case_number='case1'),captured_by=user,confirmed_by=user,captured_at=datetime.now(timezone.utc),confirmed_at=datetime.now(timezone.utc),items=items,second_reader=SecondReader())
    tx=intake.build_transaction(payload,b'%PDF-1.4 fictional',get_config())
    collection=next(e['resource'] for e in tx['entry'] if e['resource']['resourceType']=='Bundle')
    doc={'resourceType':'DocumentReference','id':'doc1','content':[{'attachment':{'url':'Binary/pdf1'}}]}
    task={'resourceType':'Task','id':'t1','meta':{'versionId':'2','tag':[{'system':intake.STAGE_SYSTEM,'code':'intake'}]},'status':'requested','code':{'coding':[{'code':'code-and-import'}]},'focus':{'reference':'Bundle/b1'},'for':{'reference':'Patient/p1'},'input':[{'type':{'text':'original-document'},'valueReference':{'reference':'DocumentReference/doc1'}}]}
    class Fhir:
        base='http://test/fhir'
        def read(self,kind,id):return {('Task','t1'):task,('Bundle','b1'):collection,('DocumentReference','doc1'):doc,('Binary','pdf1'):{'resourceType':'Binary','data':base64.b64encode(b'%PDF-1.4 fictional').decode()}}[(kind,id)]
        def reference(self,ref,kind):
            value=ref.get('reference','') if isinstance(ref,dict) else ref
            return value.split('/')[1] if value.startswith(kind+'/') else None
        def update(self,kind,id,value,version):task.clear();task.update(value)
    def mcp(calls):
        result=[]
        for name,args in calls:
            if name=='catalogue_info':result.append({'icd10gm':{'version':'2026','demo_subset':True},'atc':{'version':'2026','demo_subset':True}})
            elif name.startswith('validate_'):result.append({'valid':args['code'] in {'E11.90','C09AA05'}})
            elif name=='get_icd10gm':result.append({'code':args['code'],'display':'Verified catalogue title','demo_subset':True})
            else:result.append([])
        return result
    monkeypatch.setattr(coding.terminology,'batch',mcp)
    return task,payload,user,Fhir()

def test_codes_cannot_change_transcription_and_are_validated_via_mcp(stored):
    task,payload,user,fhir=stored;before=payload.model_dump()
    with pytest.raises(ValidationError):coding.CodesBody.model_validate({'choices':{},'text':'changed'})
    with pytest.raises(HTTPException) as exc:coding.save_choices(task,payload,coding.CodesBody(choices={payload.items[0].id:'INVALID'}),fhir)
    assert exc.value.status_code==422
    choices={i.id:None for i in payload.items if i.review_status!='rejected'}
    coding.save_choices(task,payload,coding.CodesBody(choices=choices),fhir)
    assert coding.choices_from(task)==choices and payload.model_dump()==before

def test_finalise_validates_posts_atomically_and_completes_task(stored,monkeypatch):
    task,payload,user,fhir=stored;before=payload.model_dump();posted=[]
    choices={i.id:None for i in payload.items if i.review_status!='rejected'}
    dx=next(i for i in payload.items if i.type=='diagnosis');choices[dx.id]='E11.90'
    coding.save_choices(task,payload,coding.CodesBody(choices=choices),fhir)
    monkeypatch.setattr(coding.service,'validate',lambda bundle:{'errors':{'count':0},'warnings':{'count':1},'complete':True})
    def send(bundle):
        posted.append(bundle)
        updated=next(e for e in bundle['entry'] if e['resource']['resourceType']=='Task')
        assert updated['request']['ifMatch']=='W/"2"'
        task.update(updated['resource'])
        return {'created':[]}
    monkeypatch.setattr(coding.service,'send',send)
    assert coding.finalise(task,payload,user,fhir)['status']=='completed'
    assert task['status']=='completed' and task['output']
    assert payload.model_dump()==before
    resources=[e['resource'] for e in posted[0]['entry']]
    condition=next(r for r in resources if r['resourceType']=='Condition')
    assert condition['code']['text']==dx.text.value and condition['code']['coding'][0]['code']=='E11.90'
    provenance=next(r for r in resources if r['resourceType']=='Provenance')
    assert provenance['activity']['coding'][0]['code']=='coding'
    assert provenance['policy']
    assert coding.finalise(task,payload,user,fhir)['status']=='completed' and len(posted)==1

def test_validation_error_keeps_task_open(stored,monkeypatch):
    task,payload,user,fhir=stored
    coding.save_choices(task,payload,coding.CodesBody(choices={i.id:None for i in payload.items if i.review_status!='rejected'}),fhir)
    monkeypatch.setattr(coding.service,'validate',lambda _:{'errors':{'count':1},'complete':True})
    with pytest.raises(HTTPException) as exc:coding.finalise(task,payload,user,fhir)
    assert exc.value.status_code==409 and task['status']=='requested'

def test_only_configured_roles_can_finalise(stored,monkeypatch):
    _,_,user,_=stored
    coding.require_coder(user)
    mfa=user.model_copy(update={'role':'mfa'})
    with pytest.raises(HTTPException):coding.require_coder(mfa)
    monkeypatch.setenv('KIS_CODING_ROLES','physician,coder')
    coding.require_coder(user.model_copy(update={'role':'coder'}))

def test_diagnosis_suggestions_are_batched_and_reject_out_of_candidate_codes(stored,monkeypatch):
    _,payload,_,_=stored
    calls=[]
    def create(**kwargs):
        calls.append(kwargs)
        ids=list(kwargs['response_format']['json_schema']['schema']['properties'])
        return NS(choices=[NS(finish_reason='stop',message=NS(content=json.dumps(dict.fromkeys(ids,'INVALID'))))])
    client=NS(chat=NS(completions=NS(create=create)),close=lambda:None)
    monkeypatch.setenv('DEMO_FALLBACK','false');monkeypatch.setattr(coding,'make_llm_client',lambda _:client)
    candidates={i.id:[{'code':'E11.90','display':'Catalogue'}] for i in payload.items if i.type=='diagnosis'}
    selected,message=coding.batch_choices(payload,candidates)
    assert len(calls)==1 and message and all(v is None for v in selected.values())
