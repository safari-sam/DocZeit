"""Live fictional dated-letter acceptance. Never prints document text or provider errors."""
import time
import httpx
from check_two_stage import ROOT, call

def run():
    with httpx.Client(base_url='http://localhost:5173/api',timeout=180,trust_env=False) as c:
        call(c,'POST','/auth/login',json={'username':'dr.demo','pin':'2222'})
        p=next(p for p in call(c,'GET','/patients/search') if p['patient_number']=='pat-demo-1')
        case=call(c,'POST','/cases',201,json={'patient_id':p['id'],'encounter_id':p['encounter_id']});cid=case['id']
        call(c,'POST',f'/cases/{cid}/pages',files={'file':('fictional.pdf',(ROOT/'fixtures/letters/letter_dates.pdf').read_bytes(),'application/pdf')})
        start=time.perf_counter();call(c,'POST',f'/cases/{cid}/process')
        for _ in range(240):
            case=call(c,'GET',f'/cases/{cid}')
            if case['status']!='processing':break
            time.sleep(1)
        assert case['status']=='review' and 'demo_fallback_used' not in case['flags']
        assert case['document_date']=='2025-11-14' and case['stay_text']
        dates={i['date_text']['value'] for i in case['items'] if i.get('parsed_date')}
        assert {'1990','seit 2019','seit 10/2025','abgesetzt am 14.11.2025'}<=dates
        print('LIVE OCR: FOUR GROUNDED ITEM DATES, LETTER DATE AND STAY OK; REVIEW SECONDS',round(time.perf_counter()-start,1),flush=True)
        call(c,'POST',f'/cases/{cid}/review/claim')
        if case['identity_check']!='match':call(c,'POST',f'/cases/{cid}/identity/confirm')
        call(c,'POST',f'/cases/{cid}/confirm-all',json={'item_ids':[i['id'] for i in case['items']]})
        case=call(c,'GET',f'/cases/{cid}')
        assert all(i['review_status'] in {'confirmed','edited'} for i in case['items'])
        queued=call(c,'POST',f'/cases/{cid}/submit-intake',202)
        for _ in range(120):
            case=call(c,'GET',f'/cases/{cid}')
            if case.get('delivery_status')!='sending':break
            time.sleep(.5)
        assert case['delivery_status']=='delivered'
        row=next(r for r in call(c,'GET','/workstation/intake') if r['intake_id']==queued['intake_id']);tid=row['task_id']
        coding=call(c,'GET',f'/workstation/intake/{tid}')
        assert sum(bool(i.get('parsed_date')) for i in coding['items'])>=4
        call(c,'PUT',f'/workstation/intake/{tid}/codes',json={'choices':{i['id']:None for i in coding['items']}})
        for _ in range(120):
            report=call(c,'POST',f'/workstation/intake/{tid}/validate',json={})['validation']
            if report.get('complete'):break
            time.sleep(1)
        print('OFFICIAL ISIK VALIDATION ERRORS',report['errors']['count'],flush=True)
        assert report['complete'] and report['errors']['count']==0
        final=call(c,'POST',f'/workstation/intake/{tid}/finalise',json={});assert final['status']=='completed'
        print('DATED FHIR TRANSFER COMPLETED; CASE',cid,flush=True)
        call(c,'POST','/auth/logout')

if __name__=='__main__':run()
