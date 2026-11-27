import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
from threading import Lock

VALIDATOR_LOCK = Lock()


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
    jar = Path(os.getenv('FHIR_VALIDATOR_JAR', config['validator']['jar']))
    if not jar.is_file(): return report_error('The official FHIR validator is not installed. Rebuild the backend image.')
    if not VALIDATOR_LOCK.acquire(timeout=1): return report_error('The FHIR validator is busy. Retry the check shortly.')
    try:
        prepare_cache(config)
        with tempfile.TemporaryDirectory(prefix='clinical-fhir-validation-') as folder:
            source, target = Path(folder) / 'approved-bundle.json', Path(folder) / 'outcome.json'
            source.write_text(json.dumps(bundle, ensure_ascii=False), encoding='utf-8')
            command = ['java', '-Xmx1800m', '-jar', str(jar), str(source), '-version', config['fhir_version'], '-tx', config['validator']['terminology_server'], '-output', str(target), '-locale', 'en']
            for package in {f"{entry['id']}#{entry['version']}" for entry in config['packages'].values()}:
                command.extend(['-ig', package])
            # Capture all child output: the CLI may print clinical values while explaining failures.
            result = subprocess.run(command, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=min(120, config['validator']['timeout_seconds']), check=False)
            if not target.exists(): return report_error('The official validator could not produce a report. Check its package cache and Java installation.')
            parsed = parse_outcome(json.loads(target.read_text(encoding='utf-8-sig')))
            if result.returncode not in {0, 1} or (result.returncode != 0 and parsed['errors']['count'] == 0):
                return report_error('The official validator did not complete successfully. Retry after checking its configuration.')
            return parsed
    except subprocess.TimeoutExpired:
        return report_error('The FHIR validation exceeded 120 seconds. Retry after the package cache has warmed.')
    except Exception:
        return report_error('The official FHIR validator failed. Check Java and the configured package versions.')
    finally:
        VALIDATOR_LOCK.release()
