"""Atomic local delivery receipts. Mounted volume survives backend recreation."""
import json,os
from pathlib import Path
from .models import Case

def root():
    value=os.getenv('CAPTURE_OUTBOX_DIR')
    return Path(value) if value else None

def save(case,folder):
    base=root()
    if base is None:return
    base.mkdir(parents=True,exist_ok=True)
    target=base/(case.id+'.json');temp=base/(case.id+'.tmp')
    content={'case':case.model_dump(mode='json'),'folder':str(folder) if folder else None}
    with temp.open('w',encoding='utf-8') as f:
        json.dump(content,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
    os.replace(temp,target)

def recover():
    base=root()
    if not base or not base.exists():return []
    result=[]
    for path in base.glob('CASE-*.json'):
        try:
            value=json.loads(path.read_text(encoding='utf-8'));case=Case.model_validate(value['case'])
            folder=Path(value['folder']) if value.get('folder') else None
            allowed=Path(os.getenv('CAPTURE_STORAGE_ROOT','/workspace/capture-storage')).resolve()
            if folder and not folder.resolve().is_relative_to(allowed):folder=None
            result.append((case,folder))
        except Exception:continue  # No provider or clinical text in logs.
    return result
