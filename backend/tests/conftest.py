"""Legacy capture tests now sign in and explicitly select their fictional test patient."""
import pytest


@pytest.fixture(autouse=True)
def legacy_capture_account(request,monkeypatch):
    if request.module.__name__.split('.')[-1] not in {'test_api','test_pipeline','test_review','test_transfer_guards'}:
        yield
        return
    from app.models import SelectedPatient
    from app import patients
    client=request.module.client
    client.cookies.clear()
    assert client.post('/auth/login',json={'username':'dr.demo','pin':'2222'}).status_code==200
    monkeypatch.setattr(patients,'selected_patient',lambda pid,eid:SelectedPatient(id=pid,encounter_id=eid,patient_number='pat-demo-1',name='Erika Mustermann',birthDate='1958-03-14',case_number='FALL-26-0001',ward='Internal Medicine A'))
    yield
    client.cookies.clear()


@pytest.fixture(autouse=True)
def isolate_delivery_storage(monkeypatch,tmp_path):
    capture=tmp_path/'capture';capture.mkdir()
    monkeypatch.setenv('CAPTURE_STORAGE_ROOT',str(capture))
    monkeypatch.setenv('CAPTURE_OUTBOX_DIR',str(capture/'outbox'))
    yield
    from app.main import page_queue
    for cid in {key[0] for key in list(page_queue.jobs)}:page_queue.discard(cid)
