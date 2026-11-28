"""Receiving workstation. Clinical reads come exclusively from HAPI, never capture state."""
import base64
import json
from datetime import datetime, timedelta, timezone
from io import BytesIO
import re
import secrets
from threading import Lock
from urllib.parse import urljoin, urlparse
import httpx
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.responses import StreamingResponse
from .auth import physician, Login, login as shared_login, logout as shared_logout
from . import auth
from .intake import stage
from . import kis_coding
from .fhir.settings import get_config
from .fhir.scan_metadata import read_source, transfer_system
from .pipeline.clients import quiet_sdks

router = APIRouter(prefix='/workstation', tags=['Receiving workstation'])
COOKIE = auth.COOKIE
sessions = auth.sessions
session_lock = auth.session_lock
RESOURCE_TYPES = {'Patient','Practitioner','Encounter','Condition','Medication','MedicationStatement','DocumentReference','Binary','Provenance','Task','Bundle'}
ID = re.compile(r'^[A-Za-z0-9\-.]{1,64}$')


def check_id(value):
    if not ID.fullmatch(value): raise HTTPException(422, 'Invalid FHIR resource ID')
    return value


class FhirReader:
    def __init__(self):
        quiet_sdks()
        self.base = get_config()['fhir_base_url'].rstrip('/')
        self.client = httpx.Client(timeout=30, trust_env=False, headers={'Accept':'application/fhir+json','Cache-Control':'no-cache'})
        self.cache = {}

    def close(self): self.client.close()

    def get(self, path, params=None):
        url = self.base + '/' + path.lstrip('/')
        try:
            response = self.client.get(url, params=params)
            if response.status_code == 404: raise HTTPException(404, 'The requested FHIR resource was not found')
            response.raise_for_status()
            data = response.json()
            if not isinstance(data, dict): raise ValueError()
            return data
        except HTTPException: raise
        except Exception: raise HTTPException(502, 'The test FHIR server is unavailable or returned an invalid response. Retry shortly.') from None

    def read(self, kind, resource_id):
        if kind not in RESOURCE_TYPES: raise HTTPException(422, 'Unsupported FHIR resource type')
        key = kind + '/' + check_id(resource_id)
        if key not in self.cache:
            resource = self.get(key)
            if resource.get('resourceType') != kind: raise HTTPException(502, 'FHIR resource type did not match the request')
            self.cache[key] = resource
        return self.cache[key]

    def update(self,kind,resource_id,resource,version):
        check_id(resource_id)
        try:
            response=self.client.put(self.base+'/'+kind+'/'+resource_id,json=resource,headers={'Content-Type':'application/fhir+json','If-Match':'W/"'+str(version)+'"'})
            if response.status_code in {409,412}:raise HTTPException(409,'The intake changed. Reload it before saving.')
            response.raise_for_status()
            value=response.json();self.cache[kind+'/'+resource_id]=value
            return value
        except HTTPException:raise
        except Exception:raise HTTPException(502,'The FHIR update failed. The intake is still open.') from None

    def reference(self, reference, expected):
        value = reference.get('reference', '') if isinstance(reference, dict) else reference
        if value.startswith(self.base + '/'): value = value[len(self.base)+1:]
        if not re.fullmatch(expected + r'/[A-Za-z0-9\-.]{1,64}(?:/_history/[A-Za-z0-9\-.]{1,64})?', value):
            return None
        return value.split('/')[1]

    def search(self, kind, **params):
        data = self.get(kind, {'_count':200, **params})
        resources, seen = {}, set()
        while True:
            if data.get('resourceType') != 'Bundle': raise HTTPException(502, 'FHIR search did not return a Bundle')
            for entry in data.get('entry', []):
                resource = entry.get('resource', {})
                if resource.get('resourceType') == 'OperationOutcome' and any(issue.get('severity') in {'fatal','error'} for issue in resource.get('issue',[])):
                    raise HTTPException(502, 'The FHIR search reported an error; incomplete results were not displayed')
                if resource.get('resourceType') in RESOURCE_TYPES and resource.get('id'):
                    key = resource['resourceType'] + '/' + resource['id']
                    resources[key] = resource; self.cache[key] = resource
            next_url = next((link['url'] for link in data.get('link', []) if link.get('relation') == 'next'), None)
            if not next_url: break
            absolute = urljoin(self.base + '/', next_url)
            destination, origin = urlparse(absolute), urlparse(self.base)
            if (destination.scheme,destination.netloc) != (origin.scheme,origin.netloc) or not (destination.path == origin.path or destination.path.startswith(origin.path + '/')) or absolute in seen or len(seen) >= 50:
                raise HTTPException(502, 'FHIR pagination could not be completed safely; results were not truncated')
            seen.add(absolute)
            try:
                response = self.client.get(absolute); response.raise_for_status(); data = response.json()
            except Exception: raise HTTPException(502, 'FHIR search pagination failed. Retry shortly.') from None
        return list(resources.values())


def reader():
    result = FhirReader()
    try: yield result
    finally: result.close()


def session(response: Response):
    response.headers['Cache-Control']='no-store'
    user=physician()
    return {'id':user.practitioner_id,'name':user.display_name}


def document_session():
    user=auth.current_user()
    if user.role!='physician':kis_coding.require_coder(user)
    return user


def human_name(resource):
    name = next((n for n in resource.get('name', []) if n.get('use') == 'official'), next(iter(resource.get('name', [])), {}))
    return name.get('text') or ' '.join([*name.get('prefix', []), *name.get('given', []), name.get('family', '')]).strip() or 'Not stated'


def name_search_value(value):
    """Repeated FHIR name parameters match given/family components with AND."""
    parts=value.replace(',',' ').split()
    return parts if len(parts)>1 else value.strip()


@router.get('/login')
def login_details():
    return {'login_url':'/login','shared_session':True}


@router.post('/login')
def login(body: Login,request: Request,response: Response):
    from .demo import USERS
    user=USERS.get(body.username)
    if user and user['role']!='physician': raise HTTPException(403,'The receiving workstation is physician-only')
    return shared_login(body,request,response)


@router.get('/session')
def current_session(practitioner=Depends(session)):
    return {'practitioner':practitioner}


@router.post('/logout')
def logout(request: Request,response: Response,practitioner=Depends(session)):
    return shared_logout(request,response)


def patient_view(resource, fhir):
    systems = get_config()['identifiers']
    encounters = fhir.search('Encounter', patient=resource['id'])
    number = next((i.get('value') for i in resource.get('identifier',[]) if i.get('system') == systems['patient']), None)
    cases = [i['value'] for e in encounters for i in e.get('identifier',[]) if i.get('system') == systems['encounter'] and i.get('value')]
    return {'id':resource['id'],'name':human_name(resource),'birth_date':resource.get('birthDate'), 'patient_number':number,'case_numbers':list(dict.fromkeys(cases))}


def documents_for(pid, fhir):
    return [r for r in fhir.search('DocumentReference', patient=check_id(pid)) if r['resourceType'] == 'DocumentReference' and stage(r)!='intake']


def imports_for(documents, fhir):
    provenances = {}
    # Provenance has no patient search parameter in R4: follow the patient's document targets.
    for start in range(0,len(documents),50):
        refs = ','.join('DocumentReference/' + d['id'] for d in documents[start:start+50])
        for p in fhir.search('Provenance',target=refs):
            if p['resourceType'] == 'Provenance': provenances[p['id']] = p
    result = []
    for provenance in provenances.values():
        who = next((a.get('who',{}) for a in provenance.get('agent',[]) if any(c.get('code') == 'verifier' for c in a.get('type',{}).get('coding',[]))), next((a.get('who',{}) for a in provenance.get('agent',[])),{}))
        practitioner_id = fhir.reference(who,'Practitioner')
        name = human_name(fhir.read('Practitioner',practitioner_id)) if practitioner_id else who.get('display')
        captured_who=next((a.get('who',{}) for a in provenance.get('agent',[]) if any(c.get('code')=='enterer' for c in a.get('type',{}).get('coding',[]))),{})
        captured_id=fhir.reference(captured_who,'Practitioner')
        captured_by=human_name(fhir.read('Practitioner',captured_id)) if captured_id else captured_who.get('display')
        tag = next((t for t in provenance.get('meta',{}).get('tag',[]) if t.get('system') == transfer_system(get_config())), None)
        targets = [t.get('reference','') for t in provenance.get('target',[])]
        document_id = next((fhir.reference(e.get('what',{}),'DocumentReference') for e in provenance.get('entity',[]) if e.get('role') == 'source'), None)
        result.append({'id':provenance['id'],'transfer_id':tag['code'] if tag else 'FHIR-Provenance-' + provenance['id'],
                       'captured_by':captured_by,'approved_by':name,'confirmed_by':name,'confirmed_at':provenance.get('recorded'),'document_id':document_id,
                       'received_at':provenance.get('meta',{}).get('lastUpdated') or provenance.get('recorded'),
                       'resource_count':len(targets)+1,'counts':{kind:sum(fhir.reference(t,kind) is not None for t in targets) for kind in ('Condition','MedicationStatement','DocumentReference')},
                       'targets':targets})
    return sorted(result,key=lambda entry:entry['received_at'] or '',reverse=True)


def source_for(resource, imports, fhir):
    imported = next((i for i in imports if any(fhir.reference(t,resource['resourceType']) == resource['id'] for t in i['targets'])), None)
    metadata = read_source(resource)
    page = metadata.get('page')
    if not isinstance(page,int) or isinstance(page,bool) or page < 1: page = None
    if page is None:
        for note in resource.get('note',[]):
            legacy = re.fullmatch(r'Source: original external letter, page (\d+)\.',note.get('text',''))
            if legacy: page = int(legacy[1]); break
    return {'captured_by':imported['captured_by'] if imported else None,'approved_by':imported['approved_by'] if imported else None,'confirmed_by':imported['confirmed_by'] if imported else None,'confirmed_at':metadata.get('transcription_confirmed_at') or (imported['confirmed_at'] if imported else None),
            'received_at':imported['received_at'] if imported else None,
            'transfer_id':imported['transfer_id'] if imported else None,'document_id':imported['document_id'] if imported else None,
            'page':page, 'quote':metadata.get('quote') if isinstance(metadata.get('quote'),str) else None, 'imported':imported is not None}


@router.get('/patients', dependencies=[Depends(session)])
def patients(q: str = '', birth_date: str = '', patient_number: str = '', fhir: FhirReader = Depends(reader)):
    params = {}
    if len(q) > 200 or len(patient_number) > 200: raise HTTPException(422,'Search text is too long')
    if q.strip(): params['name'] = name_search_value(q)
    if birth_date:
        if not re.fullmatch(r'\d{4}-\d{2}-\d{2}',birth_date): raise HTTPException(422,'Use YYYY-MM-DD for birth date')
        params['birthdate'] = birth_date
    if patient_number: params['identifier'] = get_config()['identifiers']['patient'] + '|' + patient_number
    return [patient_view(r,fhir) for r in fhir.search('Patient',**params) if r['resourceType'] == 'Patient']


@router.get('/patients/{pid}', dependencies=[Depends(session)])
def patient(pid: str, fhir: FhirReader = Depends(reader)):
    result = patient_view(fhir.read('Patient',pid),fhir)
    result['counts'] = {kind:len([r for r in fhir.search(kind,patient=pid) if r['resourceType'] == kind and stage(r)!='intake']) for kind in ('Condition','MedicationStatement','DocumentReference')}
    result['awaiting_coding']=len(intake_tasks(fhir,pid))
    return result


@router.get('/patients/{pid}/conditions', dependencies=[Depends(session)])
def conditions(pid: str, fhir: FhirReader = Depends(reader)):
    fhir.read('Patient',pid)
    imports = imports_for(documents_for(pid,fhir),fhir)
    result = []
    for r in fhir.search('Condition',patient=pid):
        if r['resourceType'] != 'Condition' or stage(r)=='intake': continue
        code = next((c for c in r.get('code',{}).get('coding',[]) if c.get('system') == get_config()['terminology']['icd_system']),{})
        certainty = next((e.get('valueCoding',{}).get('code') for e in code.get('extension',[]) if e.get('url') == get_config()['extensions']['diagnosis_certainty']),None)
        certainty = certainty or read_source(r).get('certainty')
        result.append({'id':r['id'],'resource_type':'Condition','text':r.get('code',{}).get('text'),'code':code.get('code'),'display':code.get('display'),
                       'certainty':certainty,'source':source_for(r,imports,fhir)})
    return result


@router.get('/patients/{pid}/medications', dependencies=[Depends(session)])
def medications(pid: str, fhir: FhirReader = Depends(reader)):
    fhir.read('Patient',pid)
    imports = imports_for(documents_for(pid,fhir),fhir)
    resources = fhir.search('MedicationStatement',patient=pid,_include='MedicationStatement:medication')
    result = []
    for r in resources:
        if r['resourceType'] != 'MedicationStatement' or stage(r)=='intake': continue
        med_id = fhir.reference(r.get('medicationReference',{}),'Medication')
        med = fhir.read('Medication',med_id) if med_id else {}
        code = med.get('code',r.get('medicationCodeableConcept',{}))
        metadata = read_source(r)
        dosage = r.get('dosage',[])
        timing = []
        for dose in dosage:
            quantity = next((v.get('doseQuantity') for v in dose.get('doseAndRate',[]) if v.get('doseQuantity')),None)
            for event in dose.get('timing',{}).get('repeat',{}).get('when',[]):
                if quantity: timing.append({'when':event,'value':quantity.get('value'),'unit':quantity.get('unit')})
        result.append({'id':r['id'],'resource_type':'MedicationStatement','name':metadata.get('name',code.get('text')),'strength':metadata.get('strength'),
                       'schema':next((d['text'] for d in dosage if d.get('text')),None),'timing':timing,
                       'route':next((d.get('route',{}).get('text') for d in dosage if d.get('route',{}).get('text')),None),
                       'status':r.get('status'),'atc':next((c.get('code') for c in code.get('coding',[]) if c.get('system') == get_config()['terminology']['atc_system']),None),
                       'source':source_for(r,imports,fhir)})
    return result


@router.get('/patients/{pid}/documents', dependencies=[Depends(session)])
def documents(pid: str, fhir: FhirReader = Depends(reader)):
    fhir.read('Patient',pid)
    docs = documents_for(pid,fhir)
    imports = imports_for(docs,fhir)
    return [{'id':d['id'],'resource_type':'DocumentReference','title':next((c.get('attachment',{}).get('title') for c in d.get('content',[]) if c.get('attachment',{}).get('title')),None),'date':d.get('date'),'status':d.get('status'),'source':source_for(d,imports,fhir)} for d in docs]


@router.get('/patients/{pid}/imports', dependencies=[Depends(session)])
def imports(pid: str, fhir: FhirReader = Depends(reader)):
    fhir.read('Patient',pid)
    return imports_for(documents_for(pid,fhir),fhir)


@router.get('/documents/{document_id}/content', dependencies=[Depends(document_session)])
def document_content(document_id: str, fhir: FhirReader = Depends(reader)):
    document = fhir.read('DocumentReference',document_id)
    binary_id = next((fhir.reference(c.get('attachment',{}).get('url',''),'Binary') for c in document.get('content',[]) if fhir.reference(c.get('attachment',{}).get('url',''),'Binary')),None)
    if not binary_id: raise HTTPException(404,'The original PDF is not stored as a Binary on this FHIR server')
    binary = fhir.read('Binary',binary_id)
    if binary.get('contentType') != 'application/pdf': raise HTTPException(415,'This document is not a PDF')
    try: data = base64.b64decode(binary['data'],validate=True)
    except Exception: raise HTTPException(502,'The stored PDF could not be decoded') from None
    if not data.startswith(b'%PDF-'): raise HTTPException(502,'The stored Binary is not a valid PDF')
    return StreamingResponse(BytesIO(data),media_type='application/pdf',headers={'Cache-Control':'no-store','Content-Disposition':f'inline; filename="document-{document_id}.pdf"','X-Content-Type-Options':'nosniff'})


@router.get('/resources/{kind}/{resource_id}', dependencies=[Depends(session)])
def raw_resource(kind: str, resource_id: str, fhir: FhirReader = Depends(reader)):
    return fhir.read(kind,resource_id)


@router.get('/patients/{pid}/imports/{provenance_id}/bundle', dependencies=[Depends(session)])
def import_bundle(pid: str, provenance_id: str, fhir: FhirReader = Depends(reader)):
    fhir.read('Patient',pid)
    imported = next((i for i in imports_for(documents_for(pid,fhir),fhir) if i['id'] == check_id(provenance_id)),None)
    if not imported: raise HTTPException(404,'This import does not belong to the selected patient')
    entries = []
    for target in imported['targets'] + ['Provenance/' + provenance_id]:
        for kind in RESOURCE_TYPES:
            resource_id = fhir.reference(target,kind)
            if resource_id:
                entries.append({'fullUrl':fhir.base + '/' + kind + '/' + resource_id,'resource':fhir.read(kind,resource_id)})
                break
        else: raise HTTPException(502,'An import target could not be resolved on this FHIR server')
    return Response(json.dumps({'resourceType':'Bundle','type':'collection','identifier':{'system':transfer_system(get_config()),'value':imported['transfer_id']},'entry':entries},ensure_ascii=False),media_type='application/fhir+json',headers={'Cache-Control':'no-store','Content-Disposition':f'attachment; filename="import-{provenance_id}.json"'})


@router.get('/cases', dependencies=[Depends(session)])
def legacy_import_list(fhir: FhirReader = Depends(reader)):
    """Compatibility URL now lists FHIR imports and never accesses capture cases."""
    return [entry for patient in fhir.search('Patient') if patient['resourceType'] == 'Patient' for entry in imports_for(documents_for(patient['id'],fhir),fhir)]


def coding_session():
    user=auth.current_user();kis_coding.require_coder(user)
    return user

def intake_tasks(fhir,pid=None):
    return [t for t in fhir.search('Task',status='requested',_sort='-_lastUpdated') if t.get('resourceType')=='Task' and stage(t)=='intake' and (pid is None or fhir.reference(t.get('for',{}),'Patient')==pid)]

@router.get('/intake')
def intake_worklist(user=Depends(coding_session),fhir:FhirReader=Depends(reader)):
    result=[]
    for task in intake_tasks(fhir):
        task,payload=kis_coding.task_payload(task['id'],fhir)
        pid=fhir.reference(task.get('for',{}),'Patient')
        if not pid:continue
        patient=patient_view(fhir.read('Patient',pid),fhir)
        result.append({'task_id':task['id'],'patient':patient,'intake_id':payload.intake_id,'document':'Original scanned document','captured_by':payload.captured_by.display_name,'confirmed_by':payload.confirmed_by.display_name,'received_at':task.get('authoredOn') or task.get('meta',{}).get('lastUpdated'),'counts':{kind:sum(i.type==kind and i.review_status in {'confirmed','edited'} for i in payload.items) for kind in ('diagnosis','medication')}})
    return sorted(result,key=lambda r:r['received_at'] or '',reverse=True)

@router.get('/intake/{task_id}')
def coding_detail(task_id:str,user=Depends(coding_session),fhir:FhirReader=Depends(reader)):
    task,payload=kis_coding.task_payload(check_id(task_id),fhir)
    candidates,proposed,catalogues,message=kis_coding.suggestions(payload) if task['status']!='completed' else ({},{},{},None)
    document_id=next((fhir.reference(v.get('valueReference',{}),'DocumentReference') for v in task.get('input',[]) if v.get('type',{}).get('text')=='original-document'),None)
    return {'task_id':task_id,'version':task.get('meta',{}).get('versionId'),'status':task['status'],'patient':payload.patient.model_dump(),'patient_id':fhir.reference(task.get('for',{}),'Patient'),'captured_by':payload.captured_by.display_name,'confirmed_by':payload.confirmed_by.display_name,'document_id':document_id,'document_date':payload.document_date,'metrics':payload.metrics,'page_metrics':payload.page_metrics,'items':[i.model_dump(mode='json') for i in payload.items if i.review_status in {'confirmed','edited'}],'choices':kis_coding.choices_from(task),'candidates':candidates,'suggestions':proposed,'catalogues':catalogues,'message':message}

@router.put('/intake/{task_id}/codes')
def coding_save(task_id:str,body:kis_coding.CodesBody,user=Depends(coding_session),fhir:FhirReader=Depends(reader)):
    task,payload=kis_coding.task_payload(check_id(task_id),fhir)
    choices=kis_coding.save_choices(task,payload,body,fhir)
    return {'choices':choices,'version':fhir.read('Task',task_id).get('meta',{}).get('versionId')}

@router.get('/intake/{task_id}/search')
def coding_search(task_id:str,item_id:str,text:str='',user=Depends(coding_session),fhir:FhirReader=Depends(reader)):
    task,payload=kis_coding.task_payload(check_id(task_id),fhir)
    item=next((i for i in payload.items if i.id==item_id and i.review_status in {'confirmed','edited'}),None)
    if not item or len(text)>500:raise HTTPException(422,'Invalid coding search')
    from .pipeline.masking import Masker
    query=Masker({**payload.patient.model_dump(),'id':payload.patient.patient_number}).mask(text)
    tool,args=('search_icd10gm',{'text':query,'limit':5}) if item.type=='diagnosis' else ('lookup_atc',{'substance_or_brand':query[:200]})
    try:return kis_coding.terminology.batch([(tool,args)])[0]
    except Exception:raise HTTPException(503,'Terminology MCP is unavailable') from None

@router.post('/intake/{task_id}/validate')
def coding_validate(task_id:str,body:kis_coding.EmptyBody,user=Depends(coding_session),fhir:FhirReader=Depends(reader)):
    task,payload=kis_coding.task_payload(check_id(task_id),fhir)
    kis_coding.check_version(task,body.version)
    return kis_coding.compatibility(task,payload,user,fhir)

@router.post('/intake/{task_id}/finalise')
def coding_finalise(task_id:str,body:kis_coding.EmptyBody,user=Depends(coding_session),fhir:FhirReader=Depends(reader)):
    task,payload=kis_coding.task_payload(check_id(task_id),fhir)
    kis_coding.check_version(task,body.version)
    return kis_coding.finalise(task,payload,user,fhir)
