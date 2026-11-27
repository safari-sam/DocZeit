import base64
from fractions import Fraction
from urllib.parse import urlencode
from uuid import NAMESPACE_URL, uuid5
from ...terminology.atc import get_atc
from ...terminology.icd10gm import validate_icd10gm
from ...pipeline.postprocess import schema_units
from ..scan_metadata import source_note, transfer_identity, transfer_system


def reference(resource_type, system, value):
    return {'reference': resource_type + '?' + urlencode({'identifier': system + '|' + value}), 'type': resource_type, 'identifier': {'system': system, 'value': value}}


def coding(system, code):
    return {'coding': [{'system': system, 'code': code}]}


def certainty_values(certainty, config):
    extension = {'url': config['extensions']['diagnosis_certainty'], 'valueCoding': {'system': config['terminology']['certainty_system'], 'code': certainty}}
    verification = {'G': 'confirmed', 'V': 'provisional', 'A': 'refuted', 'Z': 'confirmed'}[certainty]
    clinical = None if certainty == 'A' else 'resolved' if certainty == 'Z' else 'active'
    return verification, clinical, extension


def stated(field):
    return field.value if field.state == 'stated' and field.value is not None else None


def dosages(item, config):
    schema, route = stated(item.schema), stated(item.route)
    if not schema and item.table_dosage:
        doses=[]
        for intake in item.table_dosage:
            value={'½':.5,'¼':.25,'¾':.75}.get(intake.value)
            if value is None:value=float(Fraction(intake.value.replace(',','.')))
            if value<=0:continue
            dose={'timing':{'repeat':{'when':[intake.when]}},'doseAndRate':[{'doseQuantity':{'value':value,'system':'http://unitsofmeasure.org','code':'1','unit':stated(item.dose_form) or 'unit'}}]}
            if route:dose['route']={'text':route}
            doses.append(dose)
        if doses:return doses
    if schema is None and route is None: return []
    units, _ = schema_units(schema)
    result = []
    if units and stated(item.units_per_intake) == schema:
        parts = schema.split('-')
        numbers = {'½': .5, '¼': .25, '¾': .75}
        for index, part in enumerate(parts):
            part = part.strip()
            value = numbers[part] if part in numbers else float(Fraction(part.replace(',', '.')))
            if value <= 0: continue
            dose = {'text': schema, 'timing': {'repeat': {'when': [['MORN', 'NOON', 'EVE', 'NIGHT'][index]]}},
                    'doseAndRate': [{'doseQuantity': {'value': value, 'system': 'http://unitsofmeasure.org', 'code': '1', 'unit': stated(item.dose_form) or 'unit'}}]}
            if route: dose['route'] = {'text': route}
            result.append(dose)
    if not result:
        dose = {}
        if schema: dose['text'] = schema
        if route: dose['route'] = {'text': route}
        if dose: result.append(dose)
    return result


def build_bundle(case, config):
    systems, terms = config['identifiers'], config['terminology']
    patient = reference('Patient', systems['patient'], case.patient['id'])
    encounter = reference('Encounter', systems['encounter'], case.patient['case_number'])
    practitioner = reference('Practitioner', systems['practitioner'], case.practitioner['id'])
    enterer = reference('Practitioner', systems['practitioner'], (case.enterer or case.practitioner)['id'])
    timestamp = case.recorded_at.isoformat()
    entries = []

    def add(kind, item_id, content):
        value = f'{case.case_id}-{item_id}'
        full_url = 'urn:uuid:' + str(uuid5(NAMESPACE_URL, systems['item'] + '|' + value))
        resource = {'resourceType': kind, 'meta': {'profile': [config['profiles'][kind]]}, **content}
        # Binary and Provenance have no identifier element in R4. Their stable tag is searchable.
        if kind in {'Binary', 'Provenance'}:
            resource['meta']['tag'] = [{'system': systems['item'], 'code': value}]
            condition = urlencode({'_tag': systems['item'] + '|' + value})
        else:
            resource['identifier'] = [{'system': systems['item'], 'value': value}]
            condition = urlencode({'identifier': systems['item'] + '|' + value})
        resource['meta'].setdefault('tag', []).append({'system': transfer_system(config), 'code': transfer_identity(case.case_id, config)})
        entries.append({'fullUrl': full_url, 'resource': resource, 'request': {'method': 'POST', 'url': kind, 'ifNoneExist': condition}})
        return {'reference': full_url}

    binary = add('Binary', 'source-binary', {'contentType': 'application/pdf', 'securityContext': patient, 'data': base64.b64encode(case.source_pdf).decode('ascii')})
    document = add('DocumentReference', 'source-document', {'status': 'current', 'type': {'text': 'external letter'}, 'subject': patient, 'date': timestamp,
                   'author': [practitioner], 'context': {'encounter': [encounter]},
                   'content': [{'attachment': {'contentType': 'application/pdf', 'url': binary['reference'], 'title': 'Original external letter', 'size': len(case.source_pdf)}}]})
    for item in case.items:
        if item.type == 'diagnosis':
            code = {'text': stated(item.text)} if stated(item.text) else {'extension': [{'url': config['extensions']['data_absent_reason'], 'valueCode': 'unknown'}]}
            verification, clinical, extension = certainty_values(item.certainty, config)
            if item.icd.code:
                if not validate_icd10gm(item.icd.code): raise ValueError('Unverified ICD code cannot be exported')
                code['coding'] = [{'system': terms['icd_system'], 'version': item.icd.catalogue_version, 'code': item.icd.code, 'display': item.icd.display, 'extension': [extension]}]
            content = {'code': code, 'subject': patient, 'encounter': encounter, 'recordedDate': timestamp, 'recorder': practitioner,
                       'verificationStatus': coding('http://terminology.hl7.org/CodeSystem/condition-ver-status', verification),
                       'evidence': [{'detail': [document]}], 'note': [source_note(item)]}
            if clinical: content['clinicalStatus'] = coding('http://terminology.hl7.org/CodeSystem/condition-clinical', clinical)
            add('Condition', item.id, content)
        else:
            name, strength = stated(item.name), stated(item.strength)
            text = ' '.join(value for value in (name, strength) if value)
            med_code = {'text': text} if text else {'extension': [{'url': config['extensions']['data_absent_reason'], 'valueCode': 'unknown'}]}
            atc = get_atc(name)
            if atc: med_code['coding'] = [{'system': terms['atc_system'], 'version': terms['atc_version'], 'code': atc['code']}]
            medication = {'code': med_code, 'status': 'active'}
            if stated(item.dose_form): medication['form'] = {'text': stated(item.dose_form)}
            med_ref = add('Medication', item.id + '-medication', medication)
            status = {'new': 'active', 'changed': 'active', 'unchanged': 'active', 'stopped': 'stopped', 'unknown': 'unknown'}[item.med_status]
            content = {'status': status, 'medicationReference': med_ref, 'subject': patient, 'context': encounter,
                       'note': [source_note(item)],
                       'dateAsserted': timestamp, 'informationSource': practitioner, 'derivedFrom': [document],
                       '_effectiveDateTime': {'extension': [{'url': config['extensions']['data_absent_reason'], 'valueCode': 'unknown'}]}}
            dose = dosages(item, config)
            if dose: content['dosage'] = dose
            add('MedicationStatement', item.id, content)
    targets = [{'reference': entry['fullUrl']} for entry in entries]
    add('Provenance', 'provenance', {'target': targets, 'recorded': timestamp,
        'activity': {'text': 'transcription from external document'}, 'reason': [{'text': 'transcription from external document'}],
        'agent': [{'type': coding('http://terminology.hl7.org/CodeSystem/provenance-participant-type', 'enterer'), 'who': enterer},
                  {'type': coding('http://terminology.hl7.org/CodeSystem/provenance-participant-type', 'verifier'), 'who': practitioner}],
        'entity': [{'role': 'source', 'what': document}]})
    return {'resourceType': 'Bundle', 'type': 'transaction', 'identifier': {'system': systems['bundle'], 'value': f'{case.case_id}-v{case.version}'}, 'timestamp': timestamp, 'entry': entries}
