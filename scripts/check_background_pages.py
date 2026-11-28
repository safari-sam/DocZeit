"""Live background-page acceptance using only the fictional fixture; prints no clinical text."""
from pathlib import Path
import time
import httpx

ROOT=Path(__file__).resolve().parents[1]


def main():
    with httpx.Client(base_url='http://localhost:5173/api',trust_env=False,timeout=150) as c:
        def call(method,path,**kwargs):
            response=c.request(method,path,**kwargs);response.raise_for_status();return response.json()
        call('POST','/auth/login',json={'username':'dr.demo','pin':'2222'})
        try:
            patient=next(p for p in call('GET','/patients/search') if p['patient_number']=='pat-demo-1')
            case=call('POST','/cases',json={'patient_id':patient['id'],'encounter_id':patient['encounter_id']});cid=case['id']
            content=(ROOT/'fixtures/letters/letter_clean.pdf').read_bytes()
            for _ in range(2):
                case=call('POST',f'/cases/{cid}/pages',files={'file':('fictional.pdf',content,'application/pdf')})
            assert case['status']=='capturing' and len(case['pages'])==2 and not case['items']
            print('SCANNING CONTINUES; PAGE JOBS STARTED',flush=True)
            for _ in range(180):
                case=call('GET',f'/cases/{cid}')
                if all(p['job_status'] in {'done','failed'} for p in case['pages']):break
                time.sleep(.5)
            assert all(p['job_status']=='done' for p in case['pages']), 'Page job failed'
            assert all(p['upload_to_done_ms'] is not None for p in case['pages'])
            print('BOTH PAGES EXTRACTED BEFORE PROCESS',flush=True)
            start=time.perf_counter();call('POST',f'/cases/{cid}/process')
            for _ in range(120):
                case=call('GET',f'/cases/{cid}')
                if case['status']!='processing':break
                time.sleep(.05)
            assert case['status']=='review' and case['final_check']=='current'
            assert any(len(i['sources'])>1 for i in case['items']), 'Duplicate sources were not retained'
            assert case['second_reader']['status']=='complete', 'Second reader did not check every page'
            print('REVIEW OPEN MS',round((time.perf_counter()-start)*1000),'WAIT METRIC MS',case['metrics']['wait_after_process'],flush=True)
            print('SECOND READER COMPLETE; DUPLICATE SOURCES RETAINED; ITEMS',len(case['items']),flush=True)
            print('CASE',cid,flush=True)
        finally:call('POST','/auth/logout')


if __name__=='__main__':main()
