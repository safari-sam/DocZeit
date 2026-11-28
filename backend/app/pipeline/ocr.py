import time
from .clients import PipelineError, error_details, make_ocr_client, retry_once
from .contracts import OcrLine, OcrPage


def spans(obj):
    result = list(getattr(obj, "spans", None) or [])
    single = getattr(obj, "span", None)
    return result + ([single] if single is not None else [])


def overlaps(first, second):
    return any(a.offset < b.offset + b.length and b.offset < a.offset + a.length for a in first for b in second)


def analyze_document(client, content: bytes, content_type: str):
    def attempt():
        start = time.monotonic()
        poller = client.begin_analyze_document("prebuilt-layout", body=content, content_type=content_type,
                                               locale="de-DE", logging_enable=False)
        result = poller.result(timeout=max(0.001, 60 - (time.monotonic() - start)))
        if result is None:
            raise TimeoutError()
        return result
    return retry_once(attempt)


def convert_result(result, page_no: int) -> OcrPage:
    if len(result.pages or []) != 1:
        raise PipelineError("OCR did not return exactly one page for the split document.")
    page = result.pages[0]
    handwriting = [span for style in result.styles or [] if getattr(style, "is_handwritten", False) for span in spans(style)]
    words = page.words or []
    lines = []

    def append(text, region, polygon):
        confidences = [word.confidence for word in words if overlaps(spans(word), region) and word.confidence is not None]
        lines.append(OcrLine(id=f"p{page_no}-l{len(lines) + 1}", text=text, polygon=list(polygon or []),
                             min_word_confidence=min(confidences, default=0.0), handwritten=overlaps(region, handwriting)))

    for line in page.lines or []:
        append(line.content, spans(line), line.polygon)
    for table in result.tables or []:
        headers={}
        for cell in table.cells:
            kind=getattr(cell,'kind',None)
            if str(getattr(kind,'value',kind)).casefold()=='columnheader':headers[cell.column_index]=cell.content
        if not headers:
            from .table_dosing import intake
            first=[c for c in table.cells if c.row_index==0]
            if sum(intake(c.content) is not None for c in first)>=3:headers={c.column_index:c.content for c in first}
        for row in sorted({cell.row_index for cell in table.cells}):
            cells = sorted((cell for cell in table.cells if cell.row_index == row), key=lambda cell: cell.column_index)
            regions = [region for cell in cells for region in cell.bounding_regions or [] if region.page_number == page.page_number]
            if not regions:
                continue
            points = [point for region in regions for point in region.polygon or []]
            if points:
                xs, ys = points[0::2], points[1::2]
                polygon = [min(xs), min(ys), max(xs), min(ys), max(xs), max(ys), min(xs), max(ys)]
            else:
                polygon = []
            append(" | ".join(cell.content for cell in cells), [span for cell in cells for span in spans(cell)], polygon)
            if all(getattr(cell,'column_span',1) in {None,1} for cell in cells):
                # Preserve column positions even when OCR omits empty cells. Rows on
                # continuation pages may have no printed header until context arrives.
                count=max(getattr(table,'column_count',0) or 0,max((c.column_index for c in table.cells),default=-1)+1)
                by_column={c.column_index:c.content for c in cells}
                lines[-1].table_headers=[headers.get(n,'') for n in range(count)] if headers else None
                lines[-1].table_cells=[by_column.get(n,'') for n in range(count)]
    confidences=[word.confidence for word in words if word.confidence is not None]
    return OcrPage(page_no=page_no, width=page.width or 0, height=page.height or 0, unit=str(page.unit or "unknown"), lines=lines,
                   average_confidence=sum(confidences)/len(confidences) if confidences else 0.0)


def read_pages(pages, folder, settings):
    client = make_ocr_client(settings)
    try:
        return [convert_result(analyze_document(client, (folder / page.filename).read_bytes(), page.content_type), page.page_no) for page in pages]
    except PipelineError:
        raise
    except Exception as exc:
        status, code = error_details(exc)
        raise PipelineError(f"OCR request failed (HTTP {status}, code {code}). Check the OCR resource, key and connectivity, then retry.") from None
    finally:
        client.close()
