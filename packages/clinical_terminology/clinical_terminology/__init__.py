from .icd10gm import search_icd10gm,get_icd10gm,validate_icd10gm,load_catalogue
from .atc import get_atc,mapping

def lookup_atc(substance_or_brand):
    entry=get_atc(substance_or_brand)
    return [{**entry,'catalogue_version':'2026','demo_subset':True}] if entry else []

def validate_atc(code):return code in mapping().values()

def catalogue_info():
    _,demo=load_catalogue()
    return {'icd10gm':{'version':'2026','demo_subset':demo},'atc':{'version':'2026','demo_subset':True,'source':'exact-substance demo mapping'}}
