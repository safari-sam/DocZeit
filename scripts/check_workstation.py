"""Verify reception via authenticated workstation APIs only; never prints clinical text."""
import sys
import httpx


def run(transfer_id=None):
    with httpx.Client(base_url='http://localhost:5173/api/workstation',timeout=45,trust_env=False) as client:
        assert client.get('/patients').status_code == 401
        login=client.post('/login',json={'username':'dr.demo','pin':'2222'});login.raise_for_status()
        assert 'httponly' in login.headers['set-cookie'].lower()
        response=client.get('/patients');response.raise_for_status()
        found=False
        for patient in response.json():
            pid=patient['id']
            imports=client.get(f'/patients/{pid}/imports');imports.raise_for_status()
            imported=next((i for i in imports.json() if not transfer_id or i['transfer_id']==transfer_id),None)
            if not imported: continue
            transfer_id=imported['transfer_id'];found=True
            rows=[]
            for path in ('conditions','medications'):
                response=client.get(f'/patients/{pid}/{path}');response.raise_for_status()
                rows.extend(r for r in response.json() if r['source']['transfer_id']==transfer_id)
            assert rows and all(r['source']['confirmed_by'] and r['source']['page'] and r['source']['quote'] for r in rows), 'Missing FHIR source metadata'
            assert all(r['source']['document_id']==imported['document_id'] for r in rows)
            pdf=client.get(f"/documents/{imported['document_id']}/content");pdf.raise_for_status()
            assert pdf.content.startswith(b'%PDF-')
            bundle=client.get(f"/patients/{pid}/imports/{imported['id']}/bundle");bundle.raise_for_status()
            assert len(bundle.json()['entry'])==imported['resource_count']
            for row in rows:
                raw=client.get(f"/resources/{row['resource_type']}/{row['id']}");raw.raise_for_status()
                assert raw.json()['id']==row['id']
            print('WORKSTATION OK', 'PATIENT',pid,'TRANSFER',transfer_id,'CLINICAL ROWS',len(rows),'RESOURCES',imported['resource_count'],flush=True)
            print('PROVENANCE, SOURCE PAGES, PDF, RAW JSON AND BUNDLE OK',flush=True)
            break
        assert found,'No matching import found on FHIR server'
        client.post('/logout').raise_for_status()
        assert client.get('/patients').status_code==401
        print('HTTPONLY SESSION AND SIGN OUT OK',flush=True)


if __name__=='__main__':run(sys.argv[1] if len(sys.argv)>1 else None)
