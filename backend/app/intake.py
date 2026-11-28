"""Stage 1: reviewed transcription in a standard R4 intake, never ISiK or terminology lookup."""
import base64
from datetime import datetime,timezone
from uuid import uuid5,NAMESPACE_URL
from urllib.parse import urlencode
from pydantic import Field
from .models import Model,Item,SelectedPatient,User,SecondReader
from .fhir.r4_base import reference,coding,stated,dosages
from .fhir.scan_metadata import source_note

POLICY_VERSION='transcription-review-v2'
STAGE_SYSTEM='https://clinical-capture.example/fhir/stage'
INTAKE_SYSTEM='https://clinical-capture.example/fhir/intake'
PAYLOAD_NAME='reviewed-transcription-v1'

class IntakePayload(Model):
    intake_id:str
    case_id:str
    patient:SelectedPatient
    captured_by:User
    confirmed_by:User
    captured_at:datetime
    confirmed_at:datetime
    document_date:str|None=None
    document_date_text:str|None=None
    stay_text:str|None=None
    items:list[Item]
    second_reader:SecondReader
    metrics:dict[str,float|None]=Field(default_factory=dict)
    page_metrics:dict[str,float|None]=Field(default_factory=dict)
    policy_version:str=POLICY_VERSION


def identity(case_id):return str(uuid5(NAMESPACE_URL,INTAKE_SYSTEM+'|'+case_id))
def stage(resource):return next((t.get('code') for t in resource.get('meta',{}).get('tag',[]) if t.get('system')==STAGE_SYSTEM),None)
def uid(intake_id,part):return 'urn:uuid:'+str(uuid5(NAMESPACE_URL,INTAKE_SYSTEM+'|'+intake_id+'|'+part))
def payload_from_case(case):
    return IntakePayload(intake_id=identity(case.id),case_id=case.id,patient=case.patient,captured_by=case.created_by,confirmed_by=case.approved_by or case.reviewed_by,captured_at=case.created_at,confirmed_at=case.approved_at or case.review_completed_at or datetime.now(timezone.utc),document_date=case.document_date,document_date_text=case.document_date_text,stay_text=case.stay_text,items=case.items,second_reader=case.second_reader,metrics=case.metrics,page_metrics=case.page_metrics)


def build_transaction(payload,pdf,config):
    """Only this background function assembles FHIR. Collection members aren't chart resources."""
    systems=config['identifiers'];iid=payload.intake_id;timestamp=payload.confirmed_at.isoformat()
    patient=reference('Patient',systems['patient'],payload.patient.patient_number)
    encounter=reference('Encounter',systems['encounter'],payload.patient.case_number)
    verifier=reference('Practitioner',systems['practitioner'],payload.confirmed_by.practitioner_id)
    enterer=reference('Practitioner',systems['practitioner'],payload.captured_by.practitioner_id)
    entries=[]
    def add(kind,part,resource):
        resource={'resourceType':kind,**resource}
        resource.setdefault('meta',{}).setdefault('tag',[]).append({'system':STAGE_SYSTEM,'code':'intake'})
        value=iid+'-'+part
        if kind in {'Binary','Provenance'}:
            resource['meta']['tag'].append({'system':INTAKE_SYSTEM,'code':value});condition=urlencode({'_tag':INTAKE_SYSTEM+'|'+value})
        else:
            resource['identifier']=({'system':INTAKE_SYSTEM,'value':value} if kind=='Bundle' else [{'system':INTAKE_SYSTEM,'value':value}]);condition=urlencode({'identifier':INTAKE_SYSTEM+'|'+value})
        url=uid(iid,part)
        entries.append({'fullUrl':url,'resource':resource,'request':{'method':'POST','url':kind,'ifNoneExist':condition}})
        return {'reference':url}
    binary=add('Binary','pdf',{'contentType':'application/pdf','securityContext':patient,'data':base64.b64encode(pdf).decode('ascii')})
    document=add('DocumentReference','document',{'status':'current','type':{'text':'Reviewed external document intake'},'subject':patient,'date':timestamp,'author':[verifier],'context':{'encounter':[encounter]},'content':[{'attachment':{'contentType':'application/pdf','url':binary['reference'],'title':'Original scanned document','size':len(pdf)}}]})
    content=[]
    for item in payload.items:
        if item.review_status not in {'confirmed','edited'}:continue
        if item.type=='diagnosis':
            code={'text':item.text.value} if item.text.value else {'extension':[{'url':config['extensions']['data_absent_reason'],'valueCode':'unknown'}]}
            original=item.icd.code if item.icd.source=='document' else item.icd10gm_suggestion.code if item.icd10gm_suggestion else None
            if original and original in item.source.quote:code['coding']=[{'system':config['terminology']['icd_system'],'code':original}]
            resource={'resourceType':'Condition','code':code,'subject':patient,'encounter':encounter,'verificationStatus':coding('http://terminology.hl7.org/CodeSystem/condition-ver-status',{'G':'confirmed','V':'provisional','A':'refuted','Z':'confirmed'}[item.certainty]),'note':[source_note(item)],'evidence':[{'detail':[document]}]}
            if item.certainty!='A':resource['clinicalStatus']=coding('http://terminology.hl7.org/CodeSystem/condition-clinical','resolved' if item.certainty=='Z' else 'active')
        else:
            resource={'resourceType':'MedicationStatement','medicationCodeableConcept':{'text':' '.join(v for v in (item.name.value,item.strength.value) if v) or 'Not stated'},'subject':patient,'context':encounter,'status':{'new':'active','changed':'active','unchanged':'active','stopped':'stopped','unknown':'unknown'}[item.med_status],'note':[source_note(item)],'informationSource':verifier,'derivedFrom':[document]}
            doses=dosages(item,config)
            if doses:resource['dosage']=doses
        from .fhir.r4_base import apply_item_date
        apply_item_date(resource,item)
        content.append({'fullUrl':uid(iid,'item-'+item.id),'resource':resource})
    content.append({'fullUrl':uid(iid,'payload'),'resource':{'resourceType':'Parameters','parameter':[{'name':PAYLOAD_NAME,'valueString':payload.model_dump_json()}]}})
    provenance={'resourceType':'Provenance','target':[{'reference':entry['fullUrl']} for entry in content],'recorded':timestamp,'policy':['https://clinical-capture.example/policies/'+payload.policy_version],'activity':{'text':'transcription confirmation'},'agent':[{'type':coding('http://terminology.hl7.org/CodeSystem/provenance-participant-type','enterer'),'who':enterer},{'type':coding('http://terminology.hl7.org/CodeSystem/provenance-participant-type','verifier'),'who':verifier}],'entity':[{'role':'source','what':document}],'reason':[{'text':'Second reader: '+payload.second_reader.status+'; findings: '+str(len(payload.second_reader.findings))}]}
    content.append({'fullUrl':uid(iid,'transcription-provenance'),'resource':provenance})
    collection=add('Bundle','content',{'type':'collection','timestamp':timestamp,'entry':content})
    task=add('Task','task',{'status':'requested','intent':'order','code':{'coding':[{'system':INTAKE_SYSTEM,'code':'code-and-import'}]},'for':patient,'focus':collection,'authoredOn':datetime.now(timezone.utc).isoformat(),'requester':verifier,'input':[{'type':{'text':'original-document'},'valueReference':document}]})
    add('Provenance','delivery-provenance',{**provenance,'target':[collection,document,task],'entity':[{'role':'source','what':document}]})
    return {'resourceType':'Bundle','type':'transaction','entry':entries}


def payload_from_collection(bundle):
    for entry in bundle.get('entry',[]):
        resource=entry.get('resource',{})
        if resource.get('resourceType')=='Parameters':
            for param in resource.get('parameter',[]):
                if param.get('name')==PAYLOAD_NAME:return IntakePayload.model_validate_json(param['valueString'])
    raise ValueError('The FHIR intake has no reviewed transcription payload')
