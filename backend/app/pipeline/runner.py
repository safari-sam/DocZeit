from .clients import PipelineError
from .documents import expand_pdfs
from .extract import extract
from .grounding import ground
from .identity import check_identity
from .masking import Masker
from .ocr import read_pages
from .postprocess import postprocess
from ..models import ProcessingState
from ..imaging import prepare_displays
from ..terminology.suggest import code_diagnoses


def run(pages, folder, patient, settings, publish):
    """Runs off the request thread. publish commits snapshots under the case lock."""
    try:
        if not pages or folder is None:
            raise PipelineError("No uploaded pages are available. Add at least one page before processing.")
        expanded, obsolete = expand_pdfs(pages, folder)
        if expanded != pages:
            publish(pages=expanded)
            for path in obsolete:
                path.unlink(missing_ok=True)
        prepare_displays(expanded, folder)
        ocr_pages = read_pages(expanded, folder, settings)
        text = '\n'.join(line.text for page in ocr_pages for line in page.lines)
        state, found, flags, names = check_identity(text, patient)
        publish(ocr_pages=ocr_pages, identity_check=state, identity_found_text=found, flags=flags,
                processing=ProcessingState(step='extracting', message='Extracting medications and diagnoses.'))
        masker = Masker(patient, names)
        result = extract(ocr_pages, masker, settings)
        publish(processing=ProcessingState(step='checking', message='Checking quotes against the original source.'))
        by_id = {line.id: line for page in ocr_pages for line in page.lines}
        items = []
        for index, raw in enumerate(result.items, 1):
            lines = [by_id[key] for key in raw.line_ids if key in by_id]
            item = postprocess(raw, lines, index)
            items.append(ground(item, raw, ocr_pages))
        publish(processing=ProcessingState(step='coding', message='Finding verified ICD-10-GM suggestions for review.'))
        items = code_diagnoses(items, settings, masker)
        # The LLM can only contribute headings actually present in the unmasked OCR.
        from .grounding import collapsed
        headings = [heading for heading in result.section_headings if collapsed(heading) and collapsed(heading) in collapsed(text)]
        publish(items=items, section_headings=headings, status='review', processing=ProcessingState(step='done', message='Source checks complete. Review every extracted item.'))
    except PipelineError as exc:
        publish(status='capturing', processing=ProcessingState(step='error', message=str(exc)))
    except Exception:
        # Do not log exceptions: provider errors may contain clinical request/response text.
        publish(status='capturing', processing=ProcessingState(step='error', message='Document processing failed. Your pages are kept. Check the document and configuration, then retry.'))
