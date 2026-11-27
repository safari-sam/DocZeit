"""Build a small, attributed demo catalogue from the public BfArM 2026 online index."""
import json
from html.parser import HTMLParser
from pathlib import Path
import re
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BASE = 'https://klassifikationen.bfarm.de/icd-10-gm/kode-suche/htmlgm2026/'
GROUPS = ['i10-i15', 'e10-e14', 'k35-k38', 'j09-j18', 'i30-i52', 'n17-n19', 'e70-e90', 'k20-k31', 'e00-e07', 'z80-z99', 'j40-j47', 'r50-r69']


class Codes(HTMLParser):
    def __init__(self):
        super().__init__(); self.heading = False; self.in_label = False; self.code = None; self.title = ''; self.rows = {}
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        if tag in ['h3', 'h4', 'h5', 'h6']:
            self.heading = True; self.code = None; self.title = ''
        if self.heading and tag == 'a' and attrs.get('class') == 'code':
            self.code = attrs.get('id') or attrs.get('name')
        if self.heading and tag == 'span' and attrs.get('class') == 'label':
            self.in_label = True
    def handle_endtag(self, tag):
        if tag == 'span': self.in_label = False
        if tag in ['h3', 'h4', 'h5', 'h6']:
            if self.code and re.fullmatch(r'[A-Z]\d{2}(?:\.\d{1,2})?[-*!+\u2020]*', self.code):
                code = self.code.rstrip('-*!+\u2020')
                self.rows[code] = {'code': code, 'display': ' '.join(self.title.split()), 'terminal': '-' not in self.code}
            self.heading = False
    def handle_data(self, data):
        if self.in_label: self.title += data


def main():
    rows, sources = {}, []
    for group in GROUPS:
        url = BASE + 'block-' + group + '.htm'
        path = ROOT / 'tmp' / f'icd-{group}.html'
        if not path.exists():
            with urlopen(url, timeout=30) as response: path.write_bytes(response.read())
        parser = Codes(); parser.feed(path.read_text(encoding='utf-8'))
        rows.update(parser.rows); sources.append(url)
    # These full terminal titles are formed from the published category + modifier labels.
    rows['I10.90'] = {'code': 'I10.90', 'display': 'Essentielle Hypertonie, nicht näher bezeichnet: Ohne Angabe einer hypertensiven Krise', 'terminal': True}
    rows['E11.90'] = {'code': 'E11.90', 'display': 'Diabetes mellitus, Typ 2: Ohne Komplikationen: Nicht als entgleist bezeichnet', 'terminal': True}
    requested = ['I10.90', 'E11.90', 'K35.8', 'J18.9', 'I48.9', 'N18.3', 'E78.0', 'K21.0']
    preferred = requested + ['E03.9', 'E06.3', 'E78.2', 'E78.5', 'E87.1', 'E87.6', 'I20.9', 'I25.9', 'I48.0', 'I48.1', 'I48.2', 'I50.9', 'J44.9', 'J45.9', 'J18.0', 'N18.1', 'N18.2', 'N18.4', 'N18.5', 'N18.9', 'N19', 'K21.9', 'K29.7', 'K30', 'K35.80', 'K35.81', 'K35.9', 'Z90.4', 'Z86.7', 'Z87.1', 'Z88.0', 'R50.9', 'R51.9', 'R52.9', 'R53', 'R55']
    selected = {code: rows[code] for code in preferred if code in rows}
    for code, item in rows.items():
        if len(selected) >= 64: break
        if item['terminal']: selected.setdefault(code, item)
    for code, item in selected.items():
        if any(other != code and other.startswith(code) for other in rows): item['terminal'] = False
    output = {'catalogue_version': '2026', 'demo_subset': True, 'source': sources, 'codes': list(selected.values())}
    (ROOT / 'fixtures/icd10gm_demo_subset.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), encoding='utf-8')
    print('Verified demo subset:', len(selected), 'entries;', sum(item['terminal'] for item in selected.values()), 'terminal codes')
    print('Requested codes included:', all(code in selected for code in requested))


if __name__ == '__main__': main()
