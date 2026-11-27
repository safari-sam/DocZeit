"""Checks the configured Azure OCR deployment with a fictional PDF. Never prints content."""
from pathlib import Path
import sys
import warnings
import logging
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/'backend'))
warnings.filterwarnings('ignore')
from dotenv import load_dotenv
import httpx
from app.pipeline.second_reader import ReaderSettings,read_page

def main():
    load_dotenv(ROOT/'.env',override=False)
    logging.disable(logging.CRITICAL)
    settings=ReaderSettings.from_env()
    if not settings.configured():
        print('MISTRAL OCR HTTP unavailable CODE configuration_missing');return 1
    try:
        read_page((ROOT/'fixtures/letters/letter_clean.pdf').read_bytes(),'application/pdf',settings)
        print('MISTRAL OCR OK');return 0
    except httpx.HTTPStatusError as exc:
        print(f'MISTRAL OCR HTTP {exc.response.status_code} CODE http_error')
    except Exception:
        print('MISTRAL OCR HTTP unavailable CODE request_failed')
    return 1

if __name__=='__main__':raise SystemExit(main())
