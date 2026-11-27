"""Download exact public FHIR packages, recursively, and record their SHA-256 hashes."""
import hashlib
import io
import json
from pathlib import Path
import tarfile
from urllib.request import urlopen
from packaging.version import Version, InvalidVersion
import sys
import yaml

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'data/fhir/packages'
REGISTRY = 'https://packages.simplifier.net'
CONFIG = yaml.safe_load((ROOT / 'backend/app/fhir/config.yaml').read_text(encoding='utf-8'))
PINNED = list({(entry['id'], entry['version']) for entry in CONFIG['packages'].values()} | {('hl7.fhir.r4.core', CONFIG['fhir_version'])})


def resolve_version(name, version):
    # Some historical terminology packages declare the superseded 4.0.0 release.
    # The application and validator consistently target the corrected R4 4.0.1 core.
    if name == 'hl7.fhir.r4.core': return '4.0.1'
    if 'x' not in version and '*' not in version: return version
    with urlopen(f'{REGISTRY}/{name}', timeout=60) as response: metadata = json.load(response)
    prefix = version.replace('x', '').replace('*', '')
    versions = []
    for candidate in metadata['versions']:
        try:
            parsed = Version(candidate)
            if candidate.startswith(prefix) and not parsed.is_prerelease: versions.append((parsed, candidate))
        except InvalidVersion: pass
    if not versions: raise ValueError('Cannot resolve dependency version')
    return max(versions)[1]


def fetch_all():
    DEST.mkdir(parents=True, exist_ok=True)
    manifest_path = ROOT / 'backend/app/fhir/package-manifest.json'
    expected = json.loads(manifest_path.read_text(encoding='utf-8')) if manifest_path.exists() and '--refresh' not in sys.argv else {}
    manifest, pending = {}, list(PINNED)
    while pending:
        name, version = pending.pop(0)
        if name == 'hl7.fhir.r4.core': version = '4.0.1'
        if 'x' in version or '*' in version:
            prefix = version.replace('x', '').replace('*', '')
            pinned = [key.rsplit('#', 1)[1] for key in expected if key.startswith(name + '#') and key.rsplit('#', 1)[1].startswith(prefix)]
            version = max(pinned, key=Version) if pinned else resolve_version(name, version)
        key = f'{name}#{version}'
        if key in manifest:
            continue
        url = f'{REGISTRY}/{name}/{version}'
        archive = DEST / (key + '.tgz')
        if not archive.exists():
            print('Fetching', key, flush=True)
            try:
                with urlopen(url, timeout=60) as response:
                    archive.write_bytes(response.read())
            except Exception:
                url = f'https://packages.fhir.org/{name}/{version}'
                with urlopen(url, timeout=60) as response:
                    archive.write_bytes(response.read())
        content = archive.read_bytes()
        digest = hashlib.sha256(content).hexdigest()
        if expected and (key not in expected or digest != expected[key]['sha256']):
            raise ValueError('Package checksum differs from the verified package manifest: ' + key)
        target = DEST / key
        stamp = target / '.verified-sha256'
        if not stamp.exists() or stamp.read_text() != digest:
            with tarfile.open(fileobj=io.BytesIO(content), mode='r:gz') as tar:
                for member in tar.getmembers():
                    if not member.isfile(): continue
                    path = (target / member.name).resolve()
                    if not path.is_relative_to(target.resolve()): raise ValueError('Unsafe package archive path')
                    path.parent.mkdir(parents=True, exist_ok=True)
                    with tar.extractfile(member) as stream: path.write_bytes(stream.read())
            stamp.write_text(digest)
        package = json.loads((target / 'package/package.json').read_text(encoding='utf-8-sig'))
        if package['name'] != name or package['version'] != version:
            raise ValueError('Package identity does not match the requested version')
        manifest[key] = {'url': expected.get(key, {}).get('url', url), 'sha256': digest, 'dependencies': package.get('dependencies', {})}
        pending.extend(package.get('dependencies', {}).items())
        print('Verified', key, flush=True)
    (ROOT / 'backend/app/fhir').mkdir(parents=True, exist_ok=True)
    manifest_path.write_text(json.dumps(manifest, indent=2), encoding='utf-8')
    validator = json.loads((ROOT / 'backend/app/fhir/validator-manifest.json').read_text(encoding='utf-8'))
    jar = ROOT / 'data/fhir/validator_cli.jar'
    if not jar.exists():
        with urlopen(validator['url'], timeout=120) as response: jar.write_bytes(response.read())
    if hashlib.sha256(jar.read_bytes()).hexdigest() != validator['sha256']: raise ValueError('Validator checksum mismatch')


if __name__ == '__main__':
    fetch_all()
