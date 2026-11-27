from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlencode
import httpx
from ..pipeline.clients import PipelineError, quiet_sdks
from .adapters.isik_r4 import reference


def seed_bundle(context, config):
    systems = config['identifiers']
    patient, practitioner = context['patient'], context['practitioner']
    resources = [
        {'resourceType': 'Patient', 'meta': {'profile': [config['profiles']['Patient']]}, 'identifier': [{'system': systems['patient'], 'value': patient['id'], 'type': {'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/v2-0203', 'code': 'MR'}]}}],
         'name': [{'use': 'official', 'family': patient.get('family',patient['name'].split()[-1]), 'given': [patient.get('given',patient['name'].split()[0])]}], 'gender': 'unknown', 'birthDate': patient['birthDate']},
        {'resourceType': 'Practitioner', 'meta': {'profile': [config['profiles']['Practitioner']]}, 'identifier': [{'system': systems['practitioner'], 'value': practitioner['id']}],
         'name': [{'use': 'official', 'family': practitioner['name'].split()[-1], 'given': [practitioner['name'].removeprefix('Dr. ').split()[0]], 'text': practitioner['name']}]},
        {'resourceType': 'Encounter', 'meta': {'profile': [config['profiles']['Encounter']]}, 'identifier': [{'system': systems['encounter'], 'value': patient['case_number'], 'type': {'coding': [{'system': 'http://terminology.hl7.org/CodeSystem/v2-0203', 'code': 'VN'}]}}],
         'status': 'in-progress', 'class': {'system': 'http://terminology.hl7.org/CodeSystem/v3-ActCode', 'code': 'AMB'},
         'type': [{'coding': [{'system': 'http://fhir.de/CodeSystem/Kontaktebene', 'code': 'abteilungskontakt'}]}],
         'subject': reference('Patient', systems['patient'], patient['id'])},
    ]
    if patient.get('ward'): resources[2]['location']=[{'location':{'display':patient['ward']},'status':'active'}]
    return {'resourceType': 'Bundle', 'type': 'transaction', 'entry': [
        {'resource': resource, 'request': ({'method':'PUT','url':'Encounter?'+urlencode({'identifier':resource['identifier'][0]['system']+'|'+resource['identifier'][0]['value']})} if resource['resourceType']=='Encounter' else {'method': 'POST', 'url': resource['resourceType'], 'ifNoneExist': urlencode({'identifier': resource['identifier'][0]['system'] + '|' + resource['identifier'][0]['value']})})}
        for resource in resources]}


def post_transaction(bundle, config):
    quiet_sdks()
    try:
        with httpx.Client(timeout=60, trust_env=False) as client:
            response = client.post(config['fhir_base_url'], json=bundle, headers={'Content-Type': 'application/fhir+json', 'Accept': 'application/fhir+json'})
        if response.status_code >= 400:
            raise PipelineError(f'KIS rejected the transaction (HTTP {response.status_code}). The case remains approved and can be retried.')
        body = response.json()
        if body.get('resourceType') != 'Bundle' or body.get('type') != 'transaction-response' or len(body.get('entry', [])) != len(bundle['entry']):
            raise PipelineError('KIS did not return a complete transaction acknowledgment. Retry is safe through conditional creation.')
        import re
        created = []
        for entry in body['entry']:
            result = entry.get('response', {})
            if not str(result.get('status', '')).startswith('2'): raise PipelineError('KIS returned an unsuccessful transaction entry. Retry the approved case.')
            location = result.get('location', '')
            match = re.search(r'([A-Z][A-Za-z]+)/([^/?]+)(?:/_history/[^/?]+)?$', location)
            if not match: raise PipelineError('KIS omitted a resource location. Retry is safe through conditional creation.')
            created.append({'resourceType': match[1], 'id': match[2]})
        server_time = datetime.now(timezone.utc)
        try:
            if response.headers.get('Date'): server_time = parsedate_to_datetime(response.headers['Date'])
        except (ValueError, TypeError): pass
        return {'server_time': server_time, 'created': created}
    except PipelineError: raise
    except Exception:
        raise PipelineError('KIS could not be reached or its acknowledgment was unreadable. The case remains approved; retry is safe.') from None


def seed_context(context, config):
    return post_transaction(seed_bundle(context, config), config)


def read_binary(resource_id, config):
    import base64
    quiet_sdks()
    try:
        with httpx.Client(timeout=30, trust_env=False) as client:
            response = client.get(config['fhir_base_url'] + '/Binary/' + resource_id, headers={'Accept': 'application/fhir+json'}, params={'_format': 'json'})
        response.raise_for_status()
        body = response.json()
        if body.get('resourceType') != 'Binary' or not body.get('data'): raise ValueError()
        return body['data']
    except Exception:
        raise PipelineError('The original document is no longer stored locally and could not be retrieved from KIS.') from None
