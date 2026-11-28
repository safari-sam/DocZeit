from fractions import Fraction
from urllib.parse import urlencode
from ..pipeline.postprocess import schema_units

def reference(resource_type, system, value):
    return {'reference': resource_type + '?' + urlencode({'identifier': system + '|' + value}), 'type': resource_type, 'identifier': {'system': system, 'value': value}}


def coding(system, code):
    return {'coding': [{'system': system, 'code': code}]}


def stated(field):
    return field.value if field.state == 'stated' and field.value is not None else None


def apply_item_date(resource,item):
    from ..pipeline.dates import date_iso
    value=date_iso(item.parsed_date) if stated(item.date_text) else None
    if not value:return
    if item.type=='diagnosis':resource['onsetDateTime']=value
    elif item.date_kind in {'since','stopped'}:
        resource.pop('_effectiveDateTime',None)
        resource['effectivePeriod']={'start' if item.date_kind=='since' else 'end':value}


def dosages(item, config):
    schema, route = stated(item.schema), stated(item.route)
    if not schema and item.table_dosage:
        doses=[]
        for intake in item.table_dosage:
            value={'Â½':.5,'Â¼':.25,'Â¾':.75}.get(intake.value)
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
        numbers = {'Â½': .5, 'Â¼': .25, 'Â¾': .75}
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

