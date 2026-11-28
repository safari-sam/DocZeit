"""Conservative review routing, not a guarantee that handwriting is legible."""
from ..models import FieldValue

HANDWRITING_CONFIG={'min_word_confidence':0.8}

def handwritten(item):
    return 'handwritten' in item.flags

def unclear(item):
    return any(f in item.flags for f in ('block:handwritten_unclear','block:handwritten_needs_manual_review')) or any(n!='date_text' and isinstance(getattr(item,n),FieldValue) and getattr(item,n).state=='unreadable' for n in type(item).model_fields)

def acknowledge(item):
    if 'warn:handwritten_reviewed' not in item.flags:item.flags.append('warn:handwritten_reviewed')
