import re
from ..models import FieldValue
from ..imaging import normalize_bbox


def collapsed(text):
    return " ".join(text.split())


def ground(item, raw, pages):
    by_id = {line.id: (page.page_no, line) for page in pages for line in page.lines}
    valid = bool(raw.line_ids) and len(set(raw.line_ids)) == len(raw.line_ids) and all(key in by_id for key in raw.line_ids)
    referenced = [by_id[key] for key in raw.line_ids if key in by_id]
    page_numbers = {number for number, _ in referenced}
    # Canonical OCR order prevents the model from fabricating a new order of source words.
    selected = set(raw.line_ids)
    lines = [line for page in pages for line in page.lines if line.id in selected]
    item.source_line_ids=[line.id for line in lines]
    quote = collapsed(item.source.quote)
    item.grounded = valid and len(page_numbers) == 1 and bool(quote) and quote in collapsed("\n".join(line.text for line in lines))
    if not item.grounded:
        item.flags.append("block:quote_not_found")
        if item.type=='medication':item.table_dosage=None
    if len(page_numbers) > 1:
        item.flags.append("block:multiple_source_pages")
    for name in type(item).model_fields:
        field = getattr(item, name)
        if name!='date_text' and isinstance(field, FieldValue) and field.state == "stated" and field.value is not None and collapsed(field.value) not in quote:
            item.flags.append(f"warn:value_not_in_quote:{name}")
    if item.type == "diagnosis" and item.icd10gm_suggestion and collapsed(item.icd10gm_suggestion.code) not in quote:
        item.flags.append("warn:value_not_in_quote:icd10gm_suggestion")
        item.icd10gm_suggestion = None
        from ..models import ICDSelection
        item.icd=ICDSelection()
    # Status and certainty markers also need source evidence before their mapped values are used.
    marker = raw.med_status_text if raw.type == "medication" else raw.certainty_text
    if marker is not None and collapsed(marker) not in quote:
        item.flags.append("block:marker_not_in_quote")
        if raw.type == "medication":
            item.med_status = "unknown"
    if any(line.handwritten for line in lines):
        from .handwriting import HANDWRITING_CONFIG, unclear
        item.flags.append('handwritten')
        primary=item.name if item.type=='medication' else item.text
        uncertain=unclear(item) or not primary.value or not item.grounded or any(line.handwritten and line.min_word_confidence < HANDWRITING_CONFIG['min_word_confidence'] for line in lines) or any(f.startswith('warn:value_not_in_quote:') for f in item.flags)
        item.flags.append('block:handwritten_unclear' if uncertain else 'warn:handwritten_check_source')
    if any(line.min_word_confidence < 0.8 for line in lines):
        item.flags.append("warn:low_ocr_confidence")
    if referenced:
        item.source.page = referenced[0][0]
        points = [point for number, line in referenced if number == item.source.page for point in line.polygon]
        page = next(page for page in pages if page.page_no == item.source.page)
        item.source.bbox = normalize_bbox(points, page.width, page.height)
    from .dates import ground_date
    ground_date(item,pages)
    item.flags = list(dict.fromkeys(item.flags))
    confidence = max(0.0, 1.0 - 0.15 * sum(flag.startswith('warn:') for flag in item.flags))
    item.confidence = round(min(0.3, confidence) if any(flag.startswith('block:') for flag in item.flags) else confidence, 2)
    return item
