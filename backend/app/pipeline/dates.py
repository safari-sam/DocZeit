"""Exact-source dates with explicitly retained precision. No relative-date inference."""
import re
from ..models import PartialDate,FieldValue

TOKEN=r'(?:\d{1,2}[./]\d{1,2}[./]\d{4}|\d{1,2}[./]\d{4}|\d{4}(?:-\d{2}(?:-\d{2})?)?)'
PATTERN=re.compile(rf'(?:(?P<prefix>seit|ab|abgesetzt(?:\s+am)?|beendet(?:\s+am)?|Z\.?\s*n\.?)\s+)?(?P<date>{TOKEN})',re.I)


def parse_date_text(text):
    if not text:return None,None
    match=PATTERN.fullmatch(text.strip())
    if not match:return None,None
    value=match['date'];prefix=(match['prefix'] or '').casefold()
    kind='stopped' if prefix.startswith(('abgesetzt','beendet')) else 'since' if prefix in {'seit','ab'} else 'event'
    try:
        if re.fullmatch(r'\d{4}(?:-\d{2}(?:-\d{2})?)?',value):
            parts=list(map(int,value.split('-')));data={'year':parts[0]}
            if len(parts)>1:data['month']=parts[1]
            if len(parts)>2:data['day']=parts[2]
        else:
            parts=list(map(int,re.split(r'[./]',value)));data={'year':parts[-1],'month':parts[-2]}
            if len(parts)==3:data['day']=parts[0]
        return PartialDate(**data),kind
    except (ValueError,TypeError):return None,None


def date_iso(value):
    if value is None:return None
    result=f'{value.year:04d}'
    if value.month is not None:result+=f'-{value.month:02d}'
    if value.day is not None:result+=f'-{value.day:02d}'
    return result


def refresh_date(item):
    item.parsed_date,item.date_kind=parse_date_text(item.date_text.value) if item.date_text.state=='stated' else (None,None)


def ground_date(item,pages,reset_warning=False):
    if reset_warning:item.flags=[flag for flag in item.flags if flag!='warn:date_not_grounded']
    text=item.date_text.value
    if text:
        evidence=[item.source.quote]+[s.quote for s in item.sources]
        evidence.extend(line.text for page in pages for line in page.lines if line.id in item.source_line_ids)
        if ' '.join(text.split()) not in ' '.join('\n'.join(evidence).split()):
            item.date_text=FieldValue(value=None,state='not_stated')
            if 'warn:date_not_grounded' not in item.flags:item.flags.append('warn:date_not_grounded')
    refresh_date(item)


def document_metadata(pages,extractions=()):
    text=' '.join('\n'.join(line.text for page in pages for line in page.lines).split())
    flags=[]
    def grounded(field):
        values=[]
        for extraction in extractions:
            value=getattr(extraction,field,None)
            if value:
                if ' '.join(value.split()) in text:values.append(value)
                elif 'warn:date_not_grounded' not in flags:flags.append('warn:date_not_grounded')
        return list(dict.fromkeys(values))
    dates=grounded('document_date_text');stays=grounded('stay_text')
    # Deterministic fallback accepts explicitly labelled letter dates only.
    if not dates:
        pattern=rf'(?:Entlassungsbericht|Entlassungsbrief|Arztbrief|Bericht|Brief|Dokument|Datum|Letter date)(?:\s+(?:vom|am))?\s*:?\s*({TOKEN})(?![\d./-])'
        dates=list(dict.fromkeys(m[1] for page in pages for line in page.lines for m in re.finditer(pattern,line.text,re.I)))
    if not stays:
        stays=list(dict.fromkeys(m[0] for m in re.finditer(r'\bvom\s+\d{1,2}\.\d{1,2}\.(?:\d{4})?\s+bis\s+\d{1,2}\.\d{1,2}\.\d{4}\b',text,re.I)))
    def parsed_document(value):
        parsed=parse_date_text(value)[0]
        if parsed or not value:return parsed
        # A reader may copy the complete labelled heading. Keep that exact text,
        # but parse its single explicit date without borrowing from other lines.
        match=re.fullmatch(rf'(?:Entlassungsbericht|Entlassungsbrief|Arztbrief|Bericht|Brief|Dokument|Datum|Letter date)(?:\s+(?:vom|am))?\s*:?\s*({TOKEN})',value.strip(),re.I)
        return parse_date_text(match[1])[0] if match else None
    canonical={date_iso(parsed_document(value)) for value in dates}
    document_text=dates[0] if len(dates)==1 or (len(canonical)==1 and None not in canonical) else None
    if len(dates)>1 and document_text is None:flags.append('warn:document_date_ambiguous')
    if len(stays)>1:flags.append('warn:stay_ambiguous')
    return {'document_date_text':document_text,'document_date':date_iso(parsed_document(document_text)),'stay_text':stays[0] if len(stays)==1 else None,'date_flags':flags}
