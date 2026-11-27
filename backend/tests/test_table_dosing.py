from copy import deepcopy
from types import SimpleNamespace as NS
import pytest
from app.models import OcrLine, OcrPage
from app.pipeline.contracts import RawMedication
from app.pipeline.postprocess import postprocess
from app.pipeline.grounding import ground
from app.pipeline.table_dosing import table_doses
from app.pipeline.ocr import convert_result
from app.fhir.adapters.isik_r4 import dosages
from app.fhir.settings import get_config


def table_line(headers=None,values=None):
    headers=headers or ['Medikament','Stärke','morgens','mittags','abends','zur Nacht','Status']
    values=values or ['Torasemid','20 mg','1','0\n:unselected:','0\n:unselected:','0\n:unselected:','Dosis erhöht']
    return OcrLine(id='p1-l1',text=' | '.join(values),polygon=[0,0,1,0,1,1,0,1],min_word_confidence=.35,handwritten=False,table_headers=headers,table_cells=values)


def medication(line,**changes):
    raw=RawMedication(type='medication',line_ids=[line.id],quote=line.text,name='Torasemid',strength='20 mg',dose_form=None,schema=None,route=None,med_status_text='Dosis erhöht')
    return raw.model_copy(update=changes)


def test_low_scan_quality_preserves_actual_values_and_copies_explicit_table_doses():
    line=table_line();raw=medication(line)
    item=ground(postprocess(raw,[line],1),raw,[OcrPage(page_no=1,width=1,height=1,unit='inch',lines=[line])])
    assert item.name.value=='Torasemid' and item.name.state=='stated'
    assert item.strength.value=='20 mg' and item.strength.state=='stated'
    assert item.route.value is None and item.route.state=='not_stated'
    assert item.schema.value is None  # No invented hyphenated schedule.
    assert [(d.when,d.value) for d in item.table_dosage]==[('MORN','1'),('NOON','0'),('EVE','0'),('NIGHT','0')]
    assert item.source.quote==line.text and ':unselected:' in item.source.quote
    assert 'warn:low_ocr_confidence' in item.flags and not any(f.startswith('block:') for f in item.flags)
    dose=dosages(item,get_config())
    assert len(dose)==1 and dose[0]['timing']['repeat']['when']==['MORN']
    assert dose[0]['doseAndRate'][0]['doseQuantity']['value']==1
    assert 'text' not in dose[0]


def test_no_table_dose_is_inferred_without_headers_or_from_a_partial_quote():
    line=table_line();assert table_doses([line],quote='Torasemid 20 mg') is None
    line.table_headers=None;assert table_doses([line]) is None


@pytest.mark.parametrize('value',['?','nach Bedarf','','1/0','-1'])
def test_ambiguous_cells_are_not_converted_into_a_schedule(value):
    line=table_line();line.table_cells[2]=value
    assert table_doses([line]) is None


def test_explicit_written_schedule_takes_precedence_and_source_block_removes_derived_doses():
    line=table_line();raw=medication(line,schema='1-0-0')
    assert postprocess(raw,[line],1).table_dosage is None
    raw=medication(line,quote='Invented text')
    item=ground(postprocess(raw,[line],1),raw,[OcrPage(page_no=1,width=1,height=1,unit='inch',lines=[line])])
    assert not item.grounded and item.table_dosage is None


def test_sdk_header_cells_remain_associated_with_original_rows():
    cells=[]
    for row,values in enumerate([['Name','Stärke','morgens','mittags','abends'],['Torasemid','20 mg','1','0','1']]):
        for col,value in enumerate(values):
            cells.append(NS(row_index=row,column_index=col,column_span=1,kind='columnHeader' if row==0 else 'content',content=value,spans=[],bounding_regions=[NS(page_number=1,polygon=[0,0,1,0,1,1,0,1])]))
    result=NS(pages=[NS(page_number=1,width=1,height=1,unit='inch',words=[],lines=[])],styles=[],tables=[NS(cells=cells)])
    page=convert_result(result,1)
    assert page.lines[1].table_headers==['Name','Stärke','morgens','mittags','abends']
    assert [d.value for d in table_doses([page.lines[1]])]==['1','0','1']


def test_abbreviated_german_headers_from_phone_scan():
    line=table_line(headers=['Wirkstoff','Staerke','mo','mi','ab','nachts','Hinweis'])
    assert [(d.when,d.value) for d in table_doses([line])]==[('MORN','1'),('NOON','0'),('EVE','0'),('NIGHT','0')]


def test_document_date_requires_explicit_label_and_is_not_birth_date():
    from app.pipeline.document_date import document_date
    line=table_line()
    line.text='Herr Test, geb. 02.07.1946 - Entlassungsbericht vom 30.10.2026 - Seite 2'
    page=OcrPage(page_no=1,width=1,height=1,unit='inch',lines=[line])
    assert document_date([page])=='2026-10-30'
    line.text='geb. 02.07.1946'
    assert document_date([page]) is None
