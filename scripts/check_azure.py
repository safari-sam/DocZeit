"""Safe Azure connectivity check. Only status labels and sanitized error codes are printed."""
import logging
import sys
import warnings
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
warnings.filterwarnings('ignore')
sys.path.insert(0, str(ROOT / 'backend'))
from dotenv import load_dotenv
from app.config import AzureSettings
from app.pipeline.clients import error_details, make_llm_client, make_ocr_client, retry_once
from app.pipeline.ocr import analyze_document


def main():
    load_dotenv(ROOT / '.env', override=False)
    logging.disable(logging.CRITICAL)
    settings = AzureSettings.from_env()
    failed = False
    client = None
    try:
        client = make_llm_client(settings)
        result = retry_once(lambda: client.chat.completions.create(model=settings.deployment, temperature=0, messages=[{'role': 'user', 'content': 'Reply with OK.'}]))
        if not result.choices or result.choices[0].finish_reason != 'stop':
            raise ValueError()
        print('LLM OK')
    except Exception as exc:
        status, code = error_details(exc)
        print(f'LLM HTTP {status} CODE {code}')
        failed = True
    finally:
        if client is not None:
            client.close()
    client = None
    try:
        client = make_ocr_client(settings)
        analyze_document(client, (ROOT / 'fixtures/letters/letter_clean.pdf').read_bytes(), 'application/pdf')
        print('OCR OK')
    except Exception as exc:
        status, code = error_details(exc)
        print(f'OCR HTTP {status} CODE {code}')
        failed = True
    finally:
        if client is not None:
            client.close()
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
