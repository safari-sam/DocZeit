import json
from functools import lru_cache
from pathlib import Path


@lru_cache
def mapping():
    return json.loads((Path(__file__).resolve().parents[3] / 'fixtures/atc_demo.json').read_text(encoding='utf-8'))


def get_atc(substance):
    # Exact substance match only: no guesses for brand names or combination preparations.
    return next(({'code': code, 'display': name, 'demo_mapping': True} for name, code in mapping().items() if name.casefold() == (substance or '').strip().casefold()), None)
