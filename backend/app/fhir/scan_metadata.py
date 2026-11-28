"""Versioned source metadata stored in standard FHIR Annotation.text and meta.tag."""
import json
from uuid import NAMESPACE_URL, uuid5

PREFIX = 'Clinical Capture source v1: '


def transfer_identity(case_id, config):
    return str(uuid5(NAMESPACE_URL, config['identifiers']['bundle'] + '|' + case_id))


def transfer_system(config):
    return config['identifiers']['bundle'] + '/transfer'


def source_note(item):
    data = {'page': item.source.page, 'quote': item.source.quote}
    if 'warn:source_reviewed' in item.flags:
        data['source_review_acknowledged']=True
        data['machine_grounded']=item.grounded
        data['review_warnings']=[flag for flag in item.flags if flag.startswith('warn:')]
    if item.sources:data['sources']=[s.model_dump(mode='json') for s in item.sources]
    if item.section:data['section']=item.section
    if item.date_text.value:
        data['date_text']=item.date_text.value
        if item.parsed_date:data['parsed_date']=item.parsed_date.model_dump(exclude_none=True)
        if item.date_kind:data['date_kind']=item.date_kind
    if item.type == 'medication':
        data.update(name=item.name.value if item.name.state == 'stated' else None,
                    strength=item.strength.value if item.strength.state == 'stated' else None)
    else: data['certainty'] = item.certainty
    return {'text': PREFIX + json.dumps(data, ensure_ascii=False)}


def read_source(resource):
    for note in resource.get('note', []):
        text = note.get('text', '')
        if text.startswith(PREFIX):
            try:
                data = json.loads(text[len(PREFIX):])
                if isinstance(data, dict): return data
            except (ValueError, TypeError): pass
    return {}
