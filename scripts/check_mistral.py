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
from io import BytesIO
from pypdf import PdfReader, PdfWriter

def main():
    load_dotenv(ROOT/'.env',override=False)
    logging.disable(logging.CRITICAL)
    settings=ReaderSettings.from_env()
    if not settings.configured():
        print('MISTRAL OCR HTTP unavailable CODE configuration_missing');return 1
    try:
        writer=PdfWriter();writer.add_page(PdfReader(ROOT/'fixtures/letters/letter_clean.pdf').pages[0])
        content=BytesIO();writer.write(content)
        read_page(content.getvalue(),'application/pdf',settings)
        print('MISTRAL OCR OK');return 0
    except httpx.HTTPStatusError as exc:
        print(f'MISTRAL OCR HTTP {exc.response.status_code} CODE http_error')
    except Exception as exc:
        code=str(exc) if isinstance(exc,ValueError) and str(exc) in {'empty_response','invalid_response','unexpected_page_count','empty_ocr','response_too_large'} else 'timeout' if isinstance(exc,httpx.TimeoutException) else 'request_failed'
        print('MISTRAL OCR HTTP unavailable CODE '+code)
    return 1

if __name__=='__main__':raise SystemExit(main())
