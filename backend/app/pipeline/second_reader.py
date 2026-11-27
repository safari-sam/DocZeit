"""Optional Azure-hosted Mistral OCR. No retries, logs, public file URLs or disk cache."""
import base64
from dataclasses import dataclass
import os
from threading import Event, Lock, Thread, BoundedSemaphore
import time
from urllib.parse import urlsplit
import httpx
from .clients import quiet_sdks

REQUEST_SLOTS=BoundedSemaphore(3)

@dataclass(frozen=True)
class ReaderSettings:
    enabled: bool = False
    endpoint: str = ''
    key: str = ''
    deployment: str = ''
    timeout: float = 20

    @classmethod
    def from_env(cls):
        try: timeout=max(1,min(60,float(os.getenv('SECOND_READER_TIMEOUT_SECONDS','20'))))
        except ValueError: timeout=20
        return cls(os.getenv('SECOND_READER_ENABLED','false').lower()=='true',os.getenv('AZURE_MISTRAL_OCR_ENDPOINT','').strip(),os.getenv('AZURE_MISTRAL_OCR_KEY',''),os.getenv('AZURE_MISTRAL_OCR_DEPLOYMENT','').strip(),timeout)

    def configured(self):
        try:
            url=urlsplit(self.endpoint)
            return bool(url.scheme=='https' and url.hostname and not url.username and self.key and self.deployment)
        except ValueError:return False


def read_page(content, content_type, settings, timeout=None):
    if not settings.configured():raise ValueError('configuration_missing')
    quiet_sdks()
    encoded=base64.b64encode(content).decode('ascii')
    kind='document_url' if content_type=='application/pdf' else 'image_url'
    payload={'model':settings.deployment,'document':{'type':kind,kind:f'data:{content_type};base64,{encoded}'},'include_image_base64':False}
    with httpx.Client(timeout=httpx.Timeout(timeout or settings.timeout,connect=min(5,timeout or settings.timeout)),follow_redirects=False) as client:
        response=client.post(settings.endpoint,headers={'Authorization':f'Bearer {settings.key}'},json=payload)
        response.raise_for_status()
        result=response.json()
    pages=result.get('pages')
    if not isinstance(pages,list) or len(pages)!=1:raise ValueError('unexpected_page_count')
    page=pages[0]
    text=page.get('markdown')
    if not isinstance(text,str) or not text.strip():raise ValueError('empty_ocr')
    # Older deployments put tables inline; newer ones can return separate tables.
    for table in page.get('tables') or []:
        value=table.get('content') if isinstance(table,dict) else None
        if isinstance(value,str) and value not in text:text+='\n'+value
    if len(text)>500000:raise ValueError('response_too_large')
    return text


class ReaderJob:
    def __init__(self,pages,folder,settings):
        self.started=time.perf_counter();self.finished=None;self.settings=settings;self.deadline=time.monotonic()+settings.timeout
        self.done=Event();self.lock=Lock();self.texts={};self.expected=len(pages);self.closed=False
        def work():
            acquired=REQUEST_SLOTS.acquire(timeout=max(0,self.deadline-time.monotonic()))
            if not acquired:self.finished=time.perf_counter();self.done.set();return
            try:
                for page in pages:
                    remaining=self.deadline-time.monotonic()
                    if remaining<=0:break
                    try:
                        text=read_page((folder/page.filename).read_bytes(),page.content_type,settings,remaining)
                        with self.lock:
                            if not self.closed and time.monotonic()<=self.deadline:self.texts[page.page_no]=text
                    except Exception:pass  # Never expose provider bodies, URLs, keys or document content.
            finally:
                REQUEST_SLOTS.release()
                self.finished=time.perf_counter()
                self.done.set()
        Thread(target=work,daemon=True).start()

    def collect(self):
        self.done.wait(max(0,self.deadline-time.monotonic()))
        with self.lock:
            self.closed=True
            result=dict(self.texts)
            self.texts.clear()
            return result


def start(pages,folder):
    settings=ReaderSettings.from_env()
    if not settings.enabled or not settings.configured():return None
    try:return ReaderJob(pages,folder,settings)
    except (RuntimeError,OSError):return None
