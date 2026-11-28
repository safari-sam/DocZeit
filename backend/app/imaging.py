"""Display images and crops. Source bytes and OCR text must never be logged."""
from io import BytesIO
from math import isfinite
from uuid import uuid4
from PIL import Image, ImageOps
import pymupdf
from threading import RLock

from .pipeline.clients import PipelineError
render_lock=RLock()


def display_path(page, folder):
    return folder / (page.filename + '.display.png') if page.content_type == 'application/pdf' else folder / page.filename


def rasterize_page(page, folder):
    target = display_path(page, folder)
    if page.content_type != 'application/pdf' or target.is_file():
        return target
    temporary = folder / f'{uuid4().hex}.rendering.png'
    try:
        # Serialize the local PDF renderer; network OCR/extraction stays concurrent.
        with render_lock:
            if target.is_file():return target
            with pymupdf.open(folder / page.filename) as pdf:
                if len(pdf) != 1 or pdf.is_encrypted:
                    raise ValueError()
                pdf[0].get_pixmap(dpi=150, alpha=False).save(temporary)
            temporary.replace(target)
        return target
    except Exception:
        temporary.unlink(missing_ok=True)
        raise PipelineError('The PDF display image could not be prepared. Use a valid, unlocked single-page PDF.') from None


def prepare_displays(pages, folder):
    for page in pages:
        rasterize_page(page, folder)


def normalize_bbox(points, width, height):
    if not points or len(points) % 2 or width <= 0 or height <= 0 or not all(isfinite(float(p)) for p in points):
        return None
    xs, ys = points[0::2], points[1::2]
    box = [min(xs) / width, min(ys) / height, max(xs) / width, max(ys) / height]
    box = [max(0.0, min(1.0, value)) for value in box]
    return box if box[2] > box[0] and box[3] > box[1] else None


def crop_jpeg(path, bbox):
    with Image.open(path) as original:
        image = ImageOps.exif_transpose(original)
        if bbox is not None:
            if len(bbox) != 4 or not all(isfinite(v) and 0 <= v <= 1 for v in bbox) or bbox[2] <= bbox[0] or bbox[3] <= bbox[1]:
                raise ValueError('Invalid normalized source box')
            x0, y0, x1, y1 = bbox
            # Padding is two percent of the full page on every side.
            bounds = (int(max(0, x0 - .02) * image.width), int(max(0, y0 - .02) * image.height),
                      min(image.width, max(1, round(min(1, x1 + .02) * image.width))),
                      min(image.height, max(1, round(min(1, y1 + .02) * image.height))))
            image = image.crop(bounds)
        if image.mode != 'RGB':
            background = Image.new('RGB', image.size, 'white')
            if 'A' in image.getbands():
                background.paste(image, mask=image.getchannel('A'))
            else:
                background.paste(image.convert('RGB'))
            image = background
        if image.width > 1200:
            image = image.resize((1200, max(1, round(image.height * 1200 / image.width))), Image.Resampling.LANCZOS)
        output = BytesIO()
        image.save(output, format='JPEG', quality=90)
        return output.getvalue()
