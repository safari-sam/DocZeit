"""Resolve existing resource references only against the configured hospital FHIR server."""
import os
import re
from urllib.parse import urlsplit

import httpx


def reference_url(reference, base=None):
    base = (base or os.getenv('FHIR_BASE_URL', 'http://fhir:8080/fhir')).rstrip('/')
    value = reference[len(base) + 1:] if reference.startswith(base + '/') else reference
    # No arbitrary hosts, queries, traversal, histories, or terminology fetches.
    if urlsplit(value).scheme or not re.fullmatch(r'(Patient|Practitioner|Bundle|DocumentReference)/[A-Za-z0-9.-]{1,64}', value):
        return None
    return base + '/' + value


def install_fetcher(engine):
    import jpype
    original = engine.getFetcher()
    interface = jpype.JClass('org.hl7.fhir.services.validation.IValidatorResourceFetcher')
    manager = jpype.JClass('org.hl7.fhir.services.elementmodel.Manager')
    stream = jpype.JClass('java.io.ByteArrayInputStream')
    fmt = jpype.JClass('org.hl7.fhir.model.utilities.formats.FhirFormat').JSON

    def fetch(validator, context, reference):
        url = reference_url(str(reference))
        if url is None:
            return original.fetch(validator, context, reference) if original else None
        # No redirects: reference resolution must never leave the configured server.
        with httpx.Client(timeout=10, trust_env=False, follow_redirects=False) as client:
            response = client.get(url, headers={'Accept': 'application/fhir+json'})
            response.raise_for_status()
            resource = response.json()
        if resource.get('resourceType') != url.rsplit('/', 2)[-2]:
            raise ValueError('FHIR reference type mismatch')
        import json
        data = json.dumps(resource).encode('utf-8')
        return manager.parseSingle(engine.getContext(), stream(jpype.JArray(jpype.JByte)(data)), fmt)

    callbacks = {
        'fetchRaw': lambda *args: None,
        'resolveURL': lambda *args: False,
        'fetchCanonicalResource': lambda *args: None,
        'fetchesCanonicalResource': lambda *args: False,
        'fetchCanonicalResourceVersions': lambda *args: jpype.JClass('java.util.HashSet')(),
        'setLocale': lambda *args: proxy,
    }
    if original:
        callbacks.update({str(method.getName()): getattr(original, str(method.getName()))
                          for method in interface.class_.getMethods()})
    callbacks['fetch'] = fetch
    proxy = jpype.JProxy(interface, dict=callbacks)
    engine.setFetcher(proxy)
    return proxy  # Keep the Python callbacks alive for the engine's lifetime.
