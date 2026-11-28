import importlib
import json
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import MagicMock

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader, PdfWriter

from app.config import AzureSettings, DEMO_CONTEXT
from app.main import app, cases, uploads
from app.models import OcrLine, OcrPage
from app.pipeline.clients import PipelineError, retry_once, make_llm_client
from app.pipeline.contracts import Extraction, RawMedication, RawDiagnosis
from app.pipeline.grounding import ground
from app.pipeline.identity import check_identity
from app.pipeline.masking import Masker
from app.pipeline.ocr import convert_result
from app.pipeline.postprocess import certainty, medication_status, postprocess, schema_units

PATIENT = DEMO_CONTEXT['patient']
ROOT = Path(__file__).resolve().parents[2]
client = TestClient(app)


def medication(**changes):
    return RawMedication.model_validate(dict(type='medication', line_ids=['p1-l1'], quote='Ramipril 5 mg 1-0-0', name='Ramipril', strength='5 mg', schema='1-0-0', dose_form=None, route=None, med_status_text=None, **{}) | changes)


def ocr_page(text='Ramipril 5 mg 1-0-0', handwritten=False, confidence=.99):
    return OcrPage(page_no=1, width=8, height=11, unit='inch', lines=[OcrLine(id='p1-l1', text=text, polygon=[1, 2, 4, 2, 4, 3, 1, 3], min_word_confidence=confidence, handwritten=handwritten)])


def item_for(raw, page):
    return ground(postprocess(raw, page.lines, 1), raw, [page])


@pytest.mark.parametrize('quote', ['Ramipril 5 mg 1-0-0', 'Ramipril  5\nmg  1-0-0'])
def test_grounding_whitespace_only(quote):
    item = item_for(medication(quote=quote), ocr_page())
    assert item.grounded
    assert item.source.quote == quote
    assert item.source.bbox == pytest.approx([1 / 8, 2 / 11, 4 / 8, 3 / 11])


@pytest.mark.parametrize('quote', ['ramipril 5 mg 1-0-0', 'Ramipril 50 mg 1-0-0', '', 'Ramipril 5 mg 1–0–0'])
def test_grounding_rejects_changed_content(quote):
    item = item_for(medication(quote=quote), ocr_page())
    assert not item.grounded
    assert 'block:quote_not_found' in item.flags
    assert item.confidence <= .3


def test_grounding_value_and_missing_line():
    item = item_for(medication(strength='50 mg'), ocr_page())
    assert 'warn:value_not_in_quote:strength' in item.flags
    assert item.strength.value == '50 mg'  # Flag, never silently rewrite clinical content.
    raw = medication(line_ids=['p9-l9'])
    assert not item_for(raw, ocr_page()).grounded


def test_handwritten_low_confidence_states():
    item = item_for(medication(), ocr_page(handwritten=True, confidence=.5))
    assert item.grounded
    assert 'handwritten' in item.flags
    assert 'block:handwritten_unclear' in item.flags
    assert 'warn:low_ocr_confidence' in item.flags
    assert item.name.state == 'stated' and item.name.value == 'Ramipril'
    assert item.route.state == 'not_stated'
    assert item.confidence <= .3


def test_explicit_weekly_table_schedule_is_prefilled_without_inventing_missing_fields():
    quote='Colecalciferol | 20.000 IE | Ix wöchentlich (sonntags) | -> weiter (L)'
    page=ocr_page(quote,handwritten=True,confidence=.5)
    page.lines[0].table_headers=['Wirkstoff','Stärke','Dosierung','Hinweis']
    page.lines[0].table_cells=['Colecalciferol','20.000 IE','Ix wöchentlich (sonntags)','-> weiter (L)']
    raw=medication(quote=quote,name='Colecalciferol',strength='20.000 IE',schema=None)
    item=item_for(raw,page)
    assert item.schema.value=='Ix wöchentlich (sonntags)' and item.schema.state=='stated'
    assert item.name.state=='stated' and item.strength.state=='stated'
    assert item.route.state=='not_stated' and item.dose_form.state=='not_stated'
    assert item.units_per_intake.value is None
    assert item.source.quote==quote and item.source.bbox
    assert 'block:handwritten_unclear' in item.flags
    page.lines[0].table_headers=['Wirkstoff','Stärke','Unbekannt','Hinweis']
    assert item_for(raw,page).schema.value is None
    raw.quote='Colecalciferol 20.000 IE'
    assert item_for(raw,page).schema.value is None


@pytest.mark.parametrize('marker,expected,flag', [('V.a.', 'V', None), ('Verdacht auf', 'V', None), ('Z.n.', 'Z', None), ('Zustand nach', 'Z', None), ('ausgeschlossen', 'A', None), ('Ausschluss', 'A', None), ('DD', 'V', 'warn:differential'), (None, 'G', None)])
def test_certainty(marker, expected, flag):
    value, flags = certainty(marker)
    assert value == expected
    assert flag is None or flag in flags


@pytest.mark.parametrize('marker,expected,flag', [('neu', 'new', None), ('abgesetzt', 'stopped', None), ('pausiert', 'stopped', 'warn:paused'), ('geändert', 'changed', None), ('Dosis erhöht', 'changed', None), ('reduziert', 'changed', None), ('unverändert', 'unchanged', None), (None, 'unknown', None)])
def test_medication_status(marker, expected, flag):
    value, flags = medication_status(marker)
    assert value == expected
    assert flag is None or flag in flags


@pytest.mark.parametrize('value', ['1-0-1', '1-0-0-1', '½-0-½', '0,5-0-1', '1/2-0-1/2'])
def test_standard_schema_preserved(value):
    units, flags = schema_units(value)
    assert units == value
    assert not flags


@pytest.mark.parametrize('value', ['nach Schema', 'b.B.', 'bei Bedarf', 'one daily'])
def test_nonstandard_schema(value):
    units, flags = schema_units(value)
    assert units is None
    assert 'warn:non_standard_schema' in flags


def test_masks_identifiers_not_clinical_content():
    text = 'Patient/in: ERIKA Mustermann, geb. 14.03.1958\nErika, MUSTERMANN; 1958-03-14; 14. März 1958\nA123456789\nTelefon: 089 12345678\n+49 89 12345678\nerika@example.test\nBeispielstraße 12\n80331 München\nRamipril 5 mg 1-0-0\nV.a. Diabetes mellitus Typ 2\nEntlassung: 02.07.2026'
    masker = Masker(PATIENT)
    masked = masker.mask(text)
    for identifier in ['ERIKA', 'Mustermann', 'MUSTERMANN', '14.03.1958', '1958-03-14', '14. März 1958', 'A123456789', '089 12345678', '+49 89 12345678', 'erika@example.test', 'Beispielstraße 12', '80331 München']:
        assert identifier not in masked
    for clinical in ['Ramipril 5 mg 1-0-0', 'V.a. Diabetes mellitus Typ 2', '02.07.2026']:
        assert clinical in masked
    assert masker.restore(masked) == text


@pytest.mark.parametrize('text,expected', [('Patient/in: Erika Mustermann, geb. 14.03.1958', 'match'), ('Pat. Mustermann, Erika, geboren am 14.3.1958', 'match'), ('Herr Max Mustermann, geb. 02.07.1961', 'mismatch'), ('Frau Erika Mustermann, geb. 02.07.1961', 'mismatch'), ('Ramipril 5 mg', 'not_found')])
def test_identity(text, expected):
    state, found, flags, names = check_identity(text, PATIENT)
    assert state == expected
    assert ('block:identity_mismatch' in flags) == (expected == 'mismatch')


def test_identity_ignores_narrative_mentions_of_patient():
    text = 'Patient/in: Erika Mustermann, geb. 14.03.1958\nDie Patientin stellte sich zur Verlaufskontrolle vor.\nPatientin wurde ambulant behandelt.\nFamilienanamnese: Vater mit Diabetes mellitus.'
    state, _, flags, names = check_identity(text, PATIENT)
    assert state == 'match'
    assert names == ['Erika Mustermann']
    assert not flags


@pytest.mark.parametrize('identifier', ['Tel. 08912345', '08912345678', '030 12345', 'Fax: 123456', 'geboren am 02.07.1961', 'geb.02.07.1961', 'Geburtsdatum: 02.07.1961', '14.03.58'])
def test_additional_identifier_formats(identifier):
    masker = Masker(PATIENT)
    masked = masker.mask(identifier)
    assert masked != identifier
    assert masker.restore(masked) == identifier


def test_masking_preserves_five_digit_doses_and_unicode_email():
    clinical = 'Heparin 25000 IE\n10000 Einheiten\nEntlassung: 02.07.2026'
    masker = Masker(PATIENT)
    assert masker.mask(clinical) == clinical
    assert 'müller@example.test' not in masker.mask('müller@example.test')
    assert '80331 münchen' not in masker.mask('80331 münchen')


def test_cross_page_and_marker_invention_blocked():
    page1 = ocr_page()
    page2 = ocr_page()
    page2.page_no = 2
    page2.lines[0].id = 'p2-l1'
    raw = medication(line_ids=['p1-l1', 'p2-l1'])
    item = ground(postprocess(raw, page1.lines + page2.lines, 1), raw, [page1, page2])
    assert not item.grounded
    assert 'block:multiple_source_pages' in item.flags
    item = item_for(medication(med_status_text='neu'), page1)
    assert item.med_status == 'unknown'
    assert 'block:marker_not_in_quote' in item.flags


def test_ocr_timeout_retries_once():
    from app.pipeline.ocr import analyze_document
    sdk = MagicMock()
    sdk.begin_analyze_document.return_value.result.return_value = None
    with pytest.raises(TimeoutError):
        analyze_document(sdk, b'fictional', 'image/png')
    assert sdk.begin_analyze_document.call_count == 2
    assert sdk.begin_analyze_document.return_value.result.call_args.kwargs['timeout'] <= 60


def test_sdk_ocr_tables_handwriting_and_confidence():
    span = NS(offset=0, length=5)
    word = NS(span=span, confidence=.75)
    line = NS(content='Test', spans=[span], polygon=[0, 0, 1, 0, 1, 1, 0, 1])
    cell = NS(row_index=0, column_index=0, content='Test', spans=[span], bounding_regions=[NS(page_number=1, polygon=line.polygon)])
    result = NS(pages=[NS(page_number=1, width=8, height=11, unit='inch', lines=[line], words=[word])], styles=[NS(is_handwritten=True, spans=[span])], tables=[NS(cells=[cell])])
    page = convert_result(result, 3)
    assert [line.id for line in page.lines] == ['p3-l1', 'p3-l2']
    assert all(line.handwritten for line in page.lines)
    assert all(line.min_word_confidence == .75 for line in page.lines)


def test_exactly_one_retry():
    call = MagicMock(side_effect=[TimeoutError(), 'success'])
    assert retry_once(call) == 'success'
    assert call.call_count == 2
    call = MagicMock(side_effect=TimeoutError())
    with pytest.raises(TimeoutError):
        retry_once(call)
    assert call.call_count == 2
    call = MagicMock(side_effect=ValueError())
    with pytest.raises(ValueError):
        retry_once(call)
    assert call.call_count == 1


def test_foundry_client_selection(monkeypatch):
    import openai
    standard, legacy = MagicMock(), MagicMock()
    monkeypatch.setattr(openai, 'OpenAI', standard)
    monkeypatch.setattr(openai, 'AzureOpenAI', legacy)
    settings = AzureSettings('https://ocr.test/', 'secret', 'https://foundry.test/', 'secret', 'gpt-4.1', None, False)
    make_llm_client(settings)
    assert standard.call_args.kwargs['base_url'] == 'https://foundry.test/openai/v1/'
    assert 'api_version' not in standard.call_args.kwargs
    assert standard.call_args.kwargs['timeout'] == 60
    from dataclasses import replace
    make_llm_client(replace(settings, api_version='test-version'))
    assert legacy.call_args.kwargs['api_version'] == 'test-version'


def sdk_result(name):
    lines = [f'Patient/in: {name}, geb. ' + ('14.03.1958' if name == 'Erika Mustermann' else '02.07.1961'),
             'Diagnosen', 'Arterielle Hypertonie', 'V.a. Diabetes mellitus Typ 2', 'Z.n. Appendektomie 1990',
             'Medikation bei Entlassung', 'Ramipril 5 mg 1-0-0', 'Metformin 500 mg 1-0-1 neu', 'Pantoprazol 40 mg 1-0-0 abgesetzt']
    sdk_lines, words, offset = [], [], 0
    for text in lines:
        span = NS(offset=offset, length=len(text))
        sdk_lines.append(NS(content=text, spans=[span], polygon=[1, offset, 4, offset, 4, offset+1, 1, offset+1]))
        words.append(NS(span=span, confidence=.99))
        offset += len(text)+1
    return NS(pages=[NS(page_number=1, width=8, height=11, unit='inch', lines=sdk_lines, words=words)], styles=[], tables=[])


def extraction_result():
    diagnoses = [dict(type='diagnosis', line_ids=[f'p1-l{number}'], quote=text, text=text, certainty_text=marker, icd_code_in_document=None)
                 for number, text, marker in [(3, 'Arterielle Hypertonie', None), (4, 'V.a. Diabetes mellitus Typ 2', 'V.a.'), (5, 'Z.n. Appendektomie 1990', 'Z.n.')]]
    medications = [medication(line_ids=['p1-l7']).model_dump(), medication(line_ids=['p1-l8'], quote='Metformin 500 mg 1-0-1 neu', name='Metformin', strength='500 mg', schema='1-0-1', med_status_text='neu').model_dump(), medication(line_ids=['p1-l9'], quote='Pantoprazol 40 mg 1-0-0 abgesetzt', name='Pantoprazol', strength='40 mg', med_status_text='abgesetzt').model_dump()]
    return dict(items=diagnoses + medications, section_headings=['Diagnosen', 'Medikation bei Entlassung'])


@pytest.fixture
def azure_mocks(monkeypatch):
    import shutil
    monkeypatch.setenv('DEMO_FALLBACK', 'false')
    cases.clear()
    monkeypatch.setattr(importlib.import_module('app.terminology.suggest'), 'choose_icd10gm', lambda *args: None)
    ocr = MagicMock()
    ocr.begin_analyze_document.return_value.result.return_value = sdk_result('Erika Mustermann')
    llm = MagicMock()
    llm.chat.completions.create.return_value = NS(choices=[NS(finish_reason='stop', message=NS(refusal=None, content=json.dumps(extraction_result())))])
    monkeypatch.setattr(importlib.import_module('app.pipeline.ocr'), 'make_ocr_client', lambda settings: ocr)
    monkeypatch.setattr(importlib.import_module('app.pipeline.extract'), 'make_llm_client', lambda settings: llm)
    yield ocr, llm
    for folder in uploads.values():
        shutil.rmtree(folder, ignore_errors=True)
    uploads.clear()
    cases.clear()


def start_letter(filename='letter_clean.pdf'):
    case_id = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    with (ROOT / 'fixtures' / 'letters' / filename).open('rb') as stream:
        assert client.post(f'/cases/{case_id}/pages', files={'file': (filename, stream, 'application/pdf')}).status_code == 200
    response = client.post(f'/cases/{case_id}/process')
    assert response.status_code == 200
    assert response.json()['status'] == 'processing'
    return case_id, client.get(f'/cases/{case_id}').json()


def test_real_pipeline_mocking_both_azure_clients(azure_mocks, caplog):
    ocr, llm = azure_mocks
    case_id, data = start_letter()
    assert data['status'] == 'review'
    assert data['identity_check'] == 'match'
    assert len(data['items']) == 6
    assert all(item['grounded'] for item in data['items'])
    assert [item['certainty'] for item in data['items'] if item['type'] == 'diagnosis'] == ['G', 'V', 'Z']
    assert [item['med_status'] for item in data['items'] if item['type'] == 'medication'] == ['unknown', 'new', 'stopped']
    assert client.get(f'/cases/{case_id}/processing').json()['step'] == 'done'
    assert data['ocr_pages'][0]['lines']
    args = llm.chat.completions.create.call_args.kwargs
    assert args['temperature'] == 0
    assert args['response_format']['json_schema']['strict'] is True
    assert 'Erika' not in args['messages'][1]['content']
    assert 'Mustermann' not in args['messages'][1]['content']
    assert '14.03.1958' not in args['messages'][1]['content']
    assert ocr.begin_analyze_document.call_args.args[0] == 'prebuilt-layout'
    assert ocr.begin_analyze_document.call_args.kwargs['locale'] == 'de-DE'
    assert 'Ramipril' not in caplog.text


def test_wrong_patient_blocks_case(azure_mocks):
    ocr, _ = azure_mocks
    ocr.begin_analyze_document.return_value.result.return_value = sdk_result('Max Mustermann')
    case_id, data = start_letter('letter_wrong_patient.pdf')
    assert data['identity_check'] == 'mismatch'
    assert 'block:identity_mismatch' in data['flags']
    for item in data['items']:
        client.patch(f"/cases/{case_id}/items/{item['id']}", json={'review_status': 'confirmed'})
    assert client.post(f'/cases/{case_id}/approve').status_code == 409


def test_errors_keep_pages_and_never_fallback(azure_mocks):
    ocr, llm = azure_mocks
    ocr.begin_analyze_document.side_effect = ValueError('secret document and key')
    case_id, data = start_letter()
    progress = client.get(f'/cases/{case_id}/processing').json()
    assert progress['step'] == 'error'
    assert 'secret' not in progress['message']
    assert data['status'] == 'capturing'
    assert data['pages']
    assert 'demo_fallback_used' not in data['flags']
    llm.chat.completions.create.assert_not_called()


def test_llm_error_retains_ocr_and_identity(azure_mocks):
    _, llm = azure_mocks
    llm.chat.completions.create.side_effect = ValueError('secret document and key')
    case_id, data = start_letter()
    assert data['processing']['step'] == 'error'
    assert 'secret' not in data['processing']['message']
    assert data['ocr_pages']
    assert data['identity_check'] == 'match'
    assert not data['items']


def test_handwritten_editor_save_resolves_manual_blocks(azure_mocks):
    _, llm = azure_mocks
    case_id, data = start_letter()
    item = cases[case_id].items[0]
    item.flags = ['handwritten', 'block:handwritten_needs_manual_review', 'block:quote_not_found']
    updated = client.patch(f'/cases/{case_id}/items/{item.id}', json={'review_status': 'confirmed', 'editor_save': True}).json()
    assert 'block:handwritten_needs_manual_review' not in updated['items'][0]['flags']
    assert 'handwritten' in updated['items'][0]['flags']
    assert 'block:quote_not_found' not in updated['items'][0]['flags']
    assert any(entry['field'] == 'flags' for entry in updated['items'][0]['edit_history'])


def test_explicit_fallback(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK', 'true')
    case_id = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    response = client.post(f'/cases/{case_id}/process').json()
    assert response['status'] == 'review'
    assert response['flags'] == ['demo_fallback_used']
    assert len(response['items']) == 6
    cases.clear()


def test_multi_page_pdf_expansion(azure_mocks):
    reader = PdfReader(ROOT / 'fixtures/letters/letter_clean.pdf')
    writer = PdfWriter()
    writer.add_page(reader.pages[0]); writer.add_page(reader.pages[0])
    data = BytesIO(); writer.write(data)
    case_id = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    client.post(f'/cases/{case_id}/pages', files={'file': ('two.pdf', data.getvalue(), 'application/pdf')})
    client.post(f'/cases/{case_id}/process')
    case = client.get(f'/cases/{case_id}').json()
    assert [page['page_no'] for page in case['pages']] == [1, 2]
    assert [page['page_no'] for page in case['ocr_pages']] == [1, 2]
    assert len(list(uploads[case_id].glob('*.pdf'))) == 2
    assert len(list(uploads[case_id].glob('*.display.png'))) == 2


def test_missing_credentials_without_fallback(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK', 'false')
    monkeypatch.setenv('AZURE_DOCINTEL_ENDPOINT', '')
    monkeypatch.setenv('AZURE_DOCINTEL_KEY', '')
    case_id, data = start_letter()
    assert client.get(f'/cases/{case_id}/processing').json()['step'] == 'error'
    assert 'configuration is missing' in data['processing']['message']
    import shutil
    shutil.rmtree(uploads.pop(case_id))
    cases.clear()


def test_legible_handwriting_keeps_values_but_requires_a_source_check():
    item=item_for(medication(),ocr_page(handwritten=True,confidence=.99))
    assert item.name.state=='stated' and item.name.value=='Ramipril'
    assert 'handwritten' in item.flags and 'warn:handwritten_check_source' in item.flags
    assert not any(f.startswith('block:handwritten') for f in item.flags)
    assert item.source.bbox is not None
    assert item.source.quote=='Ramipril 5 mg 1-0-0'
