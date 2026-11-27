"""Live STEP 7 acceptance with fictional PDFs. Prints only statuses, IDs and counts."""
from pathlib import Path
import time
import httpx

ROOT=Path(__file__).resolve().parents[1]


def call(client,method,path,expected=200,**kwargs):
    response=client.request(method,path,**kwargs)
    if response.status_code!=expected:
        raise RuntimeError(f'HTTP {response.status_code} (expected {expected}) at {path}')
    return response.json()


def wait_ready(client,case_id):
    for _ in range(240):
        case=call(client,'GET',f'/cases/{case_id}')
        if case['status']!='processing':
            if case['status']!='review': raise RuntimeError('Real processing failed; no fallback was accepted')
            assert 'demo_fallback_used' not in case['flags']
            return case
        time.sleep(1)
    raise RuntimeError('Real extraction did not finish within four minutes')


def run():
    options={'base_url':'http://localhost:5173/api','timeout':150,'trust_env':False}
    with httpx.Client(**options) as mfa,httpx.Client(**options) as doctor,httpx.Client(**options) as second:
        assert mfa.get('/patients/search').status_code==401
        for client,username,pin in [(mfa,'mfa.demo','1111'),(doctor,'dr.demo','2222'),(second,'dr.second','3333')]:
            response=client.post('/auth/login',json={'username':username,'pin':pin});response.raise_for_status()
            assert 'httponly' in response.headers['set-cookie'].lower()
        patients=call(mfa,'GET','/patients/search')
        assert len({p['patient_number'] for p in patients})>=6
        erika=next(p for p in patients if p['patient_number']=='pat-demo-1')
        max_patient=next(p for p in patients if p['patient_number']=='pat-demo-2')
        # Newly registered patients may legitimately have no ward yet.
        seeded=[p for p in patients if p['patient_number'] in {f'pat-demo-{i}' for i in range(1,7)}]
        assert len(seeded)==6 and all(p['ward'] and p['encounter_id'] and p['case_number'] for p in seeded)
        for query,number in [('Mustermann','pat-demo-1'),('Erika Mustermann','pat-demo-1'),('Mustermann, Erika','pat-demo-1'),('14.03.1958','pat-demo-1'),('pat-demo-2','pat-demo-2'),(max_patient['case_number'],'pat-demo-2')]:
            assert any(p['patient_number']==number for p in call(mfa,'GET','/patients/search',params={'q':query}))
        call(mfa,'POST','/cases',expected=422,json={})
        call(mfa,'POST','/cases',expected=409,json={'patient_id':erika['id'],'encounter_id':max_patient['encounter_id']})
        assert 'patient' not in call(mfa,'GET','/context')
        print('DIRECTORY, SIX PATIENTS, ENCOUNTER CHECKS AND SHARED LOGIN OK',flush=True)
        case_ids=[]
        for patient in (erika,max_patient):
            case=call(mfa,'POST','/cases',expected=201,json={'patient_id':patient['id'],'encounter_id':patient['encounter_id']})
            cid=case['id'];case_ids.append(cid)
            assert case['patient']['id']==patient['id'] and case['created_by']['username']=='mfa.demo'
            call(mfa,'POST',f'/cases/{cid}/pages',files={'file':('letter.pdf',(ROOT/'fixtures/letters/letter_clean.pdf').read_bytes(),'application/pdf')})
            call(mfa,'POST',f'/cases/{cid}/process')
        cid,wrong_id=case_ids
        case=wait_ready(mfa,cid)
        wrong=wait_ready(mfa,wrong_id)
        assert case['identity_check']=='match'
        assert wrong['identity_check']=='mismatch' and 'block:identity_mismatch' in wrong['flags']
        print('REAL EXTRACTION AND SELECTED-PATIENT MISMATCH BLOCK OK',flush=True)
        for method,path,body in [('POST','/confirm-all',{'item_ids':[]}),('PATCH',f"/items/{case['items'][0]['id']}",{'review_status':'rejected'}),('POST','/identity/confirm',None),('POST','/approve',None),('POST','/transfer',None)]:
            call(mfa,method,f'/cases/{cid}'+path,expected=403,**({'json':body} if body is not None else {}))
        call(mfa,'GET','/queue',expected=403)
        call(mfa,'GET','/workstation/patients',expected=403)
        submitted=call(mfa,'POST',f'/cases/{cid}/submit')
        assert submitted['status']=='awaiting_review'
        assert any(c['id']==cid for c in call(doctor,'GET','/queue'))
        call(doctor,'POST',f'/cases/{cid}/review/claim')
        call(second,'POST',f'/cases/{cid}/review/claim',expected=409)
        call(second,'PATCH',f"/cases/{cid}/items/{case['items'][0]['id']}",expected=409,json={'review_status':'confirmed'})
        assert call(second,'GET',f'/cases/{cid}')['reviewed_by']['username']=='dr.demo'
        print('MFA RESTRICTIONS, SUBMISSION, QUEUE AND REVIEW EXCLUSION OK',flush=True)
        for kind in ('medication','diagnosis'):
            call(doctor,'POST',f'/cases/{cid}/confirm-all',json={'item_ids':[i['id'] for i in case['items'] if i['type']==kind]})
        reviewed=call(doctor,'GET',f'/cases/{cid}')
        assert all(i['review_status']=='confirmed' for i in reviewed['items'])
        queued=call(doctor,'POST',f'/cases/{cid}/send',expected=202)
        assert queued['transfer_state']=='sending'
        for _ in range(120):
            completed=call(doctor,'GET',f'/cases/{cid}')
            if completed['status']=='transferred':break
            if completed.get('transfer_state')=='failed':raise RuntimeError('Background transfer failed')
            time.sleep(1)
        assert completed['status']=='transferred'
        ack=completed['transfer_ack']
        print('BACKGROUND TRANSFER WITHOUT AUTOMATIC VALIDATION OK',flush=True)
        assert call(doctor,'POST',f'/cases/{cid}/transfer')==ack
        imports=call(doctor,'GET',f"/workstation/patients/{erika['id']}/imports")
        imported=next(i for i in imports if i['transfer_id']==ack['transfer_id'])
        assert imported['captured_by']=='Maria Schmidt' and imported['approved_by']=='Dr. Demo Clinician'
        rows=[]
        for path in ('medications','conditions'):
            rows.extend(r for r in call(doctor,'GET',f"/workstation/patients/{erika['id']}/{path}") if r['source']['transfer_id']==ack['transfer_id'])
        assert len(rows)==len(case['items'])
        assert all(r['source']['page'] and r['source']['quote'] and r['source']['captured_by']=='Maria Schmidt' and r['source']['approved_by']=='Dr. Demo Clinician' for r in rows)
        pdf=doctor.get(f"/workstation/documents/{imported['document_id']}/content");pdf.raise_for_status();assert pdf.content.startswith(b'%PDF-')
        final=call(mfa,'GET',f'/cases/{cid}')
        assert final['approved_by']['username']=='dr.demo' and not final['pages'] and not final['ocr_pages']
        for user in (mfa,doctor):assert any(c['id']==cid for c in call(user,'GET','/cases?view=transfers'))
        assert not any(c['id']==cid for c in call(second,'GET','/cases?view=transfers'))
        actions={(a['action'],a['by']) for a in final['audit_log']}
        assert {('created','mfa.demo'),('submitted','mfa.demo'),('review_claimed','dr.demo'),('approved','dr.demo'),('transferred','dr.demo')}<=actions
        call(mfa,'POST',f'/cases/{wrong_id}/submit')
        call(doctor,'POST',f'/cases/{wrong_id}/review/claim')
        acknowledged=call(doctor,'POST',f'/cases/{wrong_id}/identity/confirm')
        assert acknowledged['identity_confirmed'] and acknowledged['patient']['id']==max_patient['id']
        call(doctor,'POST',f'/cases/{wrong_id}/approve',expected=409)
        print('WORKSTATION ENTERER/VERIFIER, PDF, AUDIT, LISTS AND REVIEWED MISMATCH OK',flush=True)
        print('TRANSFER',ack['transfer_id'],'RESOURCES',len(ack['created']),'CASE',cid,flush=True)
        for client in (mfa,doctor,second):
            call(client,'POST','/auth/logout');call(client,'GET','/auth/me',expected=401)
        print('STEP 7 LIVE ACCEPTANCE OK',flush=True)


if __name__=='__main__':run()
