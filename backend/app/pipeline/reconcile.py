"""Conservative reconciliation over cached OCR. Never invent a missing clinical value."""
import re
from copy import deepcopy
from ..models import FieldValue, SourceRef
from ..imaging import normalize_bbox
from .grounding import collapsed

HEADING=re.compile(r'^(?:.*(?:Entlass(?:ungs)?medikation|Aufnahmemedikation|Medikation bei Aufnahme|Medikation bei Entlassung)|(?:Bisherige |Aktuelle )?Medikation|Dauermedikation|Medikationsplan|(?:Haupt|Neben|Aufnahme|Entlassungs|Entlass)?diagnosen|Diagnosen bei (?:Aufnahme|Entlassung)|Anamnese|Procedere|Therapie|Befund)\s*:?$',re.I)


def heading(text):
    value=text.strip()
    return value if len(value)<160 and HEADING.fullmatch(value) else None


def context_after(page, previous=None):
    result=deepcopy(previous or {'heading':None,'table_headers':None})
    for line in page.lines:
        if found:=heading(line.text):result['heading']=found
        if line.table_headers and any(line.table_headers):result['table_headers']=line.table_headers
    return result


def carry_headers(page,context):
    headers=context.get('table_headers')
    if not headers:return
    for line in page.lines:
        if heading(line.text):break  # A new section breaks a continued table.
        if line.table_headers and any(line.table_headers):break
        if line.table_cells and len(line.table_cells)==len(headers):
            line.table_headers=list(headers);line.context_headers=True


def section_for(item,page,context,line_ids=()):
    current=context.get('heading')
    anchor=next((l for l in page.lines if l.id in line_ids),None) or next((l for l in page.lines if collapsed(item.source.quote) and collapsed(item.source.quote) in collapsed(l.text)),None)
    if anchor is None:return current
    anchor_index=page.lines.index(anchor)
    def position(line,index):return (min(line.polygon[1::2]),index) if line.polygon else (index,index)
    boundary=position(anchor,anchor_index)
    # OCR table rows are appended after ordinary lines; use physical page position
    # so a later Procedere heading cannot relabel a medication table above it.
    for index,line in sorted(enumerate(page.lines),key=lambda pair:position(pair[1],pair[0])):
        if position(line,index)>boundary:continue
        if found:=heading(line.text):current=found
    return current


def references(item):
    return item.sources or [item.source]


def source_for(page,line):
    return SourceRef(page=page.page_no,quote=line.text,bbox=normalize_bbox(line.polygon,page.width,page.height))


def normalized(value):return collapsed(value or '').casefold()


def recheck(item,pages):
    """Reground each physical source independently, never a fabricated cross-page quote."""
    found=[]
    for source in references(item):
        page=next((p for p in pages if p.page_no==source.page),None)
        quote=collapsed(source.quote)
        lines=page.lines if page else []
        valid=bool(quote) and quote in collapsed('\n'.join(line.text for line in lines))
        found.append(valid)
    item.grounded=bool(found) and all(found)
    if not item.grounded and 'block:quote_not_found' not in item.flags:item.flags.append('block:quote_not_found')
    quotes='\n'.join(s.quote for s in references(item))
    for key in type(item).model_fields:
        field=getattr(item,key)
        if key!='date_text' and isinstance(field,FieldValue) and field.state=='stated' and field.value and collapsed(field.value) not in collapsed(quotes):
            flag='warn:value_not_in_quote:'+key
            if flag not in item.flags:item.flags.append(flag)
    from .dates import ground_date
    ground_date(item,pages)
    return item


def join_rows(items,pages):
    """Join only adjacent table-boundary fragments with explicit, nonconflicting columns.

    Unrecognized layouts remain separate for physician review rather than guessed joins.
    """
    result=list(items)
    for left,right in zip(pages,pages[1:]):
        a=[l for l in left.lines if l.table_cells and l.table_headers]
        b=[l for l in right.lines if l.table_cells and l.table_headers]
        if not a or not b:continue
        last,first=a[-1],b[0]
        if any(heading(l.text) for l in right.lines[:right.lines.index(first)]):continue
        if [normalized(h) for h in last.table_headers]!=[normalized(h) for h in first.table_headers]:continue
        if len(last.table_cells)!=len(first.table_cells) or not first.table_cells or first.table_cells[0].strip():continue
        if any(x.strip() and y.strip() for x,y in zip(last.table_cells,first.table_cells)):continue
        base=next((i for i in result if i.type=='medication' and any(s.page==left.page_no and collapsed(s.quote)==collapsed(last.text) for s in references(i))),None)
        if base is None:continue
        fragment=next((i for i in result if i.type=='medication' and i.source.page==right.page_no and collapsed(i.source.quote)==collapsed(first.text)),None)
        if fragment and fragment.name.value:continue
        if fragment and base.date_text.value and fragment.date_text.value and base.date_text.value!=fragment.date_text.value:continue
        cells=[x if x.strip() else y for x,y in zip(last.table_cells,first.table_cells)]
        columns={'schema':{'dosierung','einnahme','schema','schedule'},'strength':{'stärke','strength'},'route':{'route','applikationsweg'},'dose_form':{'darreichungsform','dose form'}}
        for key,headers in columns.items():
            values=[v.strip() for h,v in zip(last.table_headers,cells) if normalized(h).rstrip(':') in headers and v.strip()]
            field=getattr(base,key)
            if field.value is None and len(values)==1:setattr(base,key,FieldValue(value=values[0],state='stated'))
        from .table_dosing import table_doses
        combined=last.model_copy(update={'table_cells':cells})
        if base.schema.value is None:base.table_dosage=table_doses([combined])
        elif base.units_per_intake.value is None:
            from .postprocess import schema_units
            units,flags=schema_units(base.schema.value)
            base.units_per_intake=FieldValue(value=units,state='stated' if units else 'not_stated')
            base.flags=list(dict.fromkeys(base.flags+flags))
        base.sources=list(references(base))+[source_for(right,first)]
        if fragment:
            if base.date_text.value is None:base.date_text=fragment.date_text.model_copy(deep=True)
            base.source_line_ids=list(dict.fromkeys(base.source_line_ids+fragment.source_line_ids))
            base.flags=list(dict.fromkeys(base.flags+fragment.flags));result.remove(fragment)
        base.source_line_ids=list(dict.fromkeys(base.source_line_ids+[first.id]))
        if first.handwritten:
            base.flags=list(dict.fromkeys(base.flags+['handwritten','block:handwritten_unclear']))
            base.confidence=min(.3,base.confidence)
        if first.min_word_confidence<.8:base.flags=list(dict.fromkeys(base.flags+['warn:low_ocr_confidence']))
        base.flags=list(dict.fromkeys(base.flags+['warn:joined_source_rows']))
    return result


def reconcile(items,pages):
    merged={}
    for original in join_rows(deepcopy(items),pages):
        item=recheck(original,pages)
        if item.type=='medication':
            key=('med',normalized(item.name.value),normalized(item.strength.value),normalized(item.schema.value),
                 tuple((d.when,d.value) for d in item.table_dosage or []),normalized(item.section),item.med_status,
                 normalized(item.dose_form.value),normalized(item.route.value))
            identifiable=bool(item.name.value)
        else:
            key=('dx',normalized(item.text.value),item.certainty,normalized(item.section))
            identifiable=bool(item.text.value)
        # Unreadable, ungrounded or incomplete sources never disappear into a clean duplicate.
        key=(*key,item.date_text.value,item.date_text.state)
        if not identifiable or not item.grounded:key=(*key,item.id)
        if key not in merged:
            item.sources=list(references(item));merged[key]=item
        else:
            target=merged[key]
            sources={ (s.page,s.quote,tuple(s.bbox or [])):s for s in references(target)+references(item) }
            target.sources=list(sources.values())
            target.source_line_ids=list(dict.fromkeys(target.source_line_ids+item.source_line_ids))
            target.flags=list(dict.fromkeys(target.flags+item.flags))
            target.confidence=min(target.confidence,item.confidence)
    return [recheck(item,pages) for item in merged.values()]
