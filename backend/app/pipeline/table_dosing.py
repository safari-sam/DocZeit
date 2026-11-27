"""Copy explicit numeric doses only when their table headers identify intake times."""
import re
from ..models import TableDose

HEADERS={'mo':'MORN','mi':'NOON','ab':'EVE','morgens':'MORN','morgen':'MORN','morning':'MORN','mittags':'NOON','mittag':'NOON','noon':'NOON','abends':'EVE','abend':'EVE','evening':'EVE','nachts':'NIGHT','nacht':'NIGHT','zur nacht':'NIGHT','night':'NIGHT'}
NUMBER=re.compile(r'(?:\d+(?:[.,]\d+)?|[½¼¾]|\d+/[1-9]\d*)')


def intake(header):
    return HEADERS.get(' '.join(header.casefold().split()).rstrip(':.'))


def table_doses(lines, quote=None):
    if len(lines)!=1:return None
    line=lines[0]
    if quote is not None and ' '.join(quote.split())!=' '.join(line.text.split()):return None
    if not line.table_headers or not line.table_cells or len(line.table_headers)!=len(line.table_cells):return None
    result=[]
    for header,cell in zip(line.table_headers,line.table_cells):
        when=intake(header)
        if not when:continue
        # Selection marks are OCR metadata, not dose values. Never change the source quote.
        value=re.sub(r':(?:unselected|selected):','',cell).strip()
        if not NUMBER.fullmatch(value):return None
        result.append(TableDose(when=when,header=header,value=value))
    events=[d.when for d in result]
    if len(events)!=len(set(events)) or set(events) not in ({'MORN','NOON','EVE'},{'MORN','NOON','EVE','NIGHT'}):return None
    return result
