import re
from ..models import DiagnosisItem, FieldValue, ICDSuggestion, MedicationItem, SourceRef


def certainty(text):
    marker = (text or "").casefold().strip()
    if re.search(r"\bdd\b", marker):
        return "V", ["warn:differential"]
    if re.search(r"v\.?\s*a\.?|verdacht", marker):
        return "V", []
    if re.search(r"z\.?\s*n\.?|zustand nach", marker):
        return "Z", []
    if "ausgeschlossen" in marker or "ausschluss" in marker:
        return "A", []
    return "G", []


def medication_status(text):
    marker = (text or "").casefold().strip()
    if "pausiert" in marker:
        return "stopped", ["warn:paused"]
    if "abgesetzt" in marker:
        return "stopped", []
    if any(word in marker for word in ("geändert", "erhöht", "reduziert")):
        return "changed", []
    if "unverändert" in marker:
        return "unchanged", []
    if re.search(r"\bneu\b", marker):
        return "new", []
    return "unknown", []


NUMBER = r"(?:\d+(?:[.,]\d+)?|[½¼¾]|\d+/\d+)"
STANDARD_SCHEMA = re.compile(rf"{NUMBER}(?:\s*-\s*{NUMBER}){{2,3}}")


def schema_units(value):
    if value is None:
        return None, []
    if STANDARD_SCHEMA.fullmatch(value.strip()):
        # Preserve the sequence, never sum, divide or convert it into a new dosage.
        return value, []
    return None, ["warn:non_standard_schema"]


def postprocess(raw, lines, index):
    # A single uncertain OCR word must not hide every extracted value in a printed row.
    # Low-confidence printed text is retained and flagged by grounding for physician review.
    from .handwriting import HANDWRITING_CONFIG
    unreadable = any(line.handwritten and line.min_word_confidence < HANDWRITING_CONFIG['min_word_confidence'] for line in lines)

    def field(value):
        # Keep explicitly copied values usable; handwriting uncertainty belongs on the
        # source-review flag, not a blanket replacement of all fields in the row.
        copied=value is not None and ' '.join(value.split()) in ' '.join(raw.quote.split())
        return FieldValue(value=value, state="not_stated" if value is None else "unreadable" if unreadable and not copied else "stated")

    common = dict(id=f"item-{index}", source=SourceRef(page=int(lines[0].id.split('-')[0][1:]) if lines else 1, quote=raw.quote),
                  confidence=0, grounded=False, flags=[], review_status="pending",date_text=field(getattr(raw,'date_text',None)))
    if raw.type == "medication":
        from .table_dosing import table_doses
        # Recover omitted fields only from one exact, explicitly headed source table row.
        # Never infer a route, formulation or schedule from the medication name.
        copied={}
        if len(lines)==1 and ' '.join(raw.quote.split())==' '.join(lines[0].text.split()):
            line=lines[0]
            headers={'schema':{'dosierung','einnahme','einnahmeschema','schema','dosierschema','dosing','schedule'},
                     'dose_form':{'darreichungsform','dose form','dosage form'},
                     'route':{'applikationsweg','route'}}
            for key,names in headers.items():
                values=[cell.strip() for header,cell in zip(line.table_headers or [],line.table_cells or [])
                        if header.casefold().strip().rstrip(':') in names and cell.strip() and cell.strip() in raw.quote]
                if len(values)==1:copied[key]=values[0]
        schedule=raw.schema if raw.schema is not None else copied.get('schema')
        status, flags = medication_status(raw.med_status_text)
        units, schema_flags = schema_units(schedule)
        common['flags'] = flags + schema_flags
        return MedicationItem(**common, name=field(raw.name), strength=field(raw.strength), dose_form=field(raw.dose_form if raw.dose_form is not None else copied.get('dose_form')),
                              schema=field(schedule), route=field(raw.route if raw.route is not None else copied.get('route')), units_per_intake=field(units), med_status=status,
                              table_dosage=table_doses(lines,raw.quote) if schedule is None else None)
    certainty_value, flags = certainty(raw.certainty_text)
    common['flags'] = flags
    suggestion = ICDSuggestion(code=raw.icd_code_in_document, display=raw.text or raw.icd_code_in_document) if raw.icd_code_in_document else None
    from ..models import ICDSelection
    return DiagnosisItem(**common, text=field(raw.text), certainty=certainty_value, icd10gm_suggestion=suggestion,icd=ICDSelection(code=raw.icd_code_in_document,display=raw.text,source='document') if raw.icd_code_in_document else ICDSelection())
