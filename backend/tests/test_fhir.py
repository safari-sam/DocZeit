import importlib
import json
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock
from datetime import datetime, timezone
import pytest
from app.config import DEMO_CONTEXT
from app.models import Case, DiagnosisItem, MedicationItem, ICDSelection, User
from app.fhir.approved import from_case
from app.fhir.adapters.isik_r4 import build_bundle, certainty_values, dosages
from app.fhir.settings import get_config
from app.fhir.validation import parse_outcome
from app.terminology.icd10gm import normalize, read_txt, search_icd10gm, validate_icd10gm
from app.terminology.suggest import choose_icd10gm
from app.pipeline.clients import PipelineError

ROOT = Path(__file__).resolve().parents[2]


def items():
    data = json.loads((ROOT / 'fixtures/sample_extraction.json').read_text())
    return [MedicationItem.model_validate(i) if i['type'] == 'medication' else DiagnosisItem.model_validate(i) for i in data]


@pytest.mark.parametrize('certainty,verification,clinical', [('G','confirmed','active'), ('V','provisional','active'), ('Z','confirmed','resolved'), ('A','refuted',None)])
def test_certainty(certainty, verification, clinical):
    v, c, extension = certainty_values(certainty, get_config())
    assert (v,c) == (verification,clinical)
    assert extension['valueCoding']['code'] == certainty
    assert extension['url'] == 'http://fhir.de/StructureDefinition/icd-10-gm-diagnosesicherheit'


def test_dosage_structured_and_as_needed():
    med = items()[0]
    med.schema.value = med.units_per_intake.value = '1-0-1'
    med.units_per_intake.state = 'stated'
    result = dosages(med, get_config())
    assert [r['timing']['repeat']['when'] for r in result] == [['MORN'], ['EVE']]
    assert [r['doseAndRate'][0]['doseQuantity']['value'] for r in result] == [1,1]
    assert all(r['text'] == '1-0-1' for r in result)
    med.schema.value = 'b.B.'
    result = dosages(med, get_config())
    assert result[0]['text'] == 'b.B.' and 'timing' not in result[0]


def test_bundle_filters_rejected_and_uses_conditional_references():
    reviewed = items()
    for item in reviewed: item.review_status = 'confirmed'
    reviewed[0].review_status = 'rejected'
    case = Case(id='CASE-TEST', patient_id='pat-demo-1', practitioner_id='prac-demo-1', created_at=datetime.now(timezone.utc), started_at=datetime.now(timezone.utc), items=reviewed,
                created_by=User(username='mfa.demo', display_name='Maria Schmidt', role='mfa', practitioner_id='prac-mfa-demo'),
                approved_by=User(username='dr.demo', display_name='Dr. Demo Clinician', role='physician', practitioner_id='prac-demo-1'))
    approved = from_case(case, DEMO_CONTEXT['patient'], DEMO_CONTEXT['practitioner'], b'%PDF-source')
    bundle = build_bundle(approved, get_config())
    assert all(e['request']['ifNoneExist'] for e in bundle['entry'])
    assert not any(e['resource'].get('code',{}).get('text') == 'Ramipril 5 mg' for e in bundle['entry'])
    for entry in bundle['entry']:
        resource = entry['resource']
        if 'subject' in resource: assert resource['subject']['reference'].startswith('Patient?identifier=')
        if resource['resourceType'] in {'Binary','Provenance'}:
            assert 'identifier' not in resource and '_tag=' in entry['request']['ifNoneExist']
        else: assert resource['identifier'][0]['value'].startswith('CASE-TEST-')
    provenance = next(e['resource'] for e in bundle['entry'] if e['resource']['resourceType'] == 'Provenance')
    agents = {agent['type']['coding'][0]['code']: agent['who']['identifier']['value'] for agent in provenance['agent']}
    assert agents == {'enterer': 'prac-mfa-demo', 'verifier': 'prac-demo-1'}
    assert bundle == build_bundle(approved, get_config())


def test_catalogue_normalization_and_terminal_codes(tmp_path,monkeypatch):
    # Keep this demo-search regression deterministic after a full local install.
    import clinical_terminology.icd10gm as catalogue_module
    fixture=json.loads((ROOT/'fixtures/icd10gm_demo_subset.json').read_text(encoding='utf-8'))
    monkeypatch.setattr(catalogue_module,'load_catalogue',lambda:({r['code']:r for r in fixture['codes']},True))
    assert normalize('V.a. Übergewicht') == normalize('Verdacht auf Uebergewicht')
    assert normalize('Z.n. Fraktur') == normalize('Zustand nach Fraktur')
    assert normalize('Vaskulitis') == 'vaskulitis'
    assert normalize('ZNS') == 'zns'
    (tmp_path / 'codes.txt').write_text('Kode;Titel;Terminal\nI10;Hypertonie;0\nI10.90;Essentielle Hypertonie;1\n', encoding='utf-8')
    loaded = read_txt(tmp_path)
    assert not loaded['I10']['terminal'] and loaded['I10.90']['terminal']
    assert validate_icd10gm('I10.90') and not validate_icd10gm('X99.999')
    candidates = search_icd10gm('Arterielle Hypertonie')
    assert len(candidates) == 5 and all(validate_icd10gm(c['code']) for c in candidates)
    assert 'I10.90' in [c['code'] for c in candidates]


def test_headerless_catalogue_uses_numbered_readme_title(tmp_path):
    (tmp_path / 'readme.txt').write_text('3. Titel des Kodes', encoding='utf-8')
    (tmp_path / 'codes.TXT').write_text('1;J18.9;Pneumonie, nicht naeher bezeichnet;irrelevant long auxiliary text\n', encoding='utf-8')
    assert read_txt(tmp_path)['J18.9']['display'] == 'Pneumonie, nicht naeher bezeichnet'


@pytest.mark.parametrize('choice,allowed', [('I10.90',True), ('E11.90',False), (None,True), ('X99.999',False)])
def test_llm_choice_cannot_escape_candidates(monkeypatch, choice, allowed):
    client = MagicMock()
    client.chat.completions.create.return_value = NS(choices=[NS(finish_reason='stop', message=NS(refusal=None, content=json.dumps({'code':choice})))])
    monkeypatch.setattr(importlib.import_module('app.terminology.suggest'), 'make_llm_client', lambda _:client)
    args = ('Hypertonie', [{'code':'I10.90','display':'Essentielle Hypertonie'}], NS(deployment='gpt-4.1'), NS(mask=lambda value:value))
    if allowed: assert choose_icd10gm(*args) == choice
    else:
        with pytest.raises(PipelineError): choose_icd10gm(*args)
    schema = client.chat.completions.create.call_args.kwargs['response_format']['json_schema']
    assert schema['strict'] and schema['schema']['properties']['code']['anyOf'][0]['enum'] == ['I10.90']


def test_validation_outcome_sanitizes_provider_values():
    report = parse_outcome({'resourceType':'OperationOutcome','issue':[{'severity':'error','code':'required','diagnostics':'secret document text', 'expression':['Bundle.entry[0]']}]})
    assert report['errors']['count'] == 1 and report['complete']
    assert 'secret' not in json.dumps(report)


def test_official_bfarm_metadata_uses_documented_columns_and_skips_statistical_lists(tmp_path):
    rows=[
      '3;N;X;01;A00;A00.-;A00;A00;Fictional category;Category;;;V;V',
      '4;T;X;01;A00;A00.0;A00.0;A000;Fictional complete title;Much longer parent title that must not replace the class title;Child;;P;P',
    ]
    (tmp_path/'icd10gm2026syst_kodes.txt').write_text('\n'.join(rows),encoding='utf-8')
    (tmp_path/'mortl1_2026.txt').write_text('A00.0;Incorrect statistical label',encoding='utf-8')
    loaded=read_txt(tmp_path)
    assert loaded['A00.0']['display']=='Fictional complete title'
    assert loaded['A00.0']['terminal'] is True and loaded['A00']['terminal'] is False
    (tmp_path/'icd10gm2026syst_kodes.txt').write_text('unexpected;columns',encoding='utf-8')
    with pytest.raises(ValueError,match='Unexpected BfArM'):read_txt(tmp_path)
