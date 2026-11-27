from io import BytesIO
from pypdf import PdfReader, PdfWriter
from PIL import Image, ImageOps
from ..pipeline.clients import PipelineError, quiet_sdks


def assemble_pdf(pages, folder):
    if not pages or folder is None:
        raise PipelineError('At least one original source page is required for FHIR transfer.')
    quiet_sdks()
    writer = PdfWriter()
    try:
        for page in pages:
            path = folder / page.filename
            if page.content_type == 'application/pdf':
                reader = PdfReader(BytesIO(path.read_bytes()))
            else:
                with Image.open(path) as original:
                    image = ImageOps.exif_transpose(original).convert('RGB')
                    content = BytesIO(); image.save(content, format='PDF', resolution=150)
                    reader = PdfReader(BytesIO(content.getvalue()))
            for sheet in reader.pages: writer.add_page(sheet)
        content = BytesIO(); writer.write(content)
        return content.getvalue()
    except Exception:
        raise PipelineError('The original source PDF could not be assembled. Check the source pages before transfer.') from None
