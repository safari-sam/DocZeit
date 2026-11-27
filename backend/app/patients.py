"""Patient selection is backed by FHIR; a selection is revalidated on case creation."""
from datetime import datetime
import re
from threading import Lock
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, uuid5
from fastapi import APIRouter, Depends, HTTPException
from .auth import current_user
from .fhir.settings import get_config
from .models import PatientCreate, SelectedPatient
from .fhir.client import seed_bundle, post_transaction
from .pipeline.clients import PipelineError
from .workstation import FhirReader, reader, human_name, name_search_value

router=APIRouter(prefix='/patients',tags=['Patient selection'],dependencies=[Depends(current_user)])
registration_lock=Lock()


@router.post('', response_model=SelectedPatient, status_code=201)
def create_patient(body: PatientCreate, fhir: FhirReader=Depends(reader)):
    config=get_config()
    systems=config['identifiers']
    registration_system=systems['patient']+'/registration'
    registration_id=str(body.request_id)
    patient_number=body.patient_number or 'PAT-'+body.request_id.hex[:16].upper()
    case_number=body.case_number or 'CASE-'+body.request_id.hex[:16].upper()
    with registration_lock:
        existing=fhir.search('Patient',_tag=registration_system+'|'+registration_id)
        if existing:
            p=next((r for r in existing if r['resourceType']=='Patient'),None)
            encounters=fhir.search('Encounter',_tag=registration_system+'|'+registration_id)
            e=next((r for r in encounters if r['resourceType']=='Encounter'),None)
            if p and e:
                result=selection(p,e,fhir)
                if result.name!=body.given_name+' '+body.family_name or result.birthDate!=body.birth_date.isoformat() or result.patient_number!=patient_number or result.case_number!=case_number or result.ward!=body.ward:
                    raise HTTPException(409,'This registration was already saved with different details. Start a new patient form or select the existing patient.')
                return result
            raise HTTPException(409,'This registration is incomplete. Refresh patient search before retrying.')
        if fhir.search('Patient',identifier=systems['patient']+'|'+patient_number):
            raise HTTPException(409,'That patient number already exists. Search for and select the existing patient, or use another number.')
        if fhir.search('Encounter',identifier=systems['encounter']+'|'+case_number):
            raise HTTPException(409,'That case number already exists. Use a different case number.')
        actor=current_user()
        patient={'id':patient_number,'name':body.given_name+' '+body.family_name,'given':body.given_name,'family':body.family_name,'birthDate':body.birth_date.isoformat(),'case_number':case_number,'ward':body.ward}
        bundle=seed_bundle({'patient':patient,'practitioner':{'id':actor.practitioner_id,'name':actor.display_name}},config)
        entries=[]
        patient_url='urn:uuid:'+str(uuid5(NAMESPACE_URL,registration_id+'/Patient'))
        for entry in bundle['entry']:
            resource=entry['resource']
            kind=resource['resourceType']
            if kind not in {'Patient','Encounter'}: continue
            resource['meta']['tag']=[{'system':registration_system,'code':registration_id}]
            if kind=='Encounter':resource['subject']={'reference':patient_url}
            identifier=resource['identifier'][0]
            entries.append({'fullUrl':patient_url if kind=='Patient' else 'urn:uuid:'+str(uuid5(NAMESPACE_URL,registration_id+'/Encounter')),
                            'resource':resource,'request':{'method':'POST','url':kind,'ifNoneExist':urlencode({'identifier':identifier['system']+'|'+identifier['value']})}})
        try:
            result=post_transaction({'resourceType':'Bundle','type':'transaction','entry':entries},config)
        except PipelineError:
            raise HTTPException(502,'The patient could not be saved to the FHIR server. Keep this form open and retry; the registration is protected against duplicate saves.') from None
        ids={r['resourceType']:r['id'] for r in result['created']}
        return selection(fhir.read('Patient',ids['Patient']),fhir.read('Encounter',ids['Encounter']),fhir)


def selection(patient,encounter,fhir):
    systems=get_config()['identifiers']
    number=next((i.get('value') for i in patient.get('identifier',[]) if i.get('system')==systems['patient']),None)
    case_number=next((i.get('value') for i in encounter.get('identifier',[]) if i.get('system')==systems['encounter']),None)
    if not number or not case_number or not patient.get('birthDate'): raise HTTPException(409,'This patient or encounter lacks the identifiers needed for capture')
    ward=next((l.get('location',{}).get('display') for l in encounter.get('location',[]) if l.get('location',{}).get('display')),None)
    return SelectedPatient(id=patient['id'],encounter_id=encounter['id'],patient_number=number,name=human_name(patient),birthDate=patient['birthDate'],case_number=case_number,ward=ward)


def selected_patient(patient_id,encounter_id):
    fhir=FhirReader()
    try:
        patient=fhir.read('Patient',patient_id)
        encounter=fhir.read('Encounter',encounter_id)
        if encounter.get('status') not in {'in-progress','arrived','triaged','onleave'}: raise HTTPException(409,'Select an active encounter for this patient')
        subject=encounter.get('subject',{})
        belongs=fhir.reference(subject,'Patient')==patient_id
        if not belongs:
            token=subject.get('identifier',{})
            belongs=any(i.get('system')==token.get('system') and i.get('value')==token.get('value') for i in patient.get('identifier',[]) if token.get('value'))
        if not belongs: raise HTTPException(409,'The selected encounter does not belong to the selected patient')
        return selection(patient,encounter,fhir)
    finally:fhir.close()


@router.get('/search')
def search(q: str='', fhir: FhirReader=Depends(reader)):
    q=q.strip()
    if len(q)>200: raise HTTPException(422,'Search text must be at most 200 characters')
    patients={}
    if not q:
        patients={r['id']:r for r in fhir.search('Patient') if r['resourceType']=='Patient'}
    elif re.fullmatch(r'\d{2}\.\d{2}\.\d{4}',q):
        try: dob=datetime.strptime(q,'%d.%m.%Y').date().isoformat()
        except ValueError: raise HTTPException(422,'Enter a valid birth date as dd.mm.yyyy') from None
        patients={r['id']:r for r in fhir.search('Patient',birthdate=dob) if r['resourceType']=='Patient'}
    else:
        for params in ({'name':name_search_value(q)},{'identifier':get_config()['identifiers']['patient']+'|'+q}):
            for p in fhir.search('Patient',**params):
                if p['resourceType']=='Patient':patients[p['id']]=p
        for encounter in fhir.search('Encounter',identifier=get_config()['identifiers']['encounter']+'|'+q):
            if encounter['resourceType']!='Encounter': continue
            pid=fhir.reference(encounter.get('subject',{}),'Patient')
            if pid: patients[pid]=fhir.read('Patient',pid)
    result=[]
    for patient in patients.values():
        for e in fhir.search('Encounter',patient=patient['id'],status='in-progress,arrived,triaged,onleave'):
            if e['resourceType']=='Encounter': result.append(selection(patient,e,fhir))
    return sorted(result,key=lambda p:(p.name,p.case_number))
