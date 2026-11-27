"""Live fictional-data acceptance for fast intake -> MCP coding -> final ISiK chart."""
from pathlib import Path
import time
import httpx
ROOT=Path(__file__).resolve().parents[1]

def call(client,method,path,status=200,**kwargs):
    r=client.request(method,path,**kwargs)
    if r.status_code!=status:raise RuntimeError(f'{method} {path}: HTTP {r.status_code}')
    return r.json()

def run():
    with httpx.Client(base_url='http://localhost:5173/api',timeout=150,trust_env=False) as c:
        call(c,'POST','/auth/login',json={'username':'dr.demo','pin':'2222'})
        patient=next(p for p in call(c,'GET','/patients/search') if p['patient_number']=='pat-demo-1')
        pid=patient['id'];before=call(c,'GET',f'/workstation/patients/{pid}')['counts']
        case=call(c,'POST','/cases',201,json={'patient_id':pid,'encounter_id':patient['encounter_id']});cid=case['id']
        call(c,'POST',f'/cases/{cid}/pages',files={'file':('fictional.pdf',(ROOT/'fixtures/letters/letter_clean.pdf').read_bytes(),'application/pdf')})
        call(c,'POST',f'/cases/{cid}/process')
        for _ in range(240):
            case=call(c,'GET',f'/cases/{cid}')
            if case['status']!='processing':break
            time.sleep(1)
        assert case['status']=='review' and 'demo_fallback_used' not in case['flags']
        call(c,'POST',f'/cases/{cid}/review/claim')
        if case['identity_check']=='not_found':call(c,'POST',f'/cases/{cid}/identity/confirm')
        assert case['identity_check']!='mismatch'
        call(c,'POST',f'/cases/{cid}/confirm-all',json={'item_ids':[i['id'] for i in case['items']]})
        case=call(c,'GET',f'/cases/{cid}')
        for item in case['items']:
            if item['review_status']=='pending':call(c,'PATCH',f"/cases/{cid}/items/{item['id']}",json={'review_status':'rejected'})
        started=time.perf_counter();queued=call(c,'POST',f'/cases/{cid}/submit-intake',202);queue_ms=(time.perf_counter()-started)*1000
        print('INTAKE ACCEPTED MS',round(queue_ms),flush=True)
        for _ in range(120):
            case=call(c,'GET',f'/cases/{cid}')
            if case.get('delivery_status')!='sending':break
            time.sleep(.25)
        assert case['delivery_status']=='delivered'
        assert call(c,'POST',f'/cases/{cid}/submit-intake',202)['intake_id']==queued['intake_id']
        assert call(c,'GET',f'/workstation/patients/{pid}')['counts']==before
        work=call(c,'GET','/workstation/intake');row=next(r for r in work if r['intake_id']==queued['intake_id']);tid=row['task_id']
        print('INTAKE DELIVERED; CHART UNCHANGED; TASK',tid,flush=True)
        coding=call(c,'GET',f'/workstation/intake/{tid}')
        choices={i['id']:coding['suggestions'].get(i['id']) for i in coding['items']}
        call(c,'PUT',f'/workstation/intake/{tid}/codes',json={'choices':choices})
        for _ in range(120):
            check=call(c,'POST',f'/workstation/intake/{tid}/validate',json={})
            if check['validation'].get('complete'):break
            time.sleep(1)
        report=check['validation'];print('ISIK',report['errors']['count'],'ERRORS',report['warnings']['count'],'WARNINGS; MS',report.get('duration_ms'),flush=True)
        assert report['complete'] and report['errors']['count']==0
        final=call(c,'POST',f'/workstation/intake/{tid}/finalise',json={})
        assert final['status']=='completed'
        assert call(c,'POST',f'/workstation/intake/{tid}/finalise',json={})['status']=='completed'
        assert not any(r['task_id']==tid for r in call(c,'GET','/workstation/intake'))
        after=call(c,'GET',f'/workstation/patients/{pid}')['counts']
        assert after['Condition']>before['Condition'] and after['MedicationStatement']>before['MedicationStatement']
        metrics=call(c,'GET',f'/cases/{cid}/metrics')
        assert metrics['steps']['ocr'] is not None and metrics['steps']['send'] is not None
        print('MCP CODING, FINAL TRANSACTION, COMPLETED TASK, FINAL-ONLY CHART AND METRICS OK',flush=True)
        print('CASE',cid,'INTAKE',queued['intake_id'],flush=True)
        call(c,'POST','/auth/logout')

if __name__=='__main__':run()
