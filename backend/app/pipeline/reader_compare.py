"""Conservative page/row-local comparison. Findings never change clinical values."""
import re
from difflib import SequenceMatcher
from fractions import Fraction
from ..models import ReaderFinding, OcrLine
from .table_dosing import table_doses

DOSE=re.compile(r'(?<![\w.,])\d+(?:[.,]\d+)?\s*(?:mg|mcg|ug|\u00b5g|g|ml|IE)(?:\s*/\s*\d+(?:[.,]\d+)?\s*(?:mg|mcg|ug|\u00b5g|g|ml|IE))?(?!\w)',re.I)
SCHEMA=re.compile(r'(?<![\w.,])(?:\d+(?:[.,]\d+)?|[\u00bd\u00bc\u00be]|\d+/\d+)(?:\s*-\s*(?:\d+(?:[.,]\d+)?|[\u00bd\u00bc\u00be]|\d+/\d+)){2,3}(?![\w-])')
MARKER=re.compile(r'\b(?:V\.\s*a\.|Z\.\s*n\.|Verdacht auf|Zustand nach|ausgeschlossen|Ausschluss)',re.I)

def norm(text):return ' '.join(re.sub(r'[|*_`#]',' ',text.casefold()).split())
def compact(text):return re.sub(r'\s+','',norm(text))
def tokens(text):return re.findall(r'[^\W_]+',norm(text),re.U)
def base_name(text):return norm(re.split(r'\(',text,1)[0]).strip()
def marker(text):
    match=MARKER.search(text)
    if not match:return None,None
    value=match.group(0)
    code='V' if compact(value).startswith(('v.','verdacht')) else 'Z' if compact(value).startswith(('z.','zustand')) else 'A'
    return code,value

def rows(text):
    result=[];headers=None
    for original in text.splitlines():
        if not original.strip():continue
        cells=[c.strip() for c in original.strip().strip('|').split('|')] if '|' in original else None
        if cells and all(re.fullmatch(r'[:\- ]*',c) for c in cells):continue
        if cells and any(norm(c) in {'name','wirkstoff','medikament','medication','staerke','st\u00e4rke','strength','mo','morgens'} for c in cells):
            headers=cells;continue
        result.append({'text':original,'cells':cells,'headers':headers if cells and headers and len(cells)==len(headers) else None})
        if not cells:headers=None
    return result

def strength_key(text):
    if not DOSE.fullmatch(text.strip()):return compact(text)
    return [(Fraction(number.replace(',','.')),unit.casefold()) for number,unit in re.findall(r'(\d+(?:[.,]\d+)?)\s*(mg|mcg|ug|\u00b5g|g|ml|IE)',text,re.I)]


def row_strength(row):
    if row['headers']:
        for header,cell in zip(row['headers'],row['cells']):
            if norm(header) in {'staerke','st\u00e4rke','strength'}:return cell
    values=DOSE.findall(row['text'])
    return values[0] if len(values)==1 else None

def dose_vector(values):
    try:return [Fraction(v.replace(',','.')) if v not in {'\u00bd','\u00bc','\u00be'} else {'\u00bd':Fraction(1,2),'\u00bc':Fraction(1,4),'\u00be':Fraction(3,4)}[v] for v in values]
    except (ValueError,ZeroDivisionError):return None

def schedule(row):
    if row['headers']:
        doses=table_doses([OcrLine(id='p1-l1',text=row['text'],polygon=[],min_word_confidence=1,handwritten=False,table_headers=row['headers'],table_cells=row['cells'])])
        if doses:
            mapping={d.when:d.value for d in doses}
            return dose_vector([mapping.get(k,'0') for k in ('MORN','NOON','EVE','NIGHT')]), ' / '.join(f'{d.header}: {d.value}' for d in doses)
    matches=SCHEMA.findall(row['text'])
    if len(matches)==1:
        values=re.split(r'\s*-\s*',matches[0]);return dose_vector(values+(['0'] if len(values)==3 else [])),matches[0]
    return None,None

def first_schedule(item):
    if item.table_dosage:
        mapping={d.when:d.value for d in item.table_dosage}
        return dose_vector([mapping.get(k,'0') for k in ('MORN','NOON','EVE','NIGHT')]),' / '.join(f'{d.header}: {d.value}' for d in item.table_dosage)
    value=item.schema.value
    if value and SCHEMA.fullmatch(value.strip()):
        parts=re.split(r'\s*-\s*',value.strip());return dose_vector(parts+(['0'] if len(parts)==3 else [])),value
    return None,value

def compare(items,texts):
    findings=[];checked=[];used=set()
    by_page={page:rows(text) for page,text in texts.items()}
    def add(page,item,kind,field,first=None,second=None,quote=''):
        findings.append(ReaderFinding(id=f'reader-{len(findings)+1}',page=page,item_id=item.id if item else None,kind=kind,field=field,first=first[:500] if first else None,second=second[:500] if second else None,quote=quote[:1500]))
    for item in items:
        page=item.source.page
        if page not in by_page:continue
        before=len(findings)
        candidates=by_page[page]
        name=item.name.value if item.type=='medication' else item.text.value
        needle=base_name(name or '') if item.type=='medication' else norm(MARKER.sub('',name or '')).strip(' .:-')
        matches=[(i,r) for i,r in enumerate(candidates) if needle and re.search(r'(?<!\w)'+re.escape(needle)+r'(?!\w)',norm(r['text']))]
        if len(matches)!=1:
            add(page,item,'unverified','name' if item.type=='medication' else 'text',name)
            continue
        index,row=matches[0];used.add((page,index))
        if item.type=='medication':
            if item.strength.value:
                second=row_strength(row)
                if not second:add(page,item,'unverified','strength',item.strength.value,quote=row['text'])
                elif strength_key(item.strength.value)!=strength_key(second):add(page,item,'disagreement','strength',item.strength.value,second,row['text'])
            first_vector,first_value=first_schedule(item)
            if not first_value:
                _,second_value=schedule(row)
                if second_value:add(page,item,'unverified','schema',None,second_value,row['text'])
            if first_value:
                second_vector,second_value=schedule(row)
                if first_vector is not None and second_vector is not None:
                    if first_vector!=second_vector:add(page,item,'disagreement','schema',first_value,second_value,row['text'])
                elif norm(first_value) not in norm(row['text']):add(page,item,'unverified','schema',first_value,quote=row['text'])
        else:
            code,second_marker=marker(row['text'])
            first_code,first_marker=marker(item.source.quote)
            if code and code!=item.certainty:add(page,item,'disagreement','certainty',first_marker or item.certainty,second_marker,row['text'])
            elif first_code and not code:add(page,item,'unverified','certainty',first_marker,quote=row['text'])
        if len(findings)==before:checked.append(item.id)
    # Suggest only short medication-like rows containing an explicit strength.
    for page,page_rows in by_page.items():
        count=0
        for index,row in enumerate(page_rows):
            if (page,index) in used or len(row['text'])>250:continue
            strength=row_strength(row)
            if not strength or not DOSE.search(strength):continue
            name=(row['cells'][0] if row['cells'] else re.split(DOSE,row['text'],maxsplit=1)[0]).strip(' -*#')
            if not name or len(name)>80 or not name[0].isalpha() or len(tokens(name))>5:continue
            if any(norm(name).startswith(t) for t in ('patient','kontrolle','blutdruck','dosis','bitte','labor','kreatinin','kalium','gewicht')):continue
            if any(i.type=='medication' and i.source.page==page and (base_name(i.name.value or '') and (base_name(i.name.value or '') in norm(row['text']) or SequenceMatcher(None,base_name(i.name.value or ''),norm(name)).ratio()>.8)) for i in items):continue
            add(page,None,'possible_missed','medication',second=row['text'],quote=row['text']);count+=1
            if count>=5:break
    return findings,checked
