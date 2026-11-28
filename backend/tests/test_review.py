from io import BytesIO
from pathlib import Path
import shutil

from PIL import Image
import pytest
from fastapi.testclient import TestClient

from app.main import app, cases, uploads
from app.imaging import normalize_bbox

client = TestClient(app)
ROOT = Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def clean(monkeypatch):
    monkeypatch.setenv('DEMO_FALLBACK', 'true')
    cases.clear()
    yield
    for folder in uploads.values():
        shutil.rmtree(folder, ignore_errors=True)
    uploads.clear()
    cases.clear()


def reviewed_case(identity='match', image=None):
    cid = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    if image:
        assert client.post(f'/cases/{cid}/pages', files={'file': ('fictional.png', image, 'image/png')}).status_code == 200
    client.post(f'/cases/{cid}/process')
    cases[cid].identity_check = identity
    return cid, cases[cid]


def test_confirm_all_skips_blocks_but_confirms_warnings():
    cid, case = reviewed_case()
    case.items[0].flags = ['warn:low_ocr_confidence']
    version = case.version
    response = client.post(f'/cases/{cid}/confirm-all', json={'item_ids': [item.id for item in case.items]})
    assert response.status_code == 200
    data = response.json()
    assert data['skipped_item_ids'] == ['med-4']
    assert sum(item['review_status'] == 'confirmed' for item in data['items']) == 5
    assert case.items[3].review_status == 'pending'
    assert case.items[3].flags == ['handwritten', 'block:unresolved']
    assert data['version'] == version + 1
    assert case.items[0].edit_history[0].by == 'prac-demo-1'
    again = client.post(f'/cases/{cid}/confirm-all', json={'item_ids': [item.id for item in case.items]})
    assert again.json()['version'] == data['version']


def test_confirmation_restores_legacy_low_quality_values_without_hiding_the_warning():
    cid,case=reviewed_case()
    item=case.items[0]
    item.flags=['warn:low_ocr_confidence'];item.grounded=True
    item.name.state='unreadable';item.strength.state='unreadable';item.schema.state='unreadable'
    quote=item.source.quote
    response=client.post(f'/cases/{cid}/confirm-all',json={'item_ids':[item.id]})
    assert response.status_code==200
    updated=next(i for i in response.json()['items'] if i['id']==item.id)
    assert updated['name']['state']=='stated' and updated['schema']=={'value':'1-0-0','state':'stated'}
    assert updated['source']['quote']==quote and 'warn:low_ocr_confidence' in updated['flags']
    assert any(h['field']=='schema' for h in updated['edit_history'])


@pytest.mark.parametrize('identity', ['mismatch', 'not_found', None])
def test_confirm_all_requires_identity(identity):
    cid, case = reviewed_case(identity)
    before = case.version
    assert client.post(f'/cases/{cid}/confirm-all', json={'item_ids': [item.id for item in case.items]}).status_code == 409
    assert case.version == before
    assert all(item.review_status == 'pending' for item in case.items)


def test_identity_confirmation_audited_idempotent():
    cid, case = reviewed_case('not_found')
    before = case.version
    response = client.post(f'/cases/{cid}/identity/confirm')
    assert response.status_code == 200
    assert case.identity_confirmed
    assert case.identity_confirmed_by == 'prac-demo-1'
    assert case.identity_confirmed_at
    assert case.version == before + 1
    repeated = client.post(f'/cases/{cid}/identity/confirm').json()
    assert repeated['version'] == case.version
    assert repeated['identity_confirmed_at'] == response.json()['identity_confirmed_at']
    assert client.post(f'/cases/{cid}/confirm-all', json={'item_ids': ['med-1']}).status_code == 200


def test_mismatch_can_be_acknowledged_without_overwriting_stored_patient():
    cid, case = reviewed_case('mismatch')
    case.flags.append('block:identity_mismatch')
    patient=case.patient.model_dump()
    found=case.identity_found_text
    assert client.post(f'/cases/{cid}/approve').status_code == 409
    response=client.post(f'/cases/{cid}/identity/confirm')
    assert response.status_code == 200
    assert case.identity_confirmed and case.identity_confirmed_by == 'prac-demo-1'
    assert case.identity_check == 'mismatch' and case.identity_found_text == found
    assert case.patient.model_dump() == patient
    assert 'block:identity_mismatch' not in case.flags
    assert 'warn:identity_mismatch_reviewed' in case.flags
    assert client.post(f'/cases/{cid}/confirm-all',json={'item_ids':['med-1']}).status_code == 200
    assert client.patch(f'/cases/{cid}/items/med-1',json={'review_status':'confirmed','editor_save':True}).status_code == 200
    for item in case.items:
        assert client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'rejected'}).status_code == 200
    assert client.post(f'/cases/{cid}/approve').status_code == 200
    assert case.patient.model_dump() == patient


def test_editor_save_resolves_manual_blocks_with_history_and_immutable_source():
    cid, case = reviewed_case()
    item = case.items[3]
    item.flags = ['handwritten', 'block:handwritten_needs_manual_review', 'block:quote_not_found']
    source = item.source.model_dump()
    assert client.patch(f'/cases/{cid}/items/{item.id}', json={'review_status': 'confirmed'}).status_code == 409
    before = case.version
    response = client.patch(f'/cases/{cid}/items/{item.id}', json={
        'review_status': 'confirmed', 'editor_save': True,
        'fields': {'name': {'value': 'Ramipril', 'state': 'stated'}, 'strength': {'value': '5 mg', 'state': 'stated'}},
    })
    assert response.status_code == 200
    updated = response.json()['items'][3]
    assert updated['review_status'] == 'edited'
    assert updated['flags'] == ['handwritten', 'warn:handwritten_reviewed']
    assert updated['source'] == source
    assert not updated['grounded']  # Manual review must not claim machine grounding.
    assert response.json()['version'] == before + 1
    history = {entry['field']: entry for entry in updated['edit_history']}
    assert history['name']['old_value']['state'] == 'unreadable'
    assert history['name']['new_value'] == {'value': 'Ramipril', 'state': 'stated'}
    assert history['flags']['old_value'] == item.flags
    assert history['flags']['new_value'] == ['handwritten', 'warn:handwritten_reviewed']
    assert all(entry['by'] == 'prac-demo-1' and entry['at'] for entry in history.values())


def test_unchanged_editor_save_confirms_and_not_stated_state_preserved():
    cid, case = reviewed_case()
    item = case.items[0]
    response = client.patch(f'/cases/{cid}/items/{item.id}', json={'review_status': 'confirmed', 'editor_save': True, 'fields': {'name': item.name.model_dump()}})
    assert response.status_code == 200
    assert response.json()['items'][0]['review_status'] == 'confirmed'
    response = client.patch(f'/cases/{cid}/items/{item.id}', json={'review_status': 'confirmed', 'editor_save': True, 'fields': {'route': {'value': None, 'state': 'not_stated'}}})
    assert response.json()['items'][0]['route'] == {'value': None, 'state': 'not_stated'}
    assert response.json()['items'][0]['review_status'] == 'edited'


@pytest.mark.parametrize('resolution', ['save', 'reject'])
def test_approval_requires_resolution_and_identity(resolution):
    cid, case = reviewed_case('not_found')
    assert client.post(f'/cases/{cid}/approve').status_code == 409
    client.post(f'/cases/{cid}/identity/confirm')
    client.post(f'/cases/{cid}/confirm-all', json={'item_ids': [item.id for item in case.items]})
    assert client.post(f'/cases/{cid}/approve').status_code == 409
    if resolution == 'save':
        response = client.patch(f'/cases/{cid}/items/med-4', json={'review_status': 'confirmed', 'editor_save': True})
    else:
        response = client.patch(f'/cases/{cid}/items/med-4', json={'review_status': 'rejected', 'reason': 'Cannot verify the handwritten source'})
    assert response.status_code == 200
    if resolution == 'reject':
        assert response.json()['items'][3]['flags'] == ['handwritten', 'block:unresolved']
        assert response.json()['items'][3]['rejection_reason']
    assert case.review_completed_at
    assert client.post(f'/cases/{cid}/approve').status_code == 200
    assert client.patch(f'/cases/{cid}/items/med-1', json={'review_status': 'confirmed', 'editor_save': True}).status_code == 409


@pytest.mark.parametrize('width,height,points', [(8, 10, [1, 2, 4, 2, 4, 6, 1, 6]), (800, 1000, [100, 200, 400, 200, 400, 600, 100, 600])])
def test_normalize_pdf_inches_and_image_pixels(width, height, points):
    assert normalize_bbox(points, width, height) == pytest.approx([.125, .2, .5, .6])
    assert normalize_bbox(points, 0, height) is None


def test_crop_pixel_geometry_padding_and_size():
    image = Image.new('RGB', (2000, 1000), 'white')
    image.paste('black', (500, 250, 1500, 750))
    content = BytesIO(); image.save(content, format='PNG')
    cid, case = reviewed_case(image=content.getvalue())
    case.items[0].source.bbox = [.25, .25, .75, .75]
    response = client.get(f'/cases/{cid}/items/med-1/crop')
    assert response.status_code == 200
    assert response.headers['content-type'] == 'image/jpeg'
    assert response.headers['cache-control'] == 'no-store'
    crop = Image.open(BytesIO(response.content))
    assert crop.size == (1080, 540)
    assert max(crop.getpixel((540, 270))) < 20
    case.items[0].source.bbox = [0, 0, 1, 1]
    crop = Image.open(BytesIO(client.get(f'/cases/{cid}/items/med-1/crop').content))
    assert crop.width == 1200


def test_pdf_display_and_crop_are_raster_images():
    cid = client.post('/cases',json={'patient_id':'pat-demo-1','encounter_id':'enc-demo-1'}).json()['id']
    pdf = (ROOT / 'fixtures/letters/letter_clean.pdf').read_bytes()
    client.post(f'/cases/{cid}/pages', files={'file': ('test.pdf', pdf, 'application/pdf')})
    client.post(f'/cases/{cid}/process')
    case = cases[cid]
    case.items[0].source.bbox = [.05, .1, .8, .3]
    image = client.get(f'/cases/{cid}/pages/1/image')
    assert image.status_code == 200
    assert image.headers['content-type'] == 'image/png'
    raster = Image.open(BytesIO(image.content))
    assert 1200 < raster.width < 1300  # A4 at about 150 dpi.
    crop = client.get(f'/cases/{cid}/items/med-1/crop')
    assert crop.status_code == 200
    assert Image.open(BytesIO(crop.content)).format == 'JPEG'


def test_invalid_item_ids_and_unprinted_icd_code_rejected():
    cid, case = reviewed_case()
    version = case.version
    assert client.post(f'/cases/{cid}/confirm-all', json={'item_ids': ['missing']}).status_code == 422
    assert client.post(f'/cases/{cid}/confirm-all', json={'item_ids': ['med-1', 'med-1']}).status_code == 422
    assert client.patch(f'/cases/{cid}/items/dx-1', json={'review_status': 'confirmed', 'editor_save': True, 'fields': {'icd10gm_suggestion': {'code': 'X99', 'display': 'invented'}}}).status_code == 422
    assert case.version == version


def test_handwriting_requires_separate_audited_acknowledgment_and_preserves_source():
    cid,case=reviewed_case()
    item=case.items[0];item.flags=['handwritten','warn:handwritten_check_source']
    source=item.source.model_dump()
    quote=item.name.model_dump()
    normal=client.post(f'/cases/{cid}/confirm-all',json={'item_ids':[item.id]}).json()
    assert normal['skipped_item_ids']==[item.id] and item.review_status=='pending'
    assert client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed'}).status_code==409
    response=client.post(f'/cases/{cid}/confirm-all',json={'item_ids':[item.id],'handwriting_reviewed':True})
    assert response.status_code==200 and not response.json()['skipped_item_ids']
    updated=case.items[0]
    assert updated.review_status=='confirmed' and 'warn:handwritten_reviewed' in updated.flags
    assert updated.source.model_dump()==source and updated.name.model_dump()==quote
    assert updated.edit_history[-1].by=='prac-demo-1'
    assert any(a['action']=='handwritten_items_confirmed' and a['item_ids']==[item.id] for a in case.audit_log)
    version=case.version
    client.post(f'/cases/{cid}/confirm-all',json={'item_ids':[item.id],'handwriting_reviewed':True})
    assert case.version==version


def test_unclear_handwriting_cannot_be_bulk_acknowledged_or_have_detection_removed():
    cid,case=reviewed_case()
    item=case.items[0];item.flags=['handwritten','block:handwritten_unclear']
    source=item.source.model_dump()
    response=client.post(f'/cases/{cid}/confirm-all',json={'item_ids':[item.id],'handwriting_reviewed':True})
    assert response.json()['skipped_item_ids']==[item.id]
    assert case.items[0].review_status=='pending'
    assert client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed','editor_save':True,'fields':{'flags':[]}}).status_code==409
    response=client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed','editor_save':True})
    assert response.status_code==200
    updated=case.items[0]
    assert 'block:handwritten_unclear' not in updated.flags
    assert 'handwritten' in updated.flags and 'warn:handwritten_reviewed' in updated.flags
    assert updated.source.model_dump()==source


def test_excluding_unclear_handwriting_retains_source_and_flags():
    cid,case=reviewed_case()
    item=case.items[0];item.flags=['handwritten','block:handwritten_unclear']
    source=item.source.model_dump()
    response=client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'rejected'})
    assert response.status_code==200
    assert case.items[0].review_status=='rejected'
    assert case.items[0].source.model_dump()==source
    assert 'block:handwritten_unclear' in case.items[0].flags


def test_late_reader_warning_reopens_confirmed_items_without_changing_values():
    from app.main import apply_reader_report
    from app.models import SecondReader,ReaderFinding
    cid,case=reviewed_case();item=case.items[0]
    item.review_status='confirmed';source=item.source.model_dump();name=item.name.model_dump()
    report=SecondReader(status='complete',findings=[ReaderFinding(id='r1',item_id=item.id,page=1,kind='disagreement',field='strength',first='5 mg',second='50 mg')])
    apply_reader_report(cid,report,case.created_by)
    assert item.review_status=='pending' and item.name.model_dump()==name and item.source.model_dump()==source
    assert item.edit_history[-1].by=='system:second_reader'
    case.status='approved';item.review_status='confirmed'
    apply_reader_report(cid,report,case.created_by)
    assert case.second_reader.late and item.review_status=='confirmed'
    case.status='transferred'
    apply_reader_report(cid,report,case.created_by)
    assert case.second_reader.late and not case.second_reader.findings


def test_reader_results_from_an_older_processing_run_are_ignored(monkeypatch):
    import app.main as main
    from app.models import Page
    from app.pipeline.page_jobs import Job
    cid,case=reviewed_case()
    page=Page(page_no=1,filename='fictional.png',content_type='image/png',uploaded_at=case.created_at)
    case.pages=[page]
    old=Job(cid,page);new=Job(cid,page)
    main.page_queue.jobs[(cid,page.id)]=new
    main.page_queue.cancel(old)
    version=case.version
    assert main.page_queue.publish(old,item_count=99,job_status='done') is False
    assert case.second_reader.status=='disabled' and case.version==version
    assert page.item_count==0
    main.page_queue.discard(cid)


def test_individual_ok_acknowledges_source_concerns_without_editing_or_claiming_grounding():
    cid,case=reviewed_case()
    item=case.items[0];item.flags=['handwritten','block:quote_not_found','block:handwritten_unclear'];item.grounded=False
    original=item.name.model_dump();quote=item.source.model_dump()
    # Ordinary PATCH and bulk confirmation cannot silently resolve the concern.
    assert client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed'}).status_code==409
    response=client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed','source_reviewed':True})
    assert response.status_code==200
    updated=case.items[0]
    assert updated.review_status=='confirmed' and updated.name.model_dump()==original
    assert updated.source.model_dump()==quote and updated.grounded is False
    assert not any(f.startswith('block:') for f in updated.flags)
    assert 'warn:source_reviewed:quote_not_found' in updated.flags
    assert 'warn:source_reviewed:handwritten_unclear' in updated.flags
    from app.fhir.scan_metadata import source_note,read_source
    metadata=read_source({'note':[source_note(updated)]})
    assert metadata['source_review_acknowledged'] and metadata['machine_grounded'] is False
    assert 'warn:source_reviewed:quote_not_found' in metadata['review_warnings']
    assert any(h.field=='flags' and 'block:quote_not_found' in h.old_value for h in updated.edit_history)
    assert case.audit_log[-1]['action']=='item_source_acknowledged'
    assert client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed','source_reviewed':True,'fields':{'name':{'value':'changed','state':'stated'}}}).status_code==422


def test_individual_ok_still_requires_patient_identity_and_authenticated_review():
    cid,case=reviewed_case('not_found');item=case.items[0]
    assert client.patch(f'/cases/{cid}/items/{item.id}',json={'review_status':'confirmed','source_reviewed':True}).status_code==409
