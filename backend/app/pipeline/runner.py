from .clients import PipelineError
from .documents import expand_pdfs
from .extract import extract
from .grounding import ground
from .identity import check_identity
from .masking import Masker
from .ocr import read_pages
from .postprocess import postprocess
from ..models import ProcessingState, SecondReader
from .second_reader import start, ReaderSettings
from .reader_compare import compare
from threading import Thread
from datetime import datetime, timezone
from time import perf_counter
from contextlib import contextmanager
from ..imaging import prepare_displays
from .document_date import document_date


def run(pages, folder, patient, settings, publish, finish_reader=None):
    """Runs off the request thread. publish commits snapshots under the case lock."""
    metrics=dict.fromkeys(('ocr','identity','masking','extraction','grounding','second_reader','send'))
    @contextmanager
    def measure(step):
        began=perf_counter()
        try:yield
        finally:
            metrics[step]=round((perf_counter()-began)*1000,2)
            publish(metrics=dict(metrics))
    try:
        if not pages or folder is None:
            raise PipelineError("No uploaded pages are available. Add at least one page before processing.")
        expanded, obsolete = expand_pdfs(pages, folder)
        if expanded != pages:
            publish(pages=expanded)
            for path in obsolete:
                path.unlink(missing_ok=True)
        prepare_displays(expanded, folder)
        reader_settings=ReaderSettings.from_env()
        job=start(expanded,folder)
        publish(second_reader=SecondReader(status='checking' if job else 'unavailable' if reader_settings.enabled else 'disabled',message='Second reader configuration is missing or invalid.' if reader_settings.enabled and job is None else None))
        with measure('ocr'):
            ocr_pages = read_pages(expanded, folder, settings)
        text = '\n'.join(line.text for page in ocr_pages for line in page.lines)
        with measure('identity'):
            state, found, flags, names = check_identity(text, patient)
        publish(document_date=document_date(ocr_pages), ocr_pages=ocr_pages, identity_check=state, identity_found_text=found, flags=flags,
                processing=ProcessingState(step='extracting', message='Extracting medications and diagnoses.'))
        with measure('masking'):
            masker = Masker(patient, names)
        with measure('extraction'):
            result = extract(ocr_pages, masker, settings)
        from .dates import document_metadata
        metadata=document_metadata(ocr_pages,[result]);flags+=metadata.pop('date_flags')
        publish(**metadata,flags=flags)
        masking_ms=getattr(masker,'masking_ms',0)
        metrics['masking']=round((metrics['masking'] or 0)+masking_ms,2)
        metrics['extraction']=round(max(0,(metrics['extraction'] or 0)-masking_ms),2)
        publish(metrics=dict(metrics))
        publish(processing=ProcessingState(step='checking', message='Checking quotes against the original source.'))
        with measure('grounding'):
            by_id = {line.id: line for page in ocr_pages for line in page.lines}
            items = []
            for index, raw in enumerate(result.items, 1):
                lines = [by_id[key] for key in raw.line_ids if key in by_id]
                item = postprocess(raw, lines, index)
                items.append(ground(item, raw, ocr_pages))
            # The LLM can only contribute headings actually present in the unmasked OCR.
            from .grounding import collapsed
            headings = [heading for heading in result.section_headings if collapsed(heading) and collapsed(heading) in collapsed(text)]
        publish(items=items, section_headings=headings, status='review', processing=ProcessingState(step='done', message='Source checks complete. Review every extracted item.'))
        if not job:
            metrics['second_reader']=0.0
            publish(metrics=dict(metrics))
        if job:
            snapshot=[item.model_copy(deep=True) for item in items]
            def finish():
                try:
                    texts=job.collect()
                    findings,checked=compare(snapshot,texts)
                    report=SecondReader(status='complete' if len(texts)==job.expected else 'partial' if texts else 'unavailable',findings=findings,checked_item_ids=checked,completed_at=datetime.now(timezone.utc),message=None if len(texts)==job.expected else job.failure_message())
                except Exception:
                    report=SecondReader(status='unavailable',message='Second check unavailable. Review can continue.',completed_at=datetime.now(timezone.utc))
                report.duration_ms=round((min(getattr(job,'finished',None) or perf_counter(),job.started+job.settings.timeout)-job.started)*1000,2) if hasattr(job,'started') else 0.0
                if finish_reader:finish_reader(report)
                else:publish(second_reader=report)
            try:Thread(target=finish,daemon=True).start()
            except RuntimeError:
                report=SecondReader(status='unavailable',message='Second check unavailable. Review can continue.')
                if finish_reader:finish_reader(report)
                else:publish(second_reader=report)

    except PipelineError as exc:
        publish(status='capturing', processing=ProcessingState(step='error', message=str(exc)))
    except Exception:
        # Do not log exceptions: provider errors may contain clinical request/response text.
        publish(status='capturing', processing=ProcessingState(step='error', message='Document processing failed. Your pages are kept. Check the document and configuration, then retry.'))
