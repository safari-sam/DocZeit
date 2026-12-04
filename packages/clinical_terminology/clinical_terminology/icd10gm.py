"""Deterministic local ICD-10-GM catalogue loading and search; no network calls."""
import csv
from functools import lru_cache
import json
import os
from pathlib import Path
import re
import unicodedata
from rapidfuzz import fuzz, process

ROOT = Path(os.getenv('CLINICAL_DATA_ROOT', str(next((p for p in Path(__file__).resolve().parents if (p/'fixtures').is_dir()), Path.cwd()))))
CODE = re.compile(r'^[A-Z][0-9]{2}(?:\.[0-9A-Z]{1,3})?$')


def normalize(text):
    text = text.casefold().replace('ä', 'ae').replace('ö', 'oe').replace('ü', 'ue').replace('ß', 'ss')
    text = re.sub(r'\bv\.?\s*a(?:\.|(?=\W|$))|\bz\.?\s*n(?:\.|(?=\W|$))|\bverdacht\s+auf\b|\bzustand\s+nach\b', ' ', text)
    text = ''.join(char for char in unicodedata.normalize('NFKD', text) if not unicodedata.combining(char))
    return ' '.join(re.findall(r'[a-z0-9]+', text))


def decode(path):
    data = path.read_bytes()
    for encoding in ('utf-8-sig', 'cp1252', 'latin-1'):
        try: return data.decode(encoding)
        except UnicodeDecodeError: pass
    raise ValueError('Cannot decode ICD catalogue file')


def read_txt(folder):
    catalogue = {}
    readmes = '\n'.join(decode(path) for path in folder.rglob('*') if path.is_file() and ('readme' in path.name.lower() or 'liesmich' in path.name.lower()))
    for path in sorted(path for path in folder.rglob('*') if path.is_file() and path.suffix.lower() == '.txt'):
        if any(term in path.name.lower() for term in ('readme', 'liesmich', 'kapitel', 'gruppen', 'ueberleitung', 'mortl', 'morbl')): continue
        rows = list(csv.reader(decode(path).splitlines(), delimiter=';'))
        rows = [row for row in rows if len(row) >= 2]
        if not rows: continue
        if re.fullmatch(r'icd10gm\d{4}syst_kodes\.txt',path.name,re.I):
            # Official metadata specification: field 2 T/N, field 7 dotted code,
            # field 9 complete class title. Do not guess these from text lengths.
            for row in rows:
                if len(row)<9 or row[1] not in {'T','N'} or not CODE.fullmatch(row[6]):
                    raise ValueError('Unexpected BfArM systematic metadata columns')
                code,title=row[6],row[8]
                if not title:raise ValueError('BfArM code has no class title')
                catalogue[code]={'code':code,'display':title,'terminal':row[1]=='T'}
            continue
        header = [normalize(cell) for cell in rows[0]]
        code_index = next((i for i, value in enumerate(header) if value in {'code', 'kode', 'icd code', 'icd kode', 'schluesselnummer', 'kode mit punkt'}), None)
        title_index = next((i for i, value in enumerate(header) if value in {'title', 'titel', 'bezeichnung', 'langtext', 'titel des kodes', 'klassentitel'}), None)
        terminal_index = next((i for i, value in enumerate(header) if value in {'terminal', 'billable', 'endstaendig', 'terminalkennzeichen', 'terminalkode'}), None)
        data = rows[1:] if code_index is not None and title_index is not None else rows
        # Headerless BfArM exports are inspected by content. Prefer the dotted code column.
        if code_index is None:
            candidates = [(sum(bool(CODE.fullmatch(row[i].strip())) for row in data if len(row) > i), i) for i in range(min(map(len, data)))]
            score, code_index = max(candidates, default=(0, 0))
            if score < max(1, len(data) * .5): continue
        if title_index is None:
            # Honor numbered column descriptions in the accompanying BfArM readme when present.
            described = re.search(r'(\d+)\s*[.:;)]\s*(?:Titel des Kodes|Klassentitel|Langtext|Titel)', readmes, re.I)
            if described and int(described[1]) <= min(map(len, data)): title_index = int(described[1]) - 1
            else:
                candidates = [(sum(len(row[i]) for row in data if len(row) > i and re.search(r'[A-Za-zÄÖÜäöüß]{3}', row[i])), i) for i in range(min(map(len, data))) if i != code_index]
                title_index = max(candidates, default=(0, 0))[1]
        for row in data:
            if max(code_index, title_index) >= len(row): continue
            code, title = row[code_index].strip().rstrip('*!+'), row[title_index].strip()
            if not CODE.fullmatch(code) or not title: continue
            terminal = None
            if terminal_index is not None and terminal_index < len(row): terminal = normalize(row[terminal_index]) in {'1', 'true', 'yes', 'ja', 't', 'terminal', 'endstaendig'}
            catalogue[code] = {'code': code, 'display': title, 'terminal': terminal}
    if not catalogue: raise ValueError('No ICD-10-GM code/title columns found. Install the BfArM systematic TXT files and readme.')
    parents = {code[:length] for code in catalogue for length in range(3, len(code))}
    for code, entry in catalogue.items():
        leaf = code not in parents
        entry['terminal'] = leaf if entry['terminal'] is None else entry['terminal'] and leaf
    return catalogue


@lru_cache(maxsize=4)
def load_catalogue(directory=None):
    folder = Path(directory or os.getenv('ICD10GM_DATA_DIR', str(ROOT / 'data/icd10gm')))
    if folder.is_dir() and any(path.suffix.lower() == '.txt' and not any(marker in path.name.lower() for marker in ('readme', 'liesmich')) for path in folder.rglob('*') if path.is_file()):
        return read_txt(folder), False
    fixture = json.loads((ROOT / 'fixtures/icd10gm_demo_subset.json').read_text(encoding='utf-8'))
    return {entry['code']: entry for entry in fixture['codes']}, True


def get_icd10gm(code):
    catalogue, demo = load_catalogue()
    entry = catalogue.get(code)
    return {**entry, 'catalogue_version': '2026', 'demo_subset': demo} if entry else None


def validate_icd10gm(code):
    entry = get_icd10gm(code)
    return bool(entry and entry['terminal'])


def search_icd10gm(text,limit=5):
    catalogue, demo = load_catalogue()
    query = normalize(text)
    if not query: return []
    entries = [entry for entry in catalogue.values() if entry['terminal']]
    choices = [normalize(entry['code'] + ' ' + entry['display']) for entry in entries]
    matches = process.extract(query, choices, scorer=fuzz.WRatio, limit=max(1,min(10,int(limit))))
    return [{**entries[index], 'score': round(score, 2), 'catalogue_version': '2026', 'demo_subset': demo} for _, score, index in matches]
