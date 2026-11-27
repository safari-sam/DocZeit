from functools import lru_cache
import os
import json
from pathlib import Path
import yaml


@lru_cache
def get_config():
    path = Path(os.getenv('FHIR_CONFIG_PATH', str(Path(__file__).with_name('config.yaml'))))
    config = yaml.safe_load(path.read_text(encoding='utf-8'))
    verified = json.loads(Path(__file__).with_name('profile-verification.json').read_text(encoding='utf-8'))
    packages = {entry['id'] + '#' + entry['version'] for entry in config['packages'].values()} | {'hl7.fhir.r4.core#' + config['fhir_version']}
    for canonical in set(config['profiles'].values()) | set(config['extensions'].values()):
        if canonical not in verified['resources'] or verified['resources'][canonical]['package'] not in packages:
            raise ValueError('FHIR configuration has unverified profiles or package versions. Fetch packages and run verify_fhir_profiles.py.')
    config['fhir_base_url'] = os.getenv('FHIR_BASE_URL', config['fhir_base_url']).rstrip('/')
    return config
