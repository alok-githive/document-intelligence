"""Exercise real PDF geometry and OCR selection without loading model weights."""

from contextlib import contextmanager

import pypdfium2 as pdfium
import pytest
from docling.datamodel.accelerator_options import AcceleratorOptions
from docling.datamodel.base_models import Cluster, LayoutPrediction, Page
from docling.datamodel.pipeline_options import OcrAutoOptions, OcrMode
from docling.models.base_ocr_model import BaseOcrModel
from docling_core.types.doc import BoundingBox, CoordOrigin, DocItemLabel

from document_intelligence.pdf_backend import FormAwarePdfiumPageBackend


class SelectionOnlyOcr(BaseOcrModel):
    """Run Docling's real selection without an OCR recognition engine."""

    @classmethod
    def get_options_type(cls):
        return OcrAutoOptions

    def __call__(self, conv_res, page_batch):
        return page_batch


def _stream(data, attributes=b""):
    return (
        b"<< "
        + attributes
        + b" /Length "
        + str(len(data)).encode()
        + (b" >>\nstream\n" + data + b"\nendstream")
    )


def _pdf(*, text=True, image=False, invisible=False, nested=True, rotation=0, shape=None):
    """Build a tiny PDF with two transformed Form ancestors, text and/or a bitmap."""
    content = b""
    if text:
        mode = b"3" if invisible else b"0"
        content += b"BT /F1 18 Tf " + mode + b" Tr 20 30 Td (NATIVE TEXT) Tj ET\n"
    if image:
        content += b"q 80 0 0 40 0 0 cm /Im1 Do Q\n"
    if shape == "glyph":
        content += b"0 100 20 20 re f\n"
    elif shape == "rule":
        content += b"0 10 200 1 re f\n"

    resources = b"/Resources << /Font << /F1 6 0 R >> /XObject << /Im1 7 0 R >> >>"
    objects = [
        b"<< /Type /Catalog /Pages 2 0 R >>",
        b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 300 300] /Rotate "
        + str(rotation).encode()
        + b" /Contents 8 0 R "
        + (b"/Resources << /XObject << /Outer 4 0 R >> >>" if nested else resources)
        + b" >>",
        _stream(
            b"/Inner Do",
            b"/Type /XObject /Subtype /Form /BBox [0 0 300 300] "
            b"/Matrix [0.5 0 0 0.5 40 90] /Resources << /XObject << /Inner 5 0 R >> >>",
        ),
        _stream(
            content,
            b"/Type /XObject /Subtype /Form /BBox [0 0 300 300] "
            b"/Matrix [1 0 0 1 10 20] " + resources,
        ),
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>",
        _stream(
            b"\x00",
            b"/Type /XObject /Subtype /Image /Width 1 /Height 1 "
            b"/ColorSpace /DeviceGray /BitsPerComponent 8",
        ),
        _stream(b"/Outer Do" if nested else content),
    ]
    data = bytearray(b"%PDF-1.7\n")
    offsets = [0]
    for index, obj in enumerate(objects, start=1):
        offsets.append(len(data))
        data.extend(f"{index} 0 obj\n".encode() + obj + b"\nendobj\n")
    xref = len(data)
    data.extend(f"xref\n0 {len(offsets)}\n0000000000 65535 f \n".encode())
    for offset in offsets[1:]:
        data.extend(f"{offset:010} 00000 n \n".encode())
    data.extend(
        f"trailer << /Size {len(offsets)} /Root 1 0 R >>\nstartxref\n{xref}\n%%EOF\n".encode()
    )
    return bytes(data)


@contextmanager
def _page(**kwargs):
    pdf = pdfium.PdfDocument(_pdf(**kwargs))
    backend = FormAwarePdfiumPageBackend(pdf, "test", 0)
    try:
        yield backend
    finally:
        backend.unload()
        pdf.close()


def _ocr_regions(backend, *, full_page=False):
    page = Page(page_no=1, size=backend.get_size())
    page._backend = backend
    page.predictions.layout = LayoutPrediction(
        clusters=[
            Cluster(
                id=0,
                label=DocItemLabel.TEXT,
                bbox=BoundingBox(l=0, t=0, r=300, b=300, coord_origin=CoordOrigin.TOPLEFT),
            )
        ]
    )
    options = OcrAutoOptions(mode=OcrMode.FULL_PAGE if full_page else OcrMode.DEFAULT)
    selector = SelectionOnlyOcr(
        enabled=True, artifacts_path=None, options=options, accelerator_options=AcceleratorOptions()
    )
    return selector.get_ocr_rects(page)


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize("rotation", [0, 90, 180, 270])
def test_native_text_geometry_matches_text_cells_and_skips_ocr(nested, rotation):
    with _page(nested=nested, rotation=rotation) as backend:
        cell = next(iter(backend.get_text_cells())).rect.to_bounding_box()
        assert backend.has_content_in(bbox=cell, chars=True, shapes=False, bitmaps=False)
        # Both coordinates come from independent PDFium APIs; no hard-coded correction.
        object_box, invisible = backend._get_object_bucket(1)[0]
        assert not invisible
        assert (object_box.l, object_box.t, object_box.r, object_box.b) == pytest.approx(
            (cell.l, cell.t, cell.r, cell.b), abs=0.1
        )
        assert _ocr_regions(backend) == []


@pytest.mark.parametrize("text", [False, True])
def test_image_regions_still_need_ocr_with_or_without_native_text(text):
    with _page(text=text, image=True) as backend:
        (bitmap,) = backend.get_bitmap_rects()
        assert (bitmap.l, bitmap.t, bitmap.r, bitmap.b) == pytest.approx((45, 180, 85, 200))
        assert _ocr_regions(backend)


def test_invisible_text_does_not_suppress_ocr():
    with _page(invisible=True) as backend:
        assert list(backend.get_text_cells())  # A hidden text layer is still extractable.
        assert _ocr_regions(backend)


def test_full_page_ocr_can_still_be_requested():
    with _page() as backend:
        assert _ocr_regions(backend, full_page=True)


@pytest.mark.parametrize("shape,needs_ocr", [("glyph", True), ("rule", False)])
def test_shapes_without_native_text_need_ocr_but_rules_do_not(shape, needs_ocr):
    with _page(shape=shape) as backend:
        assert bool(_ocr_regions(backend)) is needs_ocr


def test_nested_images_use_a_correctly_rendered_crop():
    with _page(text=False, image=True) as backend:
        (bitmap,) = backend.get_bitmap_rects()
        assert backend.get_embedded_image(bitmap) is None
        image = backend.get_page_image(scale=1, cropbox=bitmap)
        assert image.size == (40, 20)
        assert image.convert("RGB").getpixel((20, 10)) == (0, 0, 0)


def test_top_level_images_keep_the_direct_image_shortcut():
    with _page(text=False, image=True, nested=False) as backend:
        (bitmap,) = backend.get_bitmap_rects()
        image = backend.get_embedded_image(bitmap)
        assert image is not None
        assert image.convert("RGB").getpixel((0, 0)) == (0, 0, 0)
