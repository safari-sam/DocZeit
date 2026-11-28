from io import BytesIO
from uuid import uuid4
from pypdf import PdfReader, PdfWriter
from .clients import PipelineError, quiet_sdks


def expand_pdfs(pages, folder):
    """Stage split files; caller commits metadata before removing original files."""
    quiet_sdks()
    expanded, created, obsolete = [], [], []
    try:
        for page in pages:
            if page.content_type != 'application/pdf':
                expanded.append(page.model_copy(deep=True))
                continue
            reader = PdfReader(BytesIO((folder / page.filename).read_bytes()))
            if reader.is_encrypted or not reader.pages:
                raise PipelineError("A PDF is encrypted or contains no pages. Replace it with an unlocked document.")
            if len(reader.pages) == 1:
                expanded.append(page.model_copy(deep=True))
                continue
            for sheet in reader.pages:
                writer = PdfWriter()
                writer.add_page(sheet)
                filename = f"{uuid4().hex}.pdf"
                target = folder / filename
                created.append(target)
                with target.open('wb') as stream:
                    writer.write(stream)
                expanded.append(page.model_copy(update={'filename': filename,'id':uuid4().hex}))
            obsolete.append(folder / page.filename)
        for number, page in enumerate(expanded, 1):
            page.page_no = number
        return expanded, obsolete
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        raise PipelineError("A PDF could not be read or split. Replace it with an unlocked, valid PDF and retry.") from None
