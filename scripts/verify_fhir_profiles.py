"""Check configured canonicals against the downloaded official packages, not guessed URLs."""
import hashlib
import json
from pathlib import Path
import yaml

ROOT = Path(__file__).resolve().parents[1]


def main():
    config = yaml.safe_load((ROOT / 'backend/app/fhir/config.yaml').read_text(encoding='utf-8'))
    desired = set(config['profiles'].values()) | set(config['extensions'].values())
    verified = {}
    packages = {entry['id'] + '#' + entry['version'] for entry in config['packages'].values()} | {'hl7.fhir.r4.core#4.0.1'}
    for package in packages:
        folder = ROOT / 'data/fhir/packages' / package / 'package'
        for path in folder.glob('*.json'):
            if path.name.startswith(('ValueSet', 'CodeSystem', 'CapabilityStatement', 'SearchParameter')): continue
            try: resource = json.loads(path.read_text(encoding='utf-8-sig'))
            except (ValueError, OSError): continue
            if resource.get('resourceType') != 'StructureDefinition' or resource.get('url') not in desired: continue
            verified[resource['url']] = {'package': package, 'filename': path.name, 'sha256': hashlib.sha256(path.read_bytes()).hexdigest(),
                'version': resource.get('version'), 'baseDefinition': resource.get('baseDefinition'),
                'required_elements': [{'id': e['id'], 'min': e['min']} for e in resource.get('differential', {}).get('element', []) if e.get('min', 0) > 0]}
    missing = desired - verified.keys()
    if missing: raise ValueError('Unverified configured canonicals: ' + ', '.join(sorted(missing)))
    (ROOT / 'backend/app/fhir/profile-verification.json').write_text(json.dumps({'stage': config['stage'], 'resources': verified}, indent=2), encoding='utf-8')
    print('Verified configured profiles and extensions:', len(verified))


if __name__ == '__main__': main()
