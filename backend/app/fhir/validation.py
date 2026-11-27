import os
from pathlib import Path
import shutil



def report_error(message):
    return {'errors': {'count': 1, 'messages': [{'message': message, 'location': '', 'rule': 'validator-unavailable'}]},
            'warnings': {'count': 0, 'messages': []}, 'information': {'count': 0, 'messages': []}, 'validator': 'HL7 official validator', 'complete': False}


def prepare_cache(config):
    source = Path(config['validator']['package_source'])
    cache = Path(config['validator']['package_cache'])
    cache.mkdir(parents=True, exist_ok=True)
    if source.is_dir():
        for folder in source.iterdir():
            if folder.is_dir() and (folder / 'package/package.json').exists() and not (cache / folder.name / 'package/package.json').exists():
                shutil.copytree(folder, cache / folder.name, dirs_exist_ok=True)


def parse_outcome(outcome):
    buckets = {name: {'count': 0, 'messages': []} for name in ('errors', 'warnings', 'information')}
    resources = [entry.get('resource', {}) for entry in outcome.get('entry', [])] if outcome.get('resourceType') == 'Bundle' else [outcome]
    if not resources or any(resource.get('resourceType') != 'OperationOutcome' for resource in resources):
        return report_error('The validator did not return a usable OperationOutcome.')
    descriptions = {'required': 'A required FHIR element is missing.', 'structure': 'A FHIR structure or profile rule is not satisfied.',
                    'code-invalid': 'A coded value is not valid for the configured profile.', 'value': 'A value does not satisfy the configured FHIR rule.',
                    'not-found': 'A reference or terminology definition could not be resolved.', 'invariant': 'A FHIR invariant is not satisfied.',
                    'invalid': 'The resource does not satisfy a FHIR constraint.', 'informational': 'FHIR validation reported additional information.'}
    import re
    for resource in resources:
        for issue in resource.get('issue', []):
            level = issue.get('severity', 'error')
            bucket = buckets['errors' if level in {'fatal', 'error'} else 'warnings' if level == 'warning' else 'information']
            diagnostics = issue.get('diagnostics') or issue.get('details', {}).get('text', '')
            ids = [extension.get('valueString') for extension in issue.get('extension', []) if 'message-id' in extension.get('url', '').lower()]
            rule = next((value for value in ids if value), None)
            if rule is None:
                match = re.search(r'(?:Constraint failed:|constraint:|Invariant failed:)\s*([A-Za-z0-9_-]+)', diagnostics, re.I)
                rule = match[1] if match else issue.get('code', 'validation')
            known_rules = {'dom-6': 'The resource has no human-readable narrative.',
                           'DosageStructuredOrFreeTextWarning': 'Exact source dosage text is retained alongside structured timing.'}
            # English summaries and structural paths only. Provider messages may quote clinical values.
            bucket['messages'].append({'message': known_rules.get(rule, descriptions.get(issue.get('code'), 'A configured FHIR profile rule needs attention.')),
                                      'location': ', '.join(issue.get('expression') or issue.get('location') or []), 'rule': rule})
            bucket['count'] += 1
    return {**buckets, 'validator': 'HL7 official validator', 'complete': True}


def validate_bundle(bundle, config):
    """KIS-only RPC to a warm official engine. Never spawn a JVM in the capture/request path."""
    import httpx,time
    began=time.perf_counter()
    try:
        with httpx.Client(timeout=120,trust_env=False) as client:
            response=client.post(os.getenv('FHIR_VALIDATOR_URL','http://validator:8101/validate'),json=bundle)
            response.raise_for_status();report=response.json()
        if not isinstance(report,dict) or not all(k in report for k in ('errors','warnings','information','complete')):raise ValueError()
        report.setdefault('duration_ms',round((time.perf_counter()-began)*1000,2))
        return report
    except Exception:return report_error('The persistent official validator is unavailable. The intake remains open; retry after warm-up.')
