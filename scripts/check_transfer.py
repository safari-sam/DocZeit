"""Live demo through the web proxy. Prints only IDs, counts and safe structural errors."""
import json
from pathlib import Path
import time
import httpx

ROOT = Path(__file__).resolve().parents[1]


def run():
    with httpx.Client(base_url='http://localhost:5173/api', timeout=150, trust_env=False) as client:
        def request(method, path, **kwargs):
            response = client.request(method, path, **kwargs)
            if response.is_error:
                print(f'HTTP {response.status_code} at {path}')
                raise SystemExit(1)
            return response.json()
        request('POST','/auth/login',json={'username':'dr.demo','pin':'2222'})
        selected=next(p for p in request('GET','/patients/search?q=14.03.1958') if p['patient_number']=='pat-demo-1')
        case = request('POST', '/cases',json={'patient_id':selected['id'],'encounter_id':selected['encounter_id']})
        case_id = case['id']
        print('CASE', case_id, flush=True)
        request('POST', f'/cases/{case_id}/pages', files={'file': ('letter.pdf', (ROOT / 'fixtures/letters/letter_clean.pdf').read_bytes(), 'application/pdf')})
        request('POST', f'/cases/{case_id}/process')
        for _ in range(180):
            case = request('GET', f'/cases/{case_id}')
            if case['status'] != 'processing': break
            time.sleep(1)
        if case['status'] != 'review':
            print('PROCESSING FAILED', case.get('processing', {}).get('message', ''))
            raise SystemExit(1)
        print('EXTRACTED', len(case['items']), 'SUGGESTED', sum(i.get('icd', {}).get('source') == 'suggested' for i in case['items']), flush=True)
        if case['identity_check'] != 'match': raise SystemExit('Identity did not match')
        request('POST',f'/cases/{case_id}/review/claim')
        for kind in ('medication', 'diagnosis'):
            request('POST', f'/cases/{case_id}/confirm-all', json={'item_ids': [i['id'] for i in case['items'] if i['type'] == kind]})
        report = request('POST', f'/cases/{case_id}/fhir/validate')
        print('VALIDATION', 'ERRORS', report['errors']['count'], 'WARNINGS', report['warnings']['count'], 'COMPLETE', report['complete'], flush=True)
        if report['errors']['count']: print(json.dumps(report['errors']), flush=True)
        if not report['complete'] or report['errors']['count']: raise SystemExit(1)
        request('POST', f'/cases/{case_id}/approve')
        ack = request('POST', f'/cases/{case_id}/transfer')
        repeat = request('POST', f'/cases/{case_id}/transfer')
        assert ack == repeat
        with httpx.Client(base_url='http://localhost:8080/fhir', timeout=30, trust_env=False) as kis:
            for entry in request('GET', f'/cases/{case_id}/fhir')['entry']:
                resource = entry['resource']
                params = {'_summary': 'count'}
                if resource['resourceType'] in {'Binary','Provenance'}:
                    tag = resource['meta']['tag'][0]
                    params['_tag'] = tag['system'] + '|' + tag['code']
                else:
                    identifier = resource['identifier'][0]
                    params['identifier'] = identifier['system'] + '|' + identifier['value']
                response = kis.get('/' + resource['resourceType'], params=params)
                response.raise_for_status()
                assert response.json()['total'] == 1, 'Duplicate or missing KIS resource'
            conditions = kis.get('/Condition', params={'patient.identifier': 'https://fhir.example-hospital.de/sid/patientennummer|pat-demo-1', '_summary':'count'})
            conditions.raise_for_status()
            assert conditions.json()['total'] >= sum(i['type'] == 'diagnosis' for i in case['items'])
        print('HAPI CONDITIONAL RESOURCE COUNTS AND PATIENT SEARCH OK', flush=True)
        print('TRANSFER OK', ack['transfer_id'], 'RESOURCES', len(ack['created']), 'REPEAT ACK OK', flush=True)
        final = request('GET', f'/cases/{case_id}')
        assert not final['pages'] and not final['ocr_pages']
        bundle = request('GET', f'/cases/{case_id}/fhir')
        assert next(e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == 'Binary')['data']
        print('SOURCE CLEANUP AND REMOTE BINARY RETRIEVAL OK', flush=True)


if __name__ == '__main__': run()
